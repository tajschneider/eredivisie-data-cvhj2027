#!/usr/bin/env python3
"""
Regressietest voor notify.py -- zonder netwerk, zonder SMTP.

Waarom dit bestand er is. notify.py bepaalt als enige wat je werkelijk ziet:
je leest de mail, niet het Actions-log. Toch was dit het enige script zonder
een enkele test, en de validatie van 13 september liet zien wat dat kost --
vier gevallen waarin een stap omviel, het model doordraaide op oudere data,
en de mail er volstrekt normaal uitzag:

  - de selectie-synchronisatie mislukte (dat gebeurde live op 12 september);
  - selectie.csv of programma.csv ontbrak en er is teruggevallen op de
    hardgecodeerde waarden uit september;
  - spelerstats.csv was weken oud of kwam uit het dode xg.csv;
  - de regressietest faalde, dus het advies kwam uit de eenronde-zoeker.

Plus een vijfde: blessures in je eigen ploeg stonden wél in besluit.json en
werden nergens gerenderd.

Deze test toetst precies één ding, maar dan voor al die gevallen: wat in de
JSON staat, moet in de tekst terechtkomen. Een waarschuwing die het model
netjes uitrekent en die jou niet bereikt, is geen waarschuwing.

    python test_notify.py
"""
import sys

import notify

# Een normaal besluit, zoals multi_periode.py het schrijft. Bewust compleet:
# elke test hieronder verandert er één ding aan, zodat een verschil in de
# uitvoer alleen door dát ene ding kan komen.
GOED = {
    "ronde": 6,
    "gegenereerd": "2026-09-13T07:00:00",
    "model": "multi_periode",
    "bron_programma": "bestand",
    "bron_selectie": "bestand",
    "stats_bron": {"bestand": "spelerstats.csv", "leeftijd_dagen": 0.4},
    "transfers_toegestaan": 1,
    "pool_grootte": 247,
    "programma": [{"thuis": "Ajax", "uit": "PSV"}] * 9,
    "huidig": {
        "verwacht": 47.8, "kosten": 29.85,
        "basis": [{"pos": "V", "speler": "Jeff Hardeveld", "club": "Telstar", "E": 3.1}],
        "bank": [{"pos": "A", "speler": "David Min", "club": "FC Utrecht", "E": 0.0}],
    },
    "advies": {
        "verwacht": 50.7, "winst": 2.9, "formatie": "4-3-3",
        "uit": [{"speler": "Oscar Gloukh", "club": "Ajax", "pos": "M",
                 "prijs": 2.8, "E": 2.96}],
        "in": [{"speler": "Abdellah Ouazane", "club": "Ajax", "pos": "M",
                "prijs": 1.5, "E": 4.35}],
    },
}


def met(**wijziging):
    d = {k: (dict(v) if isinstance(v, dict) else v) for k, v in GOED.items()}
    d.update(wijziging)
    return d


def toont(d, fragment):
    return fragment.lower() in notify.bouw_tekst(d).lower()


def test_normaal_geen_valse_alarmen():
    """Het gewone geval mag geen enkele waarschuwing opleveren.

    Dit staat er eerst en met opzet: een controle die bij normale invoer al
    piept, leer je binnen twee weken negeren, en dan vangt hij de echte
    gevallen ook niet meer.
    """
    w = notify.blokkerende_waarschuwingen(GOED)
    goed = w == []
    print(f"  {'OK  ' if goed else 'FOUT'} normaal besluit -> geen waarschuwingen "
          f"({w if w else 'leeg'})")
    return goed


