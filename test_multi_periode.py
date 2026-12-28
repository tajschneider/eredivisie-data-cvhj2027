#!/usr/bin/env python3
"""
Regressietest: met --horizon 1 moet multi_periode.py's MILP exact dezelfde
score vinden als cvhj_model.py's brute-force zoeker, voor 1 EN 3 transfers,
met dezelfde spelersgroep TENZIJ er een exacte gelijkstand is (twee spelers
met bit-voor-bit dezelfde E -- bijvoorbeeld twee bankspelers die allebei
volledig op de positieprior terugvallen). Het zijn twee verschillende
algoritmes voor precies dezelfde vraag (kies de beste transfer(s) voor de
eerstvolgende ronde) -- elk verschil dat niet als zo'n gelijkstand te
verklaren is, betekent een fout in een van de twee, niet een verbeterd
inzicht.

Draai dit na elke wijziging aan multi_periode.py of aan de spelregels-
constraints in los_op() (budget, formatie, club, transfers):

    python test_multi_periode.py

Vereist clubs.csv, spelers.csv, prijzen.csv, programma.csv, selectie.csv in de
huidige map (dezelfde bestanden als voor cvhj_model.py).
"""
import sys
from pathlib import Path

from multi_periode import (bereken_multi_E, bouw_horizon_pools, kies_uit_ladder,
                           koppel_selectie, laad_model, lees_programma_per_ronde, los_op,
                           transferladder, waardeer_horizon)


def vervuil_een_naam(prijsrijen, selectie_in, m):
    """Plakt ' basis' achter de naam van EEN speler uit de selectie.

    Dit is geen kunstje maar het naspelen van een echte situatie: pouletips
    zet statuswoorden in dezelfde cel als de naam, en als die er een keer niet
    uit gestript worden staat er letterlijk 'Tjaronn Chery basis' in
    prijzen.csv. Op 17 september 2026 liet precies dat deze test live falen --
    de MILP-tak repareerde zo'n naam via vind_bijna_match() en de brute-force-
    tak niet, dus vergeleken ze twee verschillende selecties.

    Retourneert de gewijzigde naam, of None als er niets te vervuilen viel.
    """
    namen = {m.norm(n) for n in selectie_in}
    for r in prijsrijen:
        if m.norm(r["speler"]) in namen:
            r["speler"] = r["speler"] + " basis"
            return r["speler"]
    return None


def _horizon_opzet(m, start_ronde, horizon):
    """Gedeelde opzet voor de horizon-tests: pools, E's en de huidige 15."""
    clubrijen = m.lees("clubs.csv")
    spelerrijen = m.lees("spelers.csv")
    prijsrijen = m.lees("prijzen.csv")
    selectie_in = m.lees_selectie("selectie.csv") or m.SELECTIE
    aanval, verdediging, thuisvoordeel, _ = m.schat_clubratings(clubrijen)
    per_ronde, _ = lees_programma_per_ronde("programma.csv", m)
    afwezig, _ = m.lees_afwezigen("afwezigen.csv")
    reeksen, metadata, rondes = bouw_horizon_pools(
        m, prijsrijen, spelerrijen, aanval, verdediging, thuisvoordeel,
        per_ronde, start_ronde, horizon, venster=6, min_minuten=60, afwezig=afwezig)
    e_multi = bereken_multi_E(reeksen, DECAY)
    kandidaten = list(metadata.values())
    selectie_ids, _ = koppel_selectie(m, selectie_in, kandidaten, extra_waarde=e_multi)
    return reeksen, e_multi, kandidaten, selectie_ids, rondes


DECAY = 0.84

# Elke controle die ECHT op data gedraaid heeft, meldt zich hier. Zonder deze
# teller eindigde de suite met exitcode 0 en de regel "OK: horizon=1 komt in
# elk geval overeen met de brute-force zoeker" terwijl er nul vergelijkingen
# waren gedaan -- bij een lege of ontbrekende programma.csv sloeg elke test
# zichzelf over en gaf `return True`. Dat is geen geslaagde test maar een
# afwezige test, en wekelijks.yml leest die exitcode als groen licht om
# multi_periode.py te gebruiken. Geen data is geen uitspraak.
GEDRAAID = []


def test_score_klopt_met_waardering(ronde):
    """De MILP-score moet exact gelijk zijn aan de waarde van de gekozen ploeg.

    Dit is de belangrijkste controle op de formulering, en hij staat los van
    de solver: waardeer_horizon() stelt de ploeg per ronde gewoon zelf op via
    cvhj_model.opstelling(). Zegt de solver 'optimal' maar wijken de twee af,
    dan meet de doelfunctie iets anders dan wat je werkelijk scoort -- en dan
    optimaliseert hij het verkeerde.

    Precies dat was het geval met de oude formulering: die koos EEN bank voor
    de hele horizon, terwijl de site per ronde opstelt.
    """
    m = laad_model()
    reeksen, e_multi, kandidaten, selectie_ids, rondes = _horizon_opzet(m, ronde, 1)
    if not rondes:
        print(f"  overgeslagen: geen programma voor ronde {ronde}")
        return True
    nieuw, score = los_op(kandidaten, e_multi, selectie_ids, m.BUDGET, 3, m.FORMATIES,
                          reeksen=reeksen, decay=DECAY, aantal_rondes=len(rondes))
    ref = waardeer_horizon(m, reeksen, DECAY, nieuw, len(rondes))
    GEDRAAID.append(f"score-waardering ronde {ronde}")
    goed = abs(score - ref) < 1e-9
    print(f"  {'OK  ' if goed else 'FOUT'} ronde {ronde}: MILP-score {score:.6f} == "
          f"onafhankelijke waardering {ref:.6f}")
    return goed


def test_ladder_loopt_op(ronde):
    """Meer transfers mogen nooit tot een lagere score leiden.

    Met k transfers toegestaan is elke oplossing met k-1 transfers ook
    toelaatbaar -- de verzameling wordt alleen maar groter. Een dalende stap
    betekent dus een fout in de transferconstraint, niet een inzicht.
    """
    m = laad_model()
    reeksen, e_multi, kandidaten, selectie_ids, rondes = _horizon_opzet(m, ronde, 1)
    if not rondes:
        print(f"  overgeslagen: geen programma voor ronde {ronde}")
        return True
    ladder = transferladder(kandidaten, e_multi, selectie_ids, m.BUDGET, 3, m.FORMATIES,
                            reeksen=reeksen, decay=DECAY, aantal_rondes=len(rondes))
    GEDRAAID.append(f"transferladder ronde {ronde}")
    marges = [round(mrg, 6) for _k, _p, _s, mrg in ladder[1:]]
    goed = all(mrg >= -1e-9 for mrg in marges)
    # En het aantal daadwerkelijk gewisselde spelers mag het tegoed niet overschrijden.
    for k, ploeg, _s, _mrg in ladder:
        gewisseld = len([p for p in ploeg if p["speler_id"] not in selectie_ids])
        if gewisseld > k:
            print(f"  FOUT ronde {ronde}: {gewisseld} wissels bij een tegoed van {k}")
            goed = False
    print(f"  {'OK  ' if goed else 'FOUT'} ronde {ronde}: marginale winst {marges} "
          f"(nooit negatief, nooit meer wissels dan toegestaan)")
    return goed


def test_bank_per_ronde():
    """Over MEERDERE ronden moet de bank per ronde gekozen worden.

    De test hierboven draait op horizon 1, en daar zijn de twee formuleringen
    letterlijk identiek -- hij zou de fout dus niet zien. Daarom bouwt deze
    test zelf een horizon van drie ronden, door de loting van de laatst
    bekende ronde twee keer door te rouleren. Dat geeft per ronde een andere
    tegenstander en dus een andere zwakste schakel, precies de situatie waarin
    een vaste bank voor de hele horizon tekortschiet.

    Rouleren, niet loten: de uitkomst moet reproduceerbaar zijn.
    """
    m = laad_model()
    per_ronde, _ = lees_programma_per_ronde("programma.csv", m)
    if not per_ronde:
        print("  overgeslagen: geen programma.csv")
        return True
    bron = max(per_ronde)
    programma, _ = per_ronde[bron]
    if len(programma) < 3:
        print(f"  overgeslagen: ronde {bron} heeft te weinig duels om te rouleren")
        return True

    clubs = [c for duel in programma for c in duel]
    kunstmatig = dict(per_ronde)
    for stap in (1, 2):
        # ONEVEN rouleren. Even rouleren verschuift hele koppels en levert
        # exact dezelfde wedstrijden op -- dan zijn alle ronden identiek,
        # wisselt de zwakste schakel nooit, en test dit niets. Dat was de
        # eerste versie van deze test, en hij stond op groen.
        gedraaid = clubs[2 * stap - 1:] + clubs[:2 * stap - 1]
        kunstmatig[bron + stap] = ([(gedraaid[i], gedraaid[i + 1])
                                    for i in range(0, len(gedraaid) - 1, 2)
                                    if gedraaid[i] != gedraaid[i + 1]], {})

    clubrijen = m.lees("clubs.csv")
    spelerrijen = m.lees("spelers.csv")
    prijsrijen = m.lees("prijzen.csv")
    selectie_in = m.lees_selectie("selectie.csv") or m.SELECTIE
    aanval, verdediging, thuisvoordeel, _ = m.schat_clubratings(clubrijen)
    reeksen, metadata, rondes = bouw_horizon_pools(
        m, prijsrijen, spelerrijen, aanval, verdediging, thuisvoordeel,
        kunstmatig, bron, 3, venster=6, min_minuten=60)
    if len(rondes) < 2:
        print(f"  overgeslagen: horizon werd maar {len(rondes)} ronde(n)")
        return True
    e_multi = bereken_multi_E(reeksen, DECAY)
    kandidaten = list(metadata.values())
    selectie_ids, _ = koppel_selectie(m, selectie_in, kandidaten, extra_waarde=e_multi)

    nieuw, score = los_op(kandidaten, e_multi, selectie_ids, m.BUDGET, 3, m.FORMATIES,
                          reeksen=reeksen, decay=DECAY, aantal_rondes=len(rondes))
    ref = waardeer_horizon(m, reeksen, DECAY, nieuw, len(rondes))
    ok_exact = abs(score - ref) < 1e-9

    # De oude formulering (één bank voor de hele horizon) kan zijn eigen ploeg
    # nooit TE HOOG inschatten: per ronde de zwakste kiezen is minstens zo goed
    # als één keuze voor alle ronden. Dat is de invariant die hier hoort.
    #
    # Dat de onderschatting POSITIEF is, is geen invariant en wordt hier dus
    # ook niet geëist: de bankspeler is meestal een speler met bijna nul E in
    # elke ronde, en dan is hij elke ronde de zwakste en valt er niets te
    # winnen. Een eerdere versie eiste wel een positief verschil en liep
    # daarop vast -- terecht. Het getal wordt gerapporteerd, niet afgedwongen.
    oud, score_oud = los_op(kandidaten, e_multi, selectie_ids, m.BUDGET, 3, m.FORMATIES)
    echt_oud = waardeer_horizon(m, reeksen, DECAY, oud, len(rondes))
    onderschatting = echt_oud - score_oud
    ok_bias = onderschatting >= -1e-9
    GEDRAAID.append(f"bank per ronde, horizon {rondes}")

    print(f"  {'OK  ' if ok_exact else 'FOUT'} horizon {rondes}: MILP-score {score:.6f} == "
          f"waardering {ref:.6f}")
    # Het percentage is alleen zinvol als er iets te delen valt. Een horizon
    # waarin elke kandidaat op nul staat (de afwezigenfilter kan de fixture
    # leegtrekken) gaf hier een ZeroDivisionError -- in de PRINTREGEL, terwijl
    # ok_bias een regel hoger al vastgesteld was. Die crash liet de suite
    # falen, en wekelijks.yml pakt bij een falende regressietest de
    # eenronde-terugval: op 24-10-2026 kwam het advies voor ronde 11 daaruit.
    # Een diagnostiek die de uitkomst die hij rapporteert om zeep helpt, kost
    # een ronde.
    deel = (f"{onderschatting / echt_oud * 100:.2f}%" if abs(echt_oud) > 1e-12
            else "n.v.t., horizonwaardering is 0")
    print(f"  {'OK  ' if ok_bias else 'FOUT'} vaste bank onderschat zijn eigen ploeg met "
          f"{onderschatting:.3f} ({deel}) -- nooit negatief")
    return ok_exact and ok_bias