def test_waarschuwingen_bereiken_de_tekst():
    gevallen = [
        ("terugval naar de eenronde-zoeker",
         met(model="cvhj_model (eenronde-terugval)"), "terugval"),
        ("selectie.csv ontbrak",
         met(bron_selectie="hardgecodeerd"), "selectie.csv ontbrak"),
        ("programma.csv ontbrak",
         met(bron_programma="hardgecodeerd"), "programma.csv ontbrak"),
        ("synchronisatie mislukt",
         met(sync_gelukt=False), "niet gecontroleerd"),
        ("statistieken uit een dode bron",
         met(stats_bron={"bestand": "xg.csv", "leeftijd_dagen": 1.0}), "xg.csv"),
        ("statistieken te oud",
         met(stats_bron={"bestand": "spelerstats.csv", "leeftijd_dagen": 21.0}), "21"),
    ]
    ok = True
    for wat, d, fragment in gevallen:
        goed = toont(d, fragment)
        print(f"  {'OK  ' if goed else 'FOUT'} {wat}: {fragment!r} staat in de mail")
        ok = ok and goed
    return ok


def test_waarschuwing_staat_voor_het_advies():
    """Een waarschuwing ná het advies lees je pas als je je mening al hebt."""
    tekst = notify.bouw_tekst(met(sync_gelukt=False))
    plek_waarschuwing = tekst.lower().find("niet gecontroleerd")
    plek_advies = tekst.find("ADVIES")
    goed = 0 <= plek_waarschuwing < plek_advies
    print(f"  {'OK  ' if goed else 'FOUT'} waarschuwing op positie {plek_waarschuwing}, "
          f"advies op {plek_advies}")
    return goed


def test_blessures_in_de_mail():
    """geblesseerd_in_selectie stond in besluit.json en werd nergens gerenderd.

    Je las alleen "Zonder recente speeltijd (E=0)", wat als vormprobleem oogt,
    terwijl het model de blessure gewoon kende.
    """
    d = met(geblesseerd_in_selectie=[{"speler": "Deveron Fonville", "duur": "tot januari"}])
    tekst = notify.bouw_tekst(d)
    goed = "Fonville" in tekst and "tot januari" in tekst and "GEBLESSEERD" in tekst
    print(f"  {'OK  ' if goed else 'FOUT'} blessure met duur staat in de AANDACHT-lijst")
    return goed


def test_onderwerp_vlagt_de_terugval():
    """Het onderwerp is het enige dat je zeker ziet, ook op je telefoon."""
    schoon = notify.blokkerende_waarschuwingen(GOED)
    vies = notify.blokkerende_waarschuwingen(met(bron_selectie="hardgecodeerd"))
    goed = not schoon and bool(vies)
    print(f"  {'OK  ' if goed else 'FOUT'} de vlag voor het onderwerp staat aan bij "
          f"terugval en uit bij een normaal besluit")
    return goed


def test_zonder_advies():
    """Een besluit zonder transfer mag niet crashen op ontbrekende velden."""
    d = met(advies=None)
    try:
        tekst = notify.bouw_tekst(d)
    except Exception as e:                                   # noqa: BLE001
        print(f"  FOUT bouw_tekst() valt om zonder advies: {type(e).__name__}: {e}")
        return False
    goed = "Geen transfer geadviseerd" in tekst
    print(f"  {'OK  ' if goed else 'FOUT'} besluit zonder transfer levert leesbare tekst")
    return goed