def test_drempel_kiest_conservatief():
    """kies_uit_ladder() stopt bij de eerste magere stap, niet bij de beste."""
    ladder = [(0, [], 10.0, 0.0), (1, [], 12.0, 2.0), (2, [], 12.1, 0.1), (3, [], 14.0, 1.9)]
    proeven = [(0.0, 3), (0.5, 1), (2.5, 0)]
    ok = True
    for drempel, verwacht in proeven:
        k = kies_uit_ladder(ladder, drempel)[0]
        if k != verwacht:
            print(f"  FOUT drempel {drempel}: koos {k} transfers, verwacht {verwacht}")
            ok = False
    if ok:
        print("  OK   drempel 0.0 -> 3 transfers, 0.5 -> 1 (stopt bij de stap van +0.1), "
              "2.5 -> 0")
    return ok


def e_waarde(naam, e_pool0, selectie_in):
    """De E waarmee BEIDE takken deze speler gewogen hebben.

    Staat hij in pool_0, dan die waarde. Staat hij er niet in, dan is hij een
    'dood slot': een speler uit de huidige selectie die de speeltijddrempel
    niet haalt, net is overgekomen, of geblesseerd gemeld staat. Beide takken
    kennen zo iemand expliciet E=0.0 toe -- koppel_selectie() in de MILP-tak,
    de terugval-dict in de brute-force-tak. Die 0.0 is dus geen aanname van
    deze test maar precies de waarde die in de optimalisatie gebruikt is.

    Eerder gaf deze opzoeking float('nan') voor iedereen buiten pool_0. Daar
    keurde de gelijkstand-controle een ECHTE gelijkstand op af, zodra er een
    dood slot in het verschil zat. In een ronde met weinig wedstrijden (bijna
    alle E gelijk aan 0, dus enorm veel gelijkwaardige oplossingen) is dat
    juist de normale situatie, en dan meldt de test een MILP-fout die er niet
    is -- precies wat er op 12 september 2026 gebeurde.

    Een naam die noch in pool_0 noch in de selectie voorkomt houdt bewust NaN:
    zo iemand KAN in geen van beide takken gekozen zijn, dus dat zou een echte
    inconsistentie zijn en hoort de test wel af te keuren.
    """
    if naam in e_pool0:
        return e_pool0[naam]
    return 0.0 if naam in selectie_in else float("nan")


def test_e_waarde():
    """De gelijkstand-opzoeking, los van de data.

    Nagespeeld naar het echte geval: twee takken die allebei een dood slot
    houden (MILP hield 'Stijn van Gassel', brute-force 'Lutsharel
    Geertruida'), plus aan elke kant een gekochte speler met E=0. Totaalscores
    identiek -- dit hoort een gelijkstand te heten, geen fout.
    """
    e_pool0 = {"Evert Linthorst": 0.0, "Jasper Schendelaar": 0.0, "Ricardo Pepi": 4.2}
    selectie_in = {"Stijn van Gassel": (), "Lutsharel Geertruida": ()}

    proeven = [
        ("speler in pool_0", "Ricardo Pepi", 4.2),
        ("dood slot (wel in selectie)", "Stijn van Gassel", 0.0),
        ("ander dood slot", "Lutsharel Geertruida", 0.0),
    ]
    ok = True
    for wat, naam, verwacht in proeven:
        gekregen = e_waarde(naam, e_pool0, selectie_in)
        if gekregen != verwacht:
            print(f"  FOUT e_waarde {wat}: {naam} -> {gekregen}, verwacht {verwacht}")
            ok = False

    # Nergens te vinden: moet NaN blijven, anders verdwijnt een echte fout.
    spook = e_waarde("Niemand Nergens", e_pool0, selectie_in)
    if spook == spook:
        print(f"  FOUT e_waarde: onbekende naam gaf {spook}, verwacht NaN")
        ok = False

    # En de gelijkstand-regel zelf, op het geval uit het echte log.
    es_milp = sorted(round(e_waarde(n, e_pool0, selectie_in), 6)
                     for n in ("Evert Linthorst", "Stijn van Gassel"))
    es_bf = sorted(round(e_waarde(n, e_pool0, selectie_in), 6)
                   for n in ("Jasper Schendelaar", "Lutsharel Geertruida"))
    if not (es_milp == es_bf and not any(v != v for v in es_milp + es_bf)):
        print(f"  FOUT gelijkstand niet herkend: {es_milp} vs {es_bf}")
        ok = False

    if ok:
        print("  gelijkstand-opzoeking: dood slot telt als E=0, onbekende naam blijft NaN")
    return ok


def test_inhaalronde_telt_mee():
    """Een ronde met UITSLUITEND inhaalduels moet een gevulde pool opleveren.

    Dit stond er niet omdat de eerste versie van bouw_horizon_pools afbrak op
    `if not programma`, zonder naar de inhaallijst te kijken. Gevolg: nul
    pools, een lege kandidatenlijst, de hele selectie als dood slot met E=0,
    en een MILP die 0.00 teruggaf met een ongewijzigd elftal -- oftewel het
    advies "doe niets", precies in een week waarin er wel degelijk gespeeld
    werd. De regressietest hierboven vond dat pas toen programma.csv voor het
    eerst zo'n ronde bevatte (12 september 2026, live).

    Deze test wacht daar niet op: hij bouwt zo'n ronde zelf.
    """
    m = laad_model()
    clubrijen = m.lees("clubs.csv")
    spelerrijen = m.lees("spelers.csv")
    prijsrijen = m.lees("prijzen.csv")
    aanval, verdediging, thuisvoordeel, _ = m.schat_clubratings(clubrijen)

    per_ronde, _ = lees_programma_per_ronde("programma.csv", m)
    if not per_ronde:
        print("  overgeslagen: geen programma.csv")
        return True

    # Neem een bestaande ronde en gooi de reguliere duels eruit: wat overblijft
    # is een ronde die alleen uit inhaalduels bestaat.
    bron = max(per_ronde)
    programma, _ = per_ronde[bron]
    if not programma:
        print(f"  overgeslagen: ronde {bron} heeft geen reguliere duels om om te bouwen")
        return True
    thuis, uit = programma[0]
    kunstmatig = {bron: ([], {thuis: (uit, True), uit: (thuis, False)})}

    _reeksen, metadata, rondes = bouw_horizon_pools(
        m, prijsrijen, spelerrijen, aanval, verdediging, thuisvoordeel,
        kunstmatig, bron, 1, venster=6, min_minuten=60)

    # WAAR deze test over gaat: de horizon mag niet afbreken op een ronde met
    # alleen inhaalduels. Dat is `rondes` -- en alleen dat is een fout.
    if not rondes:
        print(f"  FOUT inhaalronde: horizon brak af op een ronde met alleen "
              f"inhaalduels ({thuis}-{uit}) -- die ronde wordt genegeerd, de MILP "
              f"krijgt een lege kandidatenlijst en geeft 0.00 met een ongewijzigd elftal")
        return False
    # Wél gedraaid maar niemand in de pool is iets anders: dan haalt geen enkele
    # speler de speeltijddrempel in dit venster. Dat is een eigenschap van de
    # data (vroeg in het seizoen, een dunne spelers.csv), niet van de
    # formulering. Een test die daarop rood wordt, wijst naar de verkeerde plek.
    if not metadata:
        print(f"  overgeslagen: inhaalronde ({thuis}-{uit}) draait wel, maar geen "
              f"enkele speler haalt de speeltijddrempel in dit venster")
        return True
    GEDRAAID.append("inhaalronde")
    print(f"  inhaalronde ({thuis}-{uit}): pool gevuld, {len(metadata)} kandidaten")
    return True