def test_afwezigen_bron():
    """Een mislukte of verouderde afwezigenscrape moet bovenaan de mail staan.

    En even belangrijk: een besluit.json van VOOR die toevoeging mag er niet
    van piepen. Dat veld bestond toen niet, en "ik weet het niet" is geen
    mislukte scrape -- zie test_normaal_geen_valse_alarmen().
    """
    gevallen = [
        ({"status": "bestand", "opgehaald": "2026-10-22", "aantal": 50}, False, "normale scrape"),
        ({"status": "ontbreekt", "opgehaald": None, "aantal": 0}, True, "scrape mislukt"),
        ({"status": "verouderd", "opgehaald": "2026-10-01", "aantal": 50}, True, "lijst verouderd"),
    ]
    ok = True
    for veld, verwacht_vlag, wat in gevallen:
        w = notify.blokkerende_waarschuwingen(met(bron_afwezigen=veld))
        heeft = any("AFWEZIGEN" in x for x in w)
        goed = heeft == verwacht_vlag
        print(f"  {'OK  ' if goed else 'FOUT'} {wat:18s} -> "
              f"{'waarschuwing' if heeft else 'geen waarschuwing'}")
        ok = ok and goed
    # Het oude schema: veld afwezig. GOED bevat bron_afwezigen niet.
    w = notify.blokkerende_waarschuwingen(GOED)
    goed = not any("AFWEZIGEN" in x for x in w)
    print(f"  {'OK  ' if goed else 'FOUT'} besluit zonder veld bron_afwezigen -> geen vals alarm")
    ok = ok and goed
    # De waarschuwing moet ook werkelijk in de mailtekst terechtkomen.
    tekst = notify.bouw_tekst(met(bron_afwezigen={"status": "ontbreekt", "aantal": 0}))
    goed = "AFWEZIGEN NIET GESCRAPET" in tekst
    print(f"  {'OK  ' if goed else 'FOUT'} de waarschuwing haalt de mailtekst")
    return ok and goed


def test_signalen_zonder_getal():
    """Twee signalen die in GEEN ENKEL getal zitten, moeten de mail halen.

    Een afwezige speler in je ploeg staat op E=0 -- dat is zichtbaar. Maar wie
    zijn basisplaats lijkt te zijn verloren, verandert niets aan de verwachte
    punten (het percentage van de opstellingsbron is geen kans, zie
    cvhj_model.lees_opstellingen()). Dat signaal bestaat dus alleen als het in
    deze mail staat. Verdwijnt het hier, dan verdwijnt het helemaal.
    """
    d = met(afwezig_in_selectie=[{"speler": "Artem Stepanov", "reden": "blessure", "terug": ""}],
            buiten_vermoedelijke_elf=[{"speler": "Mohamed Ihattaren", "club": "Fortuna Sittard",
                                       "basis": 5, "duels": 6}])
    tekst = notify.bouw_tekst(d)
    ok = True
    for fragment, wat in (("AFWEZIG in je ploeg: Artem Stepanov", "afwezige speler"),
                          ("NIET IN DE VERMOEDELIJKE ELF: Mohamed Ihattaren",
                           "verloren basisplaats"),
                          ("begon 5/6", "de onderbouwing erbij")):
        goed = fragment in tekst
        print(f"  {'OK  ' if goed else 'FOUT'} {wat} haalt de mail")
        ok = ok and goed
    # En zonder die velden geen lege regels of valse meldingen.
    schoon = notify.bouw_tekst(GOED)
    goed = "VERMOEDELIJKE ELF" not in schoon and "AFWEZIG in je ploeg" not in schoon
    print(f"  {'OK  ' if goed else 'FOUT'} zonder die velden geen melding")
    return ok and goed