def test_horizon_1_matcht_brute_force(ronde, transfers, vervuild=False):
    m = laad_model()
    clubrijen = m.lees("clubs.csv")
    spelerrijen = m.lees("spelers.csv")
    prijsrijen = m.lees("prijzen.csv")
    selectie_in = m.lees_selectie("selectie.csv") or m.SELECTIE

    if vervuild:
        naam = vervuil_een_naam(prijsrijen, selectie_in, m)
        if naam is None:
            print("  overgeslagen: geen selectiespeler in prijzen.csv om te vervuilen")
            return True

    aanval, verdediging, thuisvoordeel, _ = m.schat_clubratings(clubrijen)
    per_ronde, _ = lees_programma_per_ronde("programma.csv", m)
    if ronde not in per_ronde:
        print(f"  overgeslagen: geen programma voor ronde {ronde}")
        return True

    # Een ronde die in programma.csv staat maar geen enkele wedstrijd meer
    # heeft (een al gespeelde ronde die nog niet is opgeruimd) levert een pool
    # op waarin iedereen E=0 heeft. Beide zoekers geven dan 0.00 met een
    # willekeurige vijftien, en die twee vergelijken bewijst niets -- het is
    # geen gelijkspel maar een lege vraag. Overslaan, en niet meetellen als
    # uitgevoerde controle.
    programma_ronde, inhaal_ronde = per_ronde[ronde]
    if not programma_ronde and not inhaal_ronde:
        print(f"  overgeslagen: ronde {ronde} staat in programma.csv maar heeft geen "
              f"wedstrijden meer (al gespeeld?) -- alles E=0, niets te vergelijken")
        return True

    # De afwezigenlijst gaat naar BEIDE zoekers, en wel dezelfde. Dat is niet
    # alleen symmetrie: zo draait deze vergelijking op de configuratie die in
    # wekelijks.yml ook echt loopt. Geeft hij hem aan een van de twee niet, dan
    # vergelijkt hij twee verschillende pools -- precies de fout van 17
    # september 2026, nu met een andere oorzaak.
    afwezig, _ = m.lees_afwezigen("afwezigen.csv")

    # --- multi_periode.py, horizon=1 ---
    reeksen, metadata, rondes_gebruikt = bouw_horizon_pools(
        m, prijsrijen, spelerrijen, aanval, verdediging, thuisvoordeel,
        per_ronde, ronde, 1, venster=6, min_minuten=60, afwezig=afwezig)
    e_multi = bereken_multi_E(reeksen, decay=0.84)  # decay is irrelevant bij horizon=1
    kandidaten = list(metadata.values())
    selectie_ids, _bijna_match = koppel_selectie(m, selectie_in, kandidaten, extra_waarde=e_multi)
    nieuw, score_milp = los_op(kandidaten, e_multi, selectie_ids, m.BUDGET, transfers, m.FORMATIES)

    # --- cvhj_model.py, brute force ---
    programma_0, inhaal_0 = per_ronde[ronde]
    pool_0 = m.bouw_pool(prijsrijen, spelerrijen, aanval, verdediging, thuisvoordeel,
                         programma_0, inhaal_0, laatste_ronde=ronde - 1, venster=6,
                         min_minuten=60, afwezig=afwezig)
    # Dezelfde koppeling als koppel_selectie() gebruikt -- via m.koppel_speler(),
    # niet een eigen kopie. Anders vergelijkt deze test twee zoekers die al bij
    # de INVOER van elkaar verschillen, en dat is precies waar hij op 17
    # september 2026 op stukliep.
    selectie_0 = []
    for naam, (club, pos, prijs) in selectie_in.items():
        x, _ = m.koppel_speler(naam, club, pool_0)
        selectie_0.append(x or {"speler": naam, "club": club, "pos": pos, "prijs": prijs, "E": 0.0})
    resultaten = m.beste_transfers(selectie_0, pool_0, transfers, top=1)

    # De twee zoekers falen NIET op dezelfde manier, en dat verschil is geen
    # symmetrie-kwestie maar een eigenschap van hun formulering.
    #
    # De MILP kan altijd terugvallen op de huidige vijftien: een selectiespeler
    # die niet in de pool zit krijgt een dood slot met E=0, dus "niets doen" is
    # voor hem altijd een toelaatbare oplossing. beste_transfers() moet daaren-
    # tegen `transfers` daadwerkelijke vervangers vinden, uit een lijst die per
    # club+positie tot twee kandidaten gesnoeid is, met verschillende clubs en
    # binnen het budget. In een dunne ronde -- weinig wedstrijden, weinig
    # spelers boven de speeltijddrempel -- bestaan die simpelweg niet, en dan
    # geeft hij een lege lijst terug.
    #
    # Dat is een grens van de gesnoeide zoeker, geen fout in de MILP. Deze test
    # rapporteerde het als "FOUT: geen oplossing" en maakte de hele suite rood,
    # waarna wekelijks.yml terugviel op precies die gesnoeide zoeker. Live
    # gebeurd op 13 september 2026 bij ronde 12 met 3 transfers.
    if nieuw is None and resultaten:
        print(f"  FOUT ronde {ronde}, {transfers} transfer(s): de MILP vond GEEN "
              f"oplossing terwijl de brute force er wel een heeft. Dat is de "
              f"verkeerde kant op -- controleer de constraints in los_op().")
        return False
    if not resultaten:
        print(f"  geen vergelijking ronde {ronde}, {transfers} transfer(s): de brute "
              f"force vond niets (pool {len(pool_0)}, te dun voor {transfers} "
              f"vervanger(s) met verschillende clubs); de MILP wel"
              f"{' -- die valt terug op de huidige ploeg' if nieuw is not None else ''}")
        return True

    score_bf, uit_bf, in_bf, _ = resultaten[0]
    namen_milp = {p["speler"] for p in nieuw}
    namen_bf = {s["speler"] for s in selectie_0 if s["speler"] not in {x["speler"] for x in uit_bf}} | {x["speler"] for x in in_bf}

    GEDRAAID.append(f"MILP vs brute force, ronde {ronde}, {transfers} transfer(s)")

    # ASYMMETRISCH vergelijken, en dat is geen slordigheid maar het enige wat
    # klopt. De brute-force zoeker is NIET uitputtend: beste_transfers() snoeit
    # per (club, positie) tot de twee hoogste E's (`per_slot=2`). Bij meerdere
    # transfers kan het echte optimum een speler nodig hebben die door die
    # snoei is weggevallen. De MILP vindt die wel.
    #
    # Een MILP die HOGER uitkomt is dus geen fout maar precies de meerwaarde
    # waarvoor hij er is. Toch keurde deze test dat af -- de vergelijking was
    # `abs(milp - bf) < 0.05`, symmetrisch -- met als gevolg dat wekelijks.yml
    # terugviel op de zoeker die het mis had, stil, met een mail die er normaal
    # uitzag. Alleen een MILP die LAGER uitkomt dan een gesnoeide zoeker is een
    # echte fout.
    gesnoeid = score_milp > score_bf + 0.05
    ok_score = score_milp > score_bf - 0.05
    ok_spelers = namen_milp == namen_bf

    # Verschilt de spelersgroep, dan is dat alleen onschuldig als het om een
    # EXACTE gelijkstand gaat: precies zoveel spelers anders aan elke kant,
    # en die twee kantjes hebben (multiset-gewijs) bit-voor-bit dezelfde
    # E-waarden. Dat bewijst een gelijkspel-wissel, geen scoreverschil dat
    # toevallig wegvalt in de som.
    gelijkstand = False
    alleen_milp = alleen_bf = set()
    es_milp = es_bf = []
    if not ok_spelers:
        alleen_milp = namen_milp - namen_bf
        alleen_bf = namen_bf - namen_milp
        e_pool0 = {p["speler"]: p["E"] for p in pool_0}
        es_milp = sorted(round(e_waarde(n, e_pool0, selectie_in), 6) for n in alleen_milp)
        es_bf = sorted(round(e_waarde(n, e_pool0, selectie_in), 6) for n in alleen_bf)
        gelijkstand = len(alleen_milp) == len(alleen_bf) and es_milp == es_bf and not any(
            v != v for v in es_milp + es_bf)  # NaN uitsluiten (speler nergens gevonden)

    if ok_spelers:
        status = "gelijk"
    elif gelijkstand:
        status = "gelijkspel (E's kloppen exact)"
    elif gesnoeid:
        status = "anders -- MILP vond een beter elftal (brute force snoeit)"
    else:
        status = "VERSCHILT"
    merk = " [vervuilde naam]" if vervuild else ""
    print(f"  ronde {ronde}, {transfers} transfer(s){merk}: MILP {score_milp:.2f} vs "
          f"brute-force {score_bf:.2f}  spelersgroep {status}")
    if gesnoeid:
        print(f"    +{score_milp - score_bf:.2f} voor de MILP. Geen fout: "
              f"beste_transfers() houdt per club+positie maar 2 kandidaten over "
              f"(per_slot=2), dus die kan dit elftal niet bereiken.")
    if not (ok_score and (ok_spelers or gelijkstand)) and vervuild:
        print("    Dit is het geval van 17 september 2026: als de twee takken een "
              "vervuilde naam verschillend koppelen, lopen ze hier uiteen. "
              "Controleer of beide via m.koppel_speler() gaan.")
    if not ok_spelers:
        print(f"    MILP:        {sorted(namen_milp)}")
        print(f"    brute-force: {sorted(namen_bf)}")
        # Het verschil zelf, met de E's waarop de gelijkstand-controle
        # besloten heeft. Zonder deze regels zie je alleen DAT hij afkeurde en
        # moet je de E's er met de hand bij zoeken; met deze regels staat het
        # antwoord in het log van de mislukte workflow.
        print(f"    alleen MILP:        {sorted(alleen_milp)}  E={es_milp}")
        print(f"    alleen brute-force: {sorted(alleen_bf)}  E={es_bf}")
        if any(v != v for v in es_milp + es_bf):
            print("    (NaN = speler zit niet in pool_0 en ook niet in de selectie "
                  "-- dat hoort niet te kunnen)")
    return ok_score and (ok_spelers or gelijkstand or gesnoeid)


def test_dekking_van_ronde():
    """Een advies midden in een ronde is onbruikbaar, niet alleen onnauwkeurig.

    Pouletips haalt een gespeelde wedstrijd uit het programma. Draaide het
    advies van ronde 6 daarom op 12-09-2026 -- met 5 van de 9 wedstrijden nog
    te gaan -- dan bestonden acht clubs voor het model niet meer. Hun spelers
    kregen E=0, en de zoeker ziet E=0 als een dood slot: hij wil ze WEGDOEN,
    ook je beste, juist omdat ze hun punten al binnen hebben.

    Daarom weigert multi_periode.py zo'n ronde. Deze test dekt de meting
    waarop dat besluit rust.
    """
    import multi_periode as mp

    def ronde(duels):
        return (duels, {})

    per_ronde = {
        11: ronde([("Ajax", "AZ"), ("PSV", "Feyenoord"), ("NEC", "Telstar"),
                   ("Excelsior", "FC Twente"), ("FC Groningen", "Sparta Rotterdam"),
                   ("PEC Zwolle", "ADO Den Haag"), ("Willem II", "SC Cambuur"),
                   ("Fortuna Sittard", "sc Heerenveen"),
                   ("Go Ahead Eagles", "FC Utrecht")]),
        12: ronde([("AZ", "Ajax"), ("Feyenoord", "PSV")]),
    }
    selectie = {"Guus Til": ("PSV", "M", 4.0),
                "Tyrone Owusu": ("Telstar", "M", 1.2),
                "Kjetil Haug": ("Go Ahead Eagles", "K", 1.5)}

    ok = True
    vol = mp.dekking_van_ronde(per_ronde, 11, selectie)
    g = (vol["wedstrijden"] == 9 and vol["verwacht"] == 9
         and not vol["eigen_spelers_zonder_wedstrijd"])
    print(f"  {'OK  ' if g else 'FOUT'} volledige ronde: 9 van 9, niemand zonder "
          f"wedstrijd")
    ok = ok and g

    half = mp.dekking_van_ronde(per_ronde, 12, selectie)
    g = (half["wedstrijden"] == 2 and half["verwacht"] == 9
         and half["eigen_spelers_zonder_wedstrijd"] == ["Kjetil Haug",
                                                        "Tyrone Owusu"])
    print(f"  {'OK  ' if g else 'FOUT'} halve ronde: 2 van 9, en hij noemt wie "
          f"eruit valt ({half['eigen_spelers_zonder_wedstrijd']})")
    ok = ok and g

    # `verwacht` komt uit de ronde met de meeste wedstrijden in hetzelfde
    # bestand, niet uit een constante 18/2. Zo blijft dit kloppen als de
    # competitie ooit van omvang verandert.
    klein = {1: ronde([("A", "B"), ("C", "D")]), 2: ronde([("A", "C")])}
    g = (mp.dekking_van_ronde(klein, 1, {})["verwacht"] == 2
         and mp.dekking_van_ronde(klein, 2, {})["verwacht"] == 2)
    print(f"  {'OK  ' if g else 'FOUT'} de maatstaf komt uit de bron zelf, niet "
          f"uit een vast getal")
    return ok and g


def test_ijking_verlaagt_maar_verandert_de_volgorde_niet():
    """De ijking mag de hoogte veranderen, niet de keuze.

    Het model spreidt te ver uit: over 2540 speler-ronden is de bias +0.13,
    maar hij loopt op van -0.49 bij E 0-2 tot +3.58 bij E 8+. Een
    optimalisator kiest per definitie de hoogste schattingen, dus hij kiest de
    spelers waar de fout het meest naar boven uitviel. De ijking
    (IJKING_A + IJKING_B x E) trekt dat recht.

    Omdat het een AFFIENE transformatie is, blijft de volgorde intact: hetzelfde
    elftal, maar met een eerlijke verwachting. Wat wel verandert is het
    VERSCHIL tussen twee ploegen -- dat krimpt met IJKING_B -- en precies dat
    verschil is waar "is deze transfer het waard" op rust.

    Deze test bewaakt beide kanten: dat de ijking echt verlaagt, en dat hij
    niemand van plaats laat wisselen.
    """
    import cvhj_model as m
    ok = True

    g = 0 < m.IJKING_B < 1
    print(f"  {'OK  ' if g else 'FOUT'} IJKING_B = {m.IJKING_B} ligt tussen 0 en 1 "
          f"(krimp naar het gemiddelde)")
    ok = ok and g

    ruw = [0.0, 1.0, 2.5, 4.0, 7.0, 11.0]
    geijkt = [m.IJKING_A + m.IJKING_B * x for x in ruw]
    g = all(a < b for a, b in zip(geijkt, geijkt[1:]))
    print(f"  {'OK  ' if g else 'FOUT'} bij gelijke speelzekerheid blijft de "
          f"volgorde gelijk: {[round(x, 2) for x in geijkt]}")
    ok = ok and g

    # MAAR het constante deel schaalt met p_speelt, en dat is geen detail: bij
    # dezelfde E wint een zekere basisspeler van een rotatiespeler. Dat is
    # bedoeld -- een basis die je alleen krijgt als je speelt -- maar het
    # betekent dat de ijking krappe keuzes WEL verschuift. Zo veranderde het
    # advies voor ronde 14 van Til -> Mijnans naar Brandt -> Arokodare.
    zeker = m.IJKING_A * 1.0 + m.IJKING_B * 4.0
    rotatie = m.IJKING_A * 0.6 + m.IJKING_B * 4.0
    g = zeker - rotatie > 0.3
    print(f"  {'OK  ' if g else 'FOUT'} bij gelijke E wint speelzekerheid: "
          f"{zeker:.2f} tegen {rotatie:.2f}")
    ok = ok and g

    # Bij hoge waarden MOET hij verlagen, anders doet hij niets voor het
    # probleem waarvoor hij bestaat.
    g = geijkt[-1] < ruw[-1] and geijkt[-2] < ruw[-2]
    print(f"  {'OK  ' if g else 'FOUT'} hoge verwachtingen gaan omlaag: "
          f"{ruw[-1]} -> {geijkt[-1]:.2f}")
    ok = ok and g

    # Het verschil tussen twee ploegen krimpt met IJKING_B. Dat is geen
    # bijvangst maar het doel: een transferwinst van +4.15 was in werkelijkheid
    # +2.8 waard.
    verschil_ruw = 11 * (4.5 - 4.0)
    verschil_geijkt = 11 * ((m.IJKING_A + m.IJKING_B * 4.5)
                            - (m.IJKING_A + m.IJKING_B * 4.0))
    g = abs(verschil_geijkt - m.IJKING_B * verschil_ruw) < 1e-9
    print(f"  {'OK  ' if g else 'FOUT'} een verschil van {verschil_ruw:.2f} wordt "
          f"{verschil_geijkt:.2f}")
    ok = ok and g

    # En de doelpuntschaal hoort op BEIDE plekken te staan, anders blaast hij
    # de aanvallers op (gemeten: bias +0.75 toen alleen lam() meeschaalde).
    bron = (Path(__file__).resolve().parent / "cvhj_model.py").read_text(encoding="utf-8")
    g = bron.count("DOELPUNTSCHAAL") >= 4 and "DOELPUNTSCHAAL * sum(" in bron
    print(f"  {'OK  ' if g else 'FOUT'} de doelpuntschaal zit ook in gem_lambda "
          f"({bron.count('DOELPUNTSCHAAL')} keer genoemd)")
    return ok and g