def test_alleen_de_nieuwste_opstelling_telt():
    """opstellingen.csv groeit aan; alleen de laatste run telt.

    Elke scrape schrijft de elf van dezelfde ronde er opnieuw bij. Alle rijen
    van die ronde nemen levert de SOM van alle runs op, en dan blijft een
    speler die uit de opstelling is gehaald er voor altijd in staan.

    Op 06-11-2026 zag het model 14 Ajax-spelers voor ronde 12: elf uit de
    scrape van 2 november plus drie nieuwe van 5 november. Julian Brandt viel
    op 1 november uit met een hamstring en stond op 5 november niet meer in de
    vermoedelijke elf -- maar wel nog in die van 2 november, en gold dus als
    basisspeler. Juist de speler die eruit is gehaald, is de speler over wie
    je gewaarschuwd wilt worden.

    Het lidmaatschap van de elf is de ENIGE manier waarop deze bron meeweegt
    (zie lees_opstellingen()), dus een verouderde optelsom raakt precies het
    signaal waar de bron voor binnengehaald wordt.
    """
    import tempfile, os
    import cvhj_model as m

    map_ = tempfile.mkdtemp()
    pad = os.path.join(map_, "opstellingen.csv")
    with open(pad, "w", encoding="utf-8") as f:
        f.write("opgehaald,club,speler,speler_id,kans_basis,tegenstander,"
                "thuis_uit,datum,ronde\n")
        # oude run: Brandt staat er nog in
        for i, (sp, sid) in enumerate([("Julian Brandt", "julian-brandt"),
                                       ("Oscar Gloukh", "oscar-gloukh")]):
            f.write(f"2026-11-02,Ajax,{sp},{sid},93,FC Twente,,2026-11-08,12\n")
        # nieuwe run: Brandt eruit, Janse erin
        for sp, sid in [("Oscar Gloukh", "oscar-gloukh"),
                        ("Dies Janse", "dies-janse")]:
            f.write(f"2026-11-05,Ajax,{sp},{sid},,FC Twente,,2026-11-08,12\n")
        # een club die ALLEEN in de oude run staat: geen uitspraak, geen
        # verouderde uitspraak
        f.write("2026-11-02,PSV,Guus Til,guus-til,88,NEC,,2026-11-08,12\n")
        # en een rij van een andere ronde, die nooit mee mag tellen
        f.write("2026-11-05,Ajax,Wout Weghorst,wout-weghorst,90,AZ,,2026-11-01,11\n")

    elf, opgehaald = m.lees_opstellingen(pad, 12)
    ajax = {k for k in elf.get(m.norm_club("Ajax"), {}) if "|" not in k}
    ok = True

    g = ajax == {"oscar-gloukh", "dies-janse"}
    print(f"  {'OK  ' if g else 'FOUT'} alleen de elf van de laatste run: "
          f"{sorted(ajax)}")
    ok = ok and g

    g = "julian-brandt" not in ajax
    print(f"  {'OK  ' if g else 'FOUT'} een speler die eruit is gehaald telt "
          f"niet meer mee")
    ok = ok and g

    g = m.norm_club("PSV") not in elf
    print(f"  {'OK  ' if g else 'FOUT'} een club die in de laatste run ontbreekt "
          f"krijgt geen verouderde elf")
    ok = ok and g

    g = "wout-weghorst" not in ajax and opgehaald == "2026-11-05"
    print(f"  {'OK  ' if g else 'FOUT'} een andere ronde telt niet mee "
          f"(opgehaald {opgehaald})")
    return ok and g