def test_wedstrijd_buiten_zijn_ronde():
    """Een wedstrijd die onder een ronde staat maar er weken later valt.

    Op 09-12-2026 stond FC Twente - Sparta Rotterdam onder ronde 16, te spelen
    in "weekend van vrijdag 5 tot en met zondag 7 februari 2027" -- acht weken
    na de rest van die ronde. Geen van beide programma-lezers keek naar de
    datumkolom, dus het model dichtte Marvin Young 1.19 punten toe voor een
    wedstrijd die dat weekend niet gespeeld werd, en zette hem in de basis.

    Twee kanten, en de tweede is de lastigste: zo'n wedstrijd mag NIET als
    "de ronde is al begonnen" geweigerd worden. Verplaatst is geen gespeeld;
    een weigering met een onjuiste uitleg leer je wegklikken.
    """
    import datetime
    import cvhj_model as m
    import multi_periode as mp
    ok = True

    # 1. De drie datumvormen die in programma.csv voorkomen.
    gevallen = [
        ("zondag 13 december 2026, 20:00", datetime.date(2026, 12, 13)),
        ("weekend van vrijdag 5 tot en met zondag 7 februari 2027",
         datetime.date(2027, 2, 7)),   # bij een bereik telt de laatste dag
        ("Uitgesteld", None),
        ("", None),
        ("zaterdag 31 februari 2027, 12:00", None),   # bestaat niet
    ]
    for tekst, verwacht in gevallen:
        g = m.datum_van(tekst) == verwacht
        print(f"  {'OK  ' if g else 'FOUT'} datum_van({tekst[:40]!r}) "
              f"= {m.datum_van(tekst)}")
        ok = ok and g

    def rij(ronde, thuis, uit, datum, soort="regulier"):
        return {"ronde": str(ronde), "thuis": thuis, "uit": uit,
                "datum": datum, "soort": soort}

    # 2. Een normale ronde van vrijdag tot en met maandag: niets uitsluiten.
    #    Dit is de kant die pijn doet als hij fout gaat -- dan mist een speler
    #    een wedstrijd die wel gespeeld wordt.
    normaal = [
        rij(16, "A", "B", "vrijdag 11 december 2026, 20:00"),
        rij(16, "C", "D", "zaterdag 12 december 2026, 16:30"),
        rij(16, "E", "F", "zaterdag 12 december 2026, 18:45"),
        rij(16, "G", "H", "zondag 13 december 2026, 12:15"),
        rij(16, "I", "J", "zondag 13 december 2026, 14:30"),
        rij(16, "K", "L", "maandag 14 december 2026, 20:00"),
    ]
    g = m.verplaatst_uit_ronde(normaal, 16) == {}
    print(f"  {'OK  ' if g else 'FOUT'} vrijdag tot en met maandag blijft heel")
    ok = ok and g

    # 3. Het echte geval: een duel in februari onder ronde 16.
    met_februari = normaal + [
        rij(16, "FC Twente", "Sparta Rotterdam",
            "weekend van vrijdag 5 tot en met zondag 7 februari 2027")]
    buiten = m.verplaatst_uit_ronde(met_februari, 16)
    g = list(buiten) == [("FC Twente", "Sparta Rotterdam")]
    print(f"  {'OK  ' if g else 'FOUT'} het duel van februari valt buiten ronde "
          f"16: {list(buiten)}")
    ok = ok and g

    # 4. Te weinig leesbare datums: niets uitsluiten. Met twee of drie datums
    #    is "het midden" geen midden.
    mager = [rij(16, "A", "B", "zaterdag 12 december 2026, 16:30"),
             rij(16, "C", "D", "Uitgesteld"),
             rij(16, "FC Twente", "Sparta Rotterdam",
                 "weekend van vrijdag 5 tot en met zondag 7 februari 2027")]
    g = m.verplaatst_uit_ronde(mager, 16) == {}
    print(f"  {'OK  ' if g else 'FOUT'} bij te weinig datums wordt niets "
          f"uitgesloten")
    ok = ok and g

    # 5. En de weigering: verplaatst telt mee in het totaal, dus de ronde is
    #    niet "half gedraaid" en het advies gaat gewoon door.
    per_ronde = {16: ([("a", "b")] * 8, {}), 17: ([("a", "b")] * 9, {})}
    zonder = mp.dekking_van_ronde(per_ronde, 16, {})
    met = mp.dekking_van_ronde(per_ronde, 16, {},
                               verplaatst={("FC Twente", "Sparta Rotterdam"):
                                           datetime.date(2027, 2, 7)})
    g = (zonder["wedstrijden"] == 8 < zonder["verwacht"]
         and met["wedstrijden"] == 9 == met["verwacht"])
    print(f"  {'OK  ' if g else 'FOUT'} 8 van 9 is een halve ronde, 8 plus een "
          f"verplaatste niet ({zonder['wedstrijden']} tegen "
          f"{met['wedstrijden']} van {met['verwacht']})")
    ok = ok and g

    # 6. En hij noemt wie het raakt, want dat is waar je naar handelt.
    met2 = mp.dekking_van_ronde(
        per_ronde, 16, {"Marvin Young": ("Sparta Rotterdam", "V", 1.8),
                        "Sven Mijnans": ("PSV", "M", 3.8)},
        verplaatst={("FC Twente", "Sparta Rotterdam"): datetime.date(2027, 2, 7)})
    g = met2["eigen_spelers_verplaatst"] == ["Marvin Young"]
    print(f"  {'OK  ' if g else 'FOUT'} hij noemt je eigen spelers: "
          f"{met2['eigen_spelers_verplaatst']}")
    return ok and g


def test_clubkrimp_schaalt_mee_met_wedstrijden():
    """De prior van vorig seizoen mag niet onder de data verdwijnen.

    schat_clubratings() schat 37 parameters. Met een VASTE ridge-krimp van 1.0
    woog de lopende markt na twee ronden al voor de helft en na zestien ronden
    voor ~91% -- de prior telde dan praktisch niet meer. Gemeten op top15_gevangen
    (valideer.py, ronden 2 t/m 17) kiest een krimp die meegroeit met het aantal
    wedstrijden in alle zes geteste opzetten een betere vijftien (0.229-0.249
    -> 0.258-0.260). Zie KRIMP_CLUB_PER_WEDSTRIJD.

    Synthetisch en zonder CSV's: achttien clubs die precies hun prior spelen,
    behalve EEN club wiens verwachte goals in de markt het dubbele zijn. Het
    aandeel van die afwijking dat in de rating terechtkomt, moet
    (a) na zestien ronden ruim onder de helft blijven, en
    (b) tussen ronde 2 en ronde 16 nauwelijks verschuiven.
    Met de oude, vaste krimp is het 0.52 na twee en 0.91 na zestien ronden;
    nu 0.14 en 0.16.
    """
    import math
    import cvhj_model as m

    clubs = sorted(m.PRIOR_AANVAL)[:18]
    afwijker = clubs[0]

    def lam(aanvaller, verdediger, thuis):
        a = m.PRIOR_AANVAL[aanvaller] * (2.0 if aanvaller == afwijker else 1.0)
        d = m.PRIOR_TEGEN[verdediger]
        return a * d / m.GEM_DOELPUNTEN * (1.14 if thuis else 1.0)

    def aandeel(n_ronden):
        rijen = []
        for ronde in range(1, n_ronden + 1):
            # Cirkelschema: elke ronde negen duels, elke club precies een keer.
            vast, rest = clubs[0], clubs[1:]
            draai = rest[ronde % 17:] + rest[:ronde % 17]
            paren = [(vast, draai[0])] + [(draai[i], draai[17 - i]) for i in range(1, 9)]
            for thuis, uit in paren:
                rijen.append({"ronde": str(ronde), "club": thuis, "tegenstander": uit,
                              "thuis_uit": "thuis", "kans_winst": "40",
                              "xg_voor": str(lam(thuis, uit, True)),
                              "xg_tegen": str(lam(uit, thuis, False))})
        aanval, _, _, _ = m.schat_clubratings(rijen)
        prior = math.log(m.PRIOR_AANVAL[afwijker] / m.GEM_DOELPUNTEN)
        return (aanval[afwijker] - prior) / math.log(2.0)

    vroeg, laat = aandeel(2), aandeel(16)
    ok = laat < 0.5 and abs(laat - vroeg) < 0.15
    print(f"  {'OK' if ok else 'FOUT'}  aandeel marktafwijking in de rating: "
          f"{vroeg:.2f} na 2 ronden, {laat:.2f} na 16 ronden "
          f"(verwacht: onder 0.50 en minder dan 0.15 verschil)")
    if ok:
        GEDRAAID.append("clubkrimp schaalt mee")
    return ok


def main():
    m = laad_model()
    clubrijen = m.lees("clubs.csv")
    per_ronde, _ = lees_programma_per_ronde("programma.csv", m)
    rondes = sorted(per_ronde) or [max(int(r["ronde"]) for r in clubrijen) + 1]

    print("Een wedstrijd buiten zijn ronde\n")
    alles_ok = test_wedstrijd_buiten_zijn_ronde()

    print("\nIJking: hoogte omlaag, volgorde gelijk\n")
    alles_ok = test_ijking_verlaagt_maar_verandert_de_volgorde_niet() and alles_ok

    print("\nClubkrimp: de prior verdwijnt niet onder de data\n")
    alles_ok = test_clubkrimp_schaalt_mee_met_wedstrijden() and alles_ok

    print("\nDekking van de ronde (weigeren bij een half gedraaide ronde)\n")
    alles_ok = test_dekking_van_ronde() and alles_ok

    print("\nRegressietest multi_periode.py vs cvhj_model.py (horizon=1)\n")
    for ronde in rondes:
        for transfers in (1, 3):
            if not test_horizon_1_matcht_brute_force(ronde, transfers):
                alles_ok = False
        # En dezelfde vergelijking met een vervuilde naam in prijzen.csv. Dat
        # gebeurt in de echte data regelmatig, en het is de situatie waarin de
        # twee takken vroeger uiteenliepen -- zie vervuil_een_naam().
        if not test_horizon_1_matcht_brute_force(ronde, 1, vervuild=True):
            alles_ok = False

    print()
    for ronde in rondes:
        if not test_score_klopt_met_waardering(ronde):
            alles_ok = False
        if not test_ladder_loopt_op(ronde):
            alles_ok = False
    if not test_bank_per_ronde():
        alles_ok = False
    if not test_drempel_kiest_conservatief():
        alles_ok = False

    print()
    if not test_e_waarde():
        alles_ok = False
    if not test_inhaalronde_telt_mee():
        alles_ok = False

    print()
    if not GEDRAAID:
        sys.exit(
            "MISLUKT: er is geen enkele controle op echte data gedraaid -- elke test "
            "sloeg zichzelf over omdat programma.csv leeg is of ontbreekt.\n"
            "Dit is geen geslaagde test maar een afwezige test. Draai eerst "
            "scrape_programma.py.\n"
            "(Eerder eindigde deze suite hier met exitcode 0 en de mededeling dat de "
            "MILP overeenkwam met de brute-force zoeker -- zonder een enkele "
            "vergelijking te hebben gedaan. wekelijks.yml las dat als groen licht.)")

    print(f"{len(GEDRAAID)} controle(s) op echte data gedraaid.")
    if alles_ok:
        print("OK: horizon=1 komt in elk geval overeen met de brute-force zoeker.")
    else:
        sys.exit("MISLUKT: zie hierboven -- de MILP-formulering klopt niet "
                 "(afwijking van de brute-force zoeker, van de onafhankelijke "
                 "waardering, of van de transferregel).")


if __name__ == "__main__":
    main()