def test_afwezigen_alleen_uit_de_laatste_run():
    """Wie ooit geblesseerd was, moet niet voor altijd afwezig blijven.

    afwezigen.csv groeit aan: elke run schrijft de afwezigen van elke club er
    opnieuw bij. Alle rijen nemen betekent dat een speler die hersteld is er
    nooit meer uit komt -- en een afwezige krijgt E=0, dus de zoeker wil hem
    verkopen.

    Gemeten op 04-12-2026: 126 spelers stonden als afwezig in het bestand
    terwijl de run van 3 december er 61 meldde. Van de 65 die bleven hangen
    hadden er 45 in hun laatste wedstrijd gewoon gespeeld. Julian Brandt was
    op 20 november geblesseerd gemeld, speelde in ronde 14 weer 74 minuten in
    de basis en stond in de opstelling van 3 december -- en het advies wilde
    hem verkopen met E=0.

    DE RUN is de eenheid, niet de club. Een regel per club lijkt
    voorzichtiger, maar dit bestand krijgt alleen een rij voor wie afwezig IS:
    clubs zonder blessures staan er helemaal niet in. Excelsior en sc
    Heerenveen hadden het hele seizoen zes en zeven afwezigen en staan in de
    meeste runs op nul -- per club zou hun enige oude melding eeuwig blijven
    staan.
    """
    import tempfile, os
    import cvhj_model as m

    map_ = tempfile.mkdtemp()
    pad = os.path.join(map_, "afwezigen.csv")
    with open(pad, "w", encoding="utf-8") as f:
        f.write("opgehaald,club,speler,speler_id,reden,verwacht_terug,"
                "tegenstander,datum\n")
        # oude run: Brandt geblesseerd, Gloukh geschorst
        f.write("2026-11-20,Ajax,Julian Brandt,julian-brandt,blessure,,ADO,2026-11-22\n")
        f.write("2026-11-20,Ajax,Oscar Gloukh,oscar-gloukh,schorsing,,ADO,2026-11-22\n")
        f.write("2026-11-20,NEC,Dirk Proper,dirk-proper,blessure,,PSV,2026-11-22\n")
        # nieuwe run: Brandt hersteld, Gloukh nog steeds geschorst,
        # NEC meldt niemand meer
        f.write("2026-12-03,Ajax,Oscar Gloukh,oscar-gloukh,schorsing,,PSV,2026-12-06\n")

    afwezig, opgehaald = m.lees_afwezigen(pad)
    namen = {k for k in afwezig if "|" not in k}
    ok = True

    g = namen == {"oscar-gloukh"}
    print(f"  {'OK  ' if g else 'FOUT'} alleen wie in de laatste run staat: "
          f"{sorted(namen)}")
    ok = ok and g

    g = "julian-brandt" not in afwezig
    print(f"  {'OK  ' if g else 'FOUT'} een herstelde speler valt eruit")
    ok = ok and g

    g = "dirk-proper" not in afwezig
    print(f"  {'OK  ' if g else 'FOUT'} een club die in de laatste run niemand "
          f"meldt, heeft niemand afwezig")
    ok = ok and g

    g = opgehaald == "2026-12-03"
    print(f"  {'OK  ' if g else 'FOUT'} de ophaaldatum is die van de laatste run "
          f"({opgehaald})")
    ok = ok and g

    # Een leeg bestand blijft "niemand afwezig" en wordt geen None: dat
    # onderscheid draagt elders een beslissing.
    leeg = os.path.join(map_, "leeg.csv")
    with open(leeg, "w", encoding="utf-8") as f:
        f.write("opgehaald,club,speler,speler_id,reden,verwacht_terug,"
                "tegenstander,datum\n")
    a2, o2 = m.lees_afwezigen(leeg)
    g = a2 == {} and a2 is not None
    print(f"  {'OK  ' if g else 'FOUT'} een leeg bestand blijft 'niemand "
          f"afwezig' en geen None")
    return ok and g


def main():
    print("geen vals alarm bij normale invoer\n")
    ok1 = test_normaal_geen_valse_alarmen()

    print("\nwaarschuwingen uit besluit.json halen de mail\n")
    ok2 = test_waarschuwingen_bereiken_de_tekst()
    ok3 = test_waarschuwing_staat_voor_het_advies()
    ok4 = test_onderwerp_vlagt_de_terugval()

    print("\nblessures en randgevallen\n")
    ok5 = test_blessures_in_de_mail()
    ok6 = test_zonder_advies()

    print("\nherkomst van de afwezigenlijst\n")
    ok7 = test_afwezigen_bron()
    ok8 = test_signalen_zonder_getal()

    print("\nalleen de nieuwste opstelling telt\n")
    ok9 = test_alleen_de_nieuwste_opstelling_telt()

    print("\nafwezigen alleen uit de laatste run\n")
    ok10 = test_afwezigen_alleen_uit_de_laatste_run()

    print()
    if all([ok1, ok2, ok3, ok4, ok5, ok6, ok7, ok8, ok9, ok10]):
        print("OK: alles wat het model weet over onbetrouwbare invoer, bereikt de mail.")
    else:
        sys.exit("MISLUKT: zie hierboven -- een waarschuwing die jou niet bereikt, "
                 "is geen waarschuwing.")


if __name__ == "__main__":
    main()
