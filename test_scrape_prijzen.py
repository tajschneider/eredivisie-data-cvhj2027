#!/usr/bin/env python3
"""
Regressietest voor scrape_prijzen.py's splits_status() en cvhj_model.py's
vind_bijna_match() -- het vangnet voor precies het faalpatroon dat Thomas op
6 september 2026 meldde: een advies om "Gjivai Zechiël" te transfereren voor
"Gjivai Zechiël" (dezelfde speler), veroorzaakt door een niet-gestript
statuswoord in prijzen.csv's naamkolom ("Gjivai Zechiël basis" i.p.v.
"Gjivai Zechiël") waardoor de naam niet meer matcht met selectie.csv.

Draai dit na elke wijziging aan STATUS_RE/splits_status() of aan
vind_bijna_match():

    python test_scrape_prijzen.py

Vereist geen CSV-bestanden -- alle invoer is synthetisch.
"""
import sys

from scrape_prijzen import splits_status


def test_splits_status():
    gevallen = [
        # (invoer, verwachte naam, verwachte rol)
        ("Sekou Sylla bank", "Sekou Sylla", "bank"),
        ("Calvin Stengs basis nieuw", "Calvin Stengs", "basis"),
        ("Gjivai Zechiël basis", "Gjivai Zechiël", "basis"),
        ("Gjivai Zechiël", "Gjivai Zechiël", ""),
        # De hoofdletterongevoelige fix (case 6 sept. 2026): een status-woord
        # met een andere hoofdletter moet nu ook gestript worden.
        ("Gjivai Zechiël Basis", "Gjivai Zechiël", "basis"),
        ("Gjivai Zechiël BASIS", "Gjivai Zechiël", "basis"),
        ("Calvin Stengs Bank", "Calvin Stengs", "bank"),
        ("Calvin Stengs Nieuw", "Calvin Stengs", ""),  # nieuw is een vlag, geen rol
        # Non-breaking space (\xa0), zoals &nbsp; uit HTML kan opleveren.
        ("Gjivai Zechiël\xa0basis", "Gjivai Zechiël", "basis"),
        # Haakjes rond het statuswoord mogen geen lege "()" achterlaten.
        ("Gjivai Zechiël (basis)", "Gjivai Zechiël", "basis"),
        # Blessuremarkering blijft ongewijzigd werken (regressie t.o.v. bestaand gedrag).
        ("Jordan Bos ! geblesseerd tot en met 1 januari", "Jordan Bos", ""),
    ]
    ok = True
    for invoer, verw_naam, verw_rol in gevallen:
        naam, status = splits_status(invoer)
        goed = naam == verw_naam and status["rol"] == verw_rol
        print(f"  {'OK  ' if goed else 'FOUT'} {invoer!r:45s} -> {naam!r}, rol={status['rol']!r}"
              + ("" if goed else f"  (verwacht {verw_naam!r}, rol={verw_rol!r})"))
        ok = ok and goed
    return ok


def test_status_restant():
    """De controle die scrape_prijzen.py na elke run zelf uitvoert.

    Hij moet een statuswoord vinden dat aan een naam blijft plakken, en met
    rust laten wat gewoon een Nederlandse achternaam is -- 'Nieuwkoop' mag
    geen vals alarm geven, anders leert het je de melding te negeren.
    """
    from scrape_prijzen import STATUS_RESTANT

    schoon = ["Bas Dost", "Sebastiaan Bornauw", "Nieuwkoop", "Bastian Nieuwkoop",
              "Basim Ahmed", "Gjivai Zechiël", "Tjaronn Chery", "Nieuwenhuis"]
    vervuild = ["Tjaronn Chery basis", "Kjetil Haug nieuw", "Rafik El Arguioui bank",
                "Gjivai Zechiël Basis", "Iemand basisspeler", "Iemand bankzitter"]
    ok = True
    for n in schoon:
        goed = STATUS_RESTANT.search(n) is None
        if not goed:
            print(f"  FOUT {n!r} wordt ten onrechte als vervuild gezien")
        ok = ok and goed
    for n in vervuild:
        goed = STATUS_RESTANT.search(n) is not None
        if not goed:
            print(f"  FOUT {n!r} wordt niet als vervuild herkend")
        ok = ok and goed
    if ok:
        print(f"  OK   {len(schoon)} schone namen met rust gelaten, "
              f"{len(vervuild)} vervuilde namen herkend")
    return ok


def test_vind_bijna_match():
    import cvhj_model as m

    pool = [
        {"speler": "Gjivai Zechiël basis", "club": "Feyenoord", "E": 7.60},
        {"speler": "Calvin Stengs", "club": "Feyenoord", "E": 5.0},
        {"speler": "Jordan Bos", "club": "AZ", "E": 4.0},
    ]
    ok = True

    # 1. De hoofdcasus: een vervuilde naam in de pool moet gevonden worden.
    y = m.vind_bijna_match("Gjivai Zechiël", "Feyenoord", pool)
    goed = y is not None and y["speler"] == "Gjivai Zechiël basis"
    print(f"  {'OK  ' if goed else 'FOUT'} vind_bijna_match('Gjivai Zechiël', 'Feyenoord', ...) -> "
          f"{y['speler'] if y else None!r}")
    ok = ok and goed

    # 2. Andere club: geen match, ook al is de naam (bijna) gelijk.
    y = m.vind_bijna_match("Gjivai Zechiël", "AZ", pool)
    goed = y is None
    print(f"  {'OK  ' if goed else 'FOUT'} andere club -> geen match ({y!r})")
    ok = ok and goed

    # 3. Compleet andere speler, zelfde club: geen match.
    y = m.vind_bijna_match("Ramiz Zerrouki", "Feyenoord", pool)
    goed = y is None
    print(f"  {'OK  ' if goed else 'FOUT'} andere speler, zelfde club -> geen match ({y!r})")
    ok = ok and goed

    # 4. Exacte match hoort hier NIET als "bijna"-match uit te komen (die wordt
    #    al gewoon rechtstreeks gematcht, dit vangnet is alleen voor het niet-
    #    exacte geval).
    y = m.vind_bijna_match("Calvin Stengs", "Feyenoord", pool)
    goed = y is None
    print(f"  {'OK  ' if goed else 'FOUT'} exacte match geeft geen bijna-match ({y!r})")
    ok = ok and goed

    return ok


# --------------------------------------------------------- vermoedelijke elf
# De opstellingsparser is drie keer omgevallen op een gewijzigde bron, en elke
# keer bleek dat pas uit een live run. Deze test bouwt de pagina na zoals de
# --debug van 23-10-2026 hem laat zien, zodat de LOGICA hier faalt in plaats
# van zaterdag in de scrape. Wat hieruit is overgenomen en dus gemeten is:
# de koppenreeks met hun niveaus, de elf starters als spelerslinks in het blok
# onder de h2 "Verwachte opstelling" met een h3 "PSV" erbinnen, geen enkel
# percentage naast een speler, en een FAQ die de spelers niet opnieuw linkt
# (16 links op de pagina, 16 uniek).
#
# Deze cases horen in een eigen bestand. Ze staan hier omdat tests.yml elk
# testbestand bij naam aanroept en grenzen.py een voorstel verbiedt dat
# .github/workflows/ aanraakt -- een nieuw bestand zou dus nooit draaien, en
# een test die niet draait is geen test. Wil je ze apart, voeg dan met de hand
# "python test_opstelling.py" toe aan tests.yml.
# Twee clubs, want een reparatie die alleen op PSV werkt is geen reparatie.
# Ajax voegt drie dingen toe die PSV niet heeft: het is de UITPLOEG (de
# kansenregel staat omgekeerd), er zijn VIER afwezigen in plaats van vijf (dus
# 15 spelerslinks op de pagina in plaats van 16, wat de terugval anders laat
# rekenen), en er staat een naam met een tussenvoegsel in ("Marc ter Stegen").
# Beide koppenreeksen komen letterlijk uit de --debug van 23-10-2026 en zijn
# identiek van opbouw, en dat is wat de kopanker-aanpak hier draagt.
_PSV = {
    "club": "PSV", "tegen": "Feyenoord", "thuis": True,
    "elf": [("matej-kovar", "Matej Kovar"), ("filip-kostic", "Filip Kostic"),
            ("armando-obispo", "Armando Obispo"), ("lutsharel-geertruida", "Lutsharel Geertruida"),
            ("sergino-dest", "Sergino Dest"), ("kodai-sano", "Kodai Sano"),
            ("mauro-junior", "Mauro Junior"), ("ayoni-santos", "Ayoni Santos"),
            ("dennis-man", "Dennis Man"), ("ivan-perisic", "Ivan Perisic"),
            ("mikkel-bro-hansen", "Mikkel Bro Hansen")],
    "afwezig": [("paul-wanner", "Paul Wanner", "blessure", ""),
                ("sam-lammers", "Sam Lammers", "blessure", ""),
                ("jerdy-schouten", "Jerdy Schouten", "blessure", "01-05-2027"),
                ("adamo-nagalo", "Adamo Nagalo", "schorsing", "28-01-2027"),
                ("alassane-plea", "Alassane Plea", "schorsing", "28-01-2027")],
}
_AJAX = {
    "club": "Ajax", "tegen": "Sparta Rotterdam", "thuis": False,
    "elf": [("marc-ter-stegen", "Marc ter Stegen"), ("owen-wijndal", "Owen Wijndal"),
            ("dies-janse", "Dies Janse"), ("aaron-bouwman", "Aaron Bouwman"),
            ("lucas-rosa", "Lucas Rosa"), ("sofyan-amrabat", "Sofyan Amrabat"),
            ("jorthy-mokio", "Jorthy Mokio"), ("oscar-gloukh", "Oscar Gloukh"),
            ("wout-weghorst", "Wout Weghorst"), ("mika-godts", "Mika Godts"),
            ("raul-moro", "Raul Moro")],
    "afwezig": [("oliver-valaker-edvardsen", "Oliver Valaker Edvardsen", "blessure", ""),
                ("kasper-dolberg", "Kasper Dolberg", "blessure", "01-07-2027"),
                ("steven-berghuis", "Steven Berghuis", "blessure", ""),
                ("daley-blind", "Daley Blind", "blessure", "")],
}


def test_duizendscheiding():
    """'1.080' minuten is 1080, niet 1,08.

    Op 09-11-2026 zakten zes seizoenstotalen van ~990 naar 1, precies toen de
    eerste spelers de 1.000 minuten passeerden. De bron schrijft decimalen met
    een komma ('Cijfer 6,84') en duizendtallen met een punt ('Min. 1.080');
    getal() leest een punt als decimaalpunt, en heel() rondde 1.08 af op 1.
    In de stand van 06-11 stonden 62 spelers op 910-999, dus dit liep elke
    ronde verder op.
    """
    import scrape_eredivisie as s

    gevallen = [
        ("1.080", 1080),    # Kovar, de rij die omviel
        ("1.014", 1014),    # Weghorst
        ("1.071", 1071),    # Zagaritis
        ("2.790", 2790),    # een vorig seizoen
        ("12.345", 12345),  # vijf cijfers
        ("990", 990),       # onder de grens, ongewijzigd
        ("12", 12),
        ("0", 0),
        ("", None),
        ("-", None),
        # GEEN duizendtal: te weinig cijfers achter de punt. Dat onderscheid is
        # de hele truc -- xG en prijzen moeten decimaal blijven.
        ("2.3", 2),
        ("15.00", 15),
        ("6,84", 7),        # komma-decimaal, afgerond
    ]
    ok = True
    for invoer, verwacht in gevallen:
        gekregen = s.heel_teller(invoer)
        goed = gekregen == verwacht
        if not goed:
            print(f"  FOUT heel_teller({invoer!r}) -> {gekregen!r} "
                  f"(verwacht {verwacht!r})")
        ok = ok and goed

    # getal() zelf moet ONGEMOEID blijven: scrape_statistieken.py rekent erop
    # dat een punt daar een decimaalpunt is, en test_statistieken.py legt dat
    # vast met ("1.238", 1.238).
    if s.getal("2.3") != 2.3:
        print(f"  FOUT getal('2.3') -> {s.getal('2.3')!r}, moet 2.3 blijven")
        ok = False

    if ok:
        print(f"  OK   {len(gevallen)} getalformaten: duizendscheiding wel, "
              f"decimalen ongemoeid")
    return ok


def test_kaartdelta_onmeetbaar():
    """Een kaartensprong die in een wedstrijd niet kan, hoort leeg te zijn.

    Kaarten komen van een top-40-ranglijst. Wie eronder zit wordt als 0
    vastgelegd, niet als onbekend; komt hij erboven, dan belandt zijn hele
    seizoenstotaal in een ronde-delta. Zo kreeg Zagaritis in ronde 11 geel=2
    en kregen Linssen, Van Crooij en Waem in ronde 12 geel=3.

    Hoogstens een gele en een rode per wedstrijd, dus de grens schaalt mee met
    het venster. Een tweede gele IN dezelfde wedstrijd is de rode, dus met een
    rode erbij mag er een extra gele zijn.

    Onderaan staat dezelfde familie van de andere kant: een NEGATIEF verschil.
    Dat hoort ook leeg te zijn en niet 0.
    """
    import scrape_eredivisie as s

    def sp(sid, **kw):
        r = {"speler_id": sid, "speler": sid, "club": "PSV",
             "positie": "Defender", "duels": 0, "basisplaatsen": 0,
             "minuten": 0, "goals": 0, "assists": 0, "geel": 0, "rood": 0,
             "reddingen": 0, "nul_achter": 0}
        r.update(kw)
        return r

    gevallen = [
        ("onzichtbaar -> top40 met 2", sp("a", duels=10, minuten=900),
         sp("a", duels=11, minuten=990, geel=2), [12], "geel", ""),
        ("onzichtbaar -> top40 met 3", sp("b", duels=11, minuten=950),
         sp("b", duels=12, minuten=1040, geel=3), [12], "geel", ""),
        ("echte enkele gele", sp("c", duels=10, minuten=900, geel=1),
         sp("c", duels=11, minuten=990, geel=2), [12], "geel", 1),
        ("twee geel MET rood", sp("d", duels=10, minuten=900, geel=1),
         sp("d", duels=11, minuten=960, geel=3, rood=1), [12], "geel", 2),
        ("geen kaarten", sp("e", duels=10, minuten=900),
         sp("e", duels=11, minuten=990), [12], "geel", 0),
        ("twee rood zonder reden", sp("f", duels=10, minuten=900),
         sp("f", duels=11, minuten=990, rood=2), [12], "rood", ""),
        ("venster van twee: 2 geel mag", sp("g", duels=9, minuten=800, geel=1),
         sp("g", duels=11, minuten=980, geel=3), [11, 12], "geel", 2),
        ("venster van twee: 3 geel niet", sp("h", duels=9, minuten=800),
         sp("h", duels=11, minuten=980, geel=3), [11, 12], "geel", ""),

        # EN EEN NEGATIEF VERSCHIL, dezelfde familie: niet meetbaar.
        #
        # Op 27-11-2026 stond in ronde 13 bij jan-burger assists=-1 en bij
        # evan-rottier assists=-1. De bron had hun seizoenstotaal herzien van
        # 1 naar 0 en van 5 naar 4, en noemt die lagere getallen zelf. Het
        # verschil over het venster is dan de som van wat er in ronde 13
        # gebeurde en wat er van een eerdere ronde af ging, en die twee zijn
        # niet te scheiden. Een ronde met -1 assist bestaat niet, en 0 is een
        # bewering die we niet kunnen doen: misschien gaf hij er wel een en
        # werd er een oudere ingetrokken.
        ("jan-burger: assists omlaag terwijl hij speelde",
         sp("burger", duels=6, minuten=82, assists=1),
         sp("burger", duels=7, minuten=163, assists=0), [13], "assists", ""),
        ("evan-rottier: idem, met meer minuten",
         sp("rottier", duels=12, basisplaatsen=11, minuten=974, goals=2, assists=5),
         sp("rottier", duels=13, basisplaatsen=11, minuten=1064, goals=2, assists=4),
         [13], "assists", ""),
        # maar de minuten van die ronde blijven wel staan -- leeg maken wat
        # je niet weet, niet wat je wel weet
        ("en zijn minuten blijven gewoon staan",
         sp("rottier2", duels=12, minuten=974, assists=5),
         sp("rottier2", duels=13, minuten=1064, assists=4), [13], "minuten", 90),
        ("een echte nul blijft een nul",
         sp("gewoon", duels=12, minuten=1000, assists=2),
         sp("gewoon", duels=13, minuten=1090, assists=2), [13], "assists", 0),
        ("een goal minder: ook leeg",
         sp("goalweg", duels=12, minuten=1000, goals=3),
         sp("goalweg", duels=13, minuten=1090, goals=2), [13], "goals", ""),
    ]
    ok = True
    for naam, vorig, nu, rondes, kolom, verwacht in gevallen:
        uit = s.ronde_uit_verschil([vorig], [nu], rondes, "2026-11-10")
        gekregen = uit[0][kolom] if uit else "GEEN RIJ"
        if gekregen != verwacht:
            print(f"  FOUT {naam}: {kolom}={gekregen!r} "
                  f"(verwacht {verwacht!r})")
            ok = False

    # De andere tellers komen van de spelerspagina en die lijst is volledig;
    # daar blijft een verschil gewoon een verschil.
    u = s.ronde_uit_verschil(
        [sp("i", duels=10, minuten=900, goals=3, assists=2)],
        [sp("i", duels=11, minuten=990, goals=5, assists=4)],
        [12], "2026-11-10")[0]
    if (u["goals"], u["assists"], u["minuten"]) != (2, 2, 90):
        print(f"  FOUT andere tellers geraakt: {u['goals']}, {u['assists']}, "
              f"{u['minuten']}")
        ok = False

    if ok:
        print(f"  OK   {len(gevallen)} kaartdeltas, en de andere tellers "
              f"ongemoeid")
    return ok


def _kaart(slug, naam, percentage=None):
    """Een starter zoals de bron hem neerzet: een link met avatar en naam."""
    pct = f"<span>{percentage}%</span>" if percentage is not None else ""
    return (f'<a class="flex flex-col items-center" href="/eredivisie/speler/{slug}/">'
            f'<div class="relative">'
            f'<img alt="{naam}" src="https://cdn.example/1.png"/>'
            f'<span class="absolute -bottom-1 -right-1">9</span></div>'
            f'<span class="text-[11px]">{naam}</span>{pct}</a>')


def _pagina(d, met_percentage=False, faq_met_links=False, extra_links=0):
    club, tegen = d["club"], d["tegen"]
    rijen = "".join(_kaart(s, n, (90 - i) if met_percentage else None)
                    for i, (s, n) in enumerate(d["elf"]))
    afw = "".join(f'<div><a href="/eredivisie/speler/{s}/">{n}</a> {reden}'
                  + (f' &middot; verwacht terug rond {t}' if t else "") + '</div>'
                  for s, n, reden, t in d["afwezig"])
    faq = ("".join(f'<a href="/eredivisie/speler/{s}/">{n}</a>' for s, n in d["elf"][:4])
           if faq_met_links else "")
    rommel = "".join(f'<a href="/eredivisie/speler/vreemd-{i}/">Vreemd {i}</a>'
                     for i in range(extra_links))
    # De kansenregel staat in de volgorde thuis - uit, dus omgekeerd voor een
    # uitploeg. Alleen deze percentages staan nog op de pagina; als de parser
    # ze per ongeluk als basiskans oppikt, valt dat hier op.
    links, rechts = (club, tegen) if d["thuis"] else (tegen, club)
    return f"""<!doctype html><html><body>
<h1>Vermoedelijke opstelling {club} tegen {tegen}</h1>
<p>Kansen op {links} - {rechts} 48% {links} 21% gelijk {rechts} 31%</p>
<h2>Live: de officiele opstelling zodra die bekend is</h2>
<h2>Verwachte opstelling {club} tegen {tegen}</h2>
<h3>{club}</h3>
<div class="relative flex flex-col-reverse">{rijen}{rommel}</div>
<h2>Wat deze opstelling betekent</h2>
<h2>Blessures en schorsingen {club}</h2>
<div>{afw}</div>
<h2>Veelgestelde vragen</h2>
<h3>Wat is de vermoedelijke opstelling van {club}?</h3>
<p>{faq} De vermoedelijke opstelling staat hierboven.</p>
<h3>Welke spelers van {club} zijn geblesseerd of geschorst?</h3>
<p>Zie het blok hierboven.</p>
</body></html>"""


def test_vermoedelijke_elf():
    from bs4 import BeautifulSoup
    import scrape_eredivisie as s

    ok = True
    for d in (_PSV, _AJAX):
        club, n_elf, n_afw = d["club"], len(d["elf"]), len(d["afwezig"])
        print(f"  --- {club} ({'thuis' if d['thuis'] else 'uit'}, "
              f"{n_elf} starters, {n_afw} afwezigen) ---")

        def draai(html):
            return s.parse_opstelling(BeautifulSoup(html, "html.parser"), club)

        gevallen = []

        # 1. De pagina van vandaag: de elf, de afwezigen, GEEN percentages. Een
        #    lege kans_basis is geldig -- cvhj_model.lees_opstellingen() houdt
        #    de speler dan in de elf, en alleen dat lidmaatschap weegt mee. De
        #    namen moeten uit het alt-attribuut komen, dus met tussenvoegsel
        #    ("Marc ter Stegen") en niet uit de slug met hoofdletters.
        elf, afw = draai(_pagina(d))
        namen_goed = [e["speler"] for e in elf] == [n for _, n in d["elf"]]
        gevallen.append((len(elf) == n_elf and len(afw) == n_afw
                         and all(e["kans_basis"] == "" for e in elf) and namen_goed
                         and not ({e["speler_id"] for e in elf} & {a["speler_id"] for a in afw}),
                         f"zonder percentages: {len(elf)} starters, {len(afw)} afwezigen, "
                         f"kans leeg, namen letterlijk, geen overlap"))

        # 2. Zet de bron de percentages terug, dan worden ze weer opgepikt
        #    zonder dat hier iemand aan te pas komt.
        elf2, _ = draai(_pagina(d, met_percentage=True))
        gevallen.append((len(elf2) == n_elf and [e["kans_basis"] for e in elf2][:3] == [90, 89, 88],
                         f"met percentages: {[e['kans_basis'] for e in elf2][:3]}"))

        # 3. De FAQ die dezelfde spelers nog eens linkt -- de vervuiling die de
        #    afwezigenparser eerder op 15 namen bracht. Het blok moet erbuiten
        #    eindigen.
        elf3, _ = draai(_pagina(d, faq_met_links=True))
        gevallen.append((len(elf3) == n_elf, f"FAQ met dezelfde links: {len(elf3)} starters"))

        # 4. Vervuiling BINNEN het blok. Hier stond dat de parser dan NIETS mag
        #    afleveren: afkappen op elf zou de fout verbergen, en vijftien
        #    namen in een CSV zien er volwaardig uit. Dat was het juiste
        #    gedrag zolang vervuiling niet van een starter te onderscheiden
        #    viel.
        #
        #    Sinds 29-10-2026 kan dat wel. De bron zet de elf in een
        #    veldweergave waarin elke speler een avatar heeft; een losse
        #    tekstlink heeft die niet. parse_opstelling() houdt daarom alleen
        #    de links MET afbeelding over, en levert dan precies de elf.
        #
        #    De eis is daarmee STRENGER geworden, niet soepeler: hij moet nu
        #    de juiste elf teruggeven, in de juiste volgorde, zonder een
        #    enkele vreemde link -- "elf stuks" alleen zou ook kloppen als hij
        #    er vier echte inruilde voor vier vreemde.
        elf4, afw4 = draai(_pagina(d, extra_links=4))
        ids4 = [e["speler_id"] for e in elf4]
        vreemd = [i for i in ids4 if i.startswith("vreemd-")]
        gevallen.append((ids4 == [sl for sl, _ in d["elf"]] and not vreemd
                         and len(afw4) == n_afw,
                         f"vier vreemde links in het blok: {len(elf4)} starters, "
                         f"{len(vreemd)} vreemde erin (0 verwacht), "
                         f"volgorde gelijk aan de bron, afwezigen blijven {len(afw4)}"))

        # 5. Kop weg: terugval op de hele pagina. Die rust erop dat alle
        #    spelerslinks minus de afwezigen de elf zijn -- bij PSV 16-5, bij
        #    Ajax 15-4 -- en werkt alleen zolang het afwezigenblok gelezen wordt.
        elf5, _ = draai(_pagina(d).replace(
            f"<h2>Verwachte opstelling {club} tegen {d['tegen']}</h2>", "<h2>Elftal</h2>"))
        gevallen.append((len(elf5) == n_elf,
                         f"zonder de kop: {len(elf5)} starters via de terugval "
                         f"({n_elf + n_afw} links min {n_afw} afwezigen)"))

        # 6. De afwezigen BINNEN het kopblok, als kale tekstlinks. Dat is wat
        #    FC Groningen op 29-10-2026 liet omvallen terwijl zeventien andere
        #    clubs doorliepen: bij hen eindigde het blok toevallig voor die
        #    paragraaf, bij Groningen niet. Vijftien links in het blok, elf
        #    verwacht, dus niets afgeleverd -- en geen enkel signaal over de
        #    enige FC Groningen-speler in de ploeg.
        in_blok = _pagina(d).replace(
            "<h2>Wat deze opstelling betekent</h2>",
            "<p>Wie ontbreekt er op dit moment bij " + club + "? "
            + "".join(f'<a href="/eredivisie/speler/{s}/">{n}</a> {reden} '
                      for s, n, reden, _ in d["afwezig"])
            + "</p><h2>Wat deze opstelling betekent</h2>")
        elf6, afw6 = draai(in_blok)
        gevallen.append(([e["speler_id"] for e in elf6] == [sl for sl, _ in d["elf"]]
                         and len(afw6) == n_afw,
                         f"afwezigen binnen het kopblok: {len(elf6)} starters "
                         f"(de juiste), afwezigen blijven {len(afw6)}"))

        for goed, tekst in gevallen:
            print(f"  {'OK  ' if goed else 'FOUT'} {tekst}")
            ok = ok and goed
    return ok

# ------------------------------------------------- kolomformaat van spelers.csv
def test_spelers_formaat():
    """De afspraak tussen de scraper en het model over spelers.csv.

    Hier zat een stille tijdbom. De scraper schrijft sinds de ombouw naar
    momentopnamen een nieuw kolomformaat ZONDER de kolom `status`, en
    bouw_pool() las die zonder terugval. Dat is nooit opgevallen omdat het
    nieuwe formaat tot 23-10-2026 niet is weggeschreven: de eerste
    momentopname levert geen ronderijen op, en tussen de eerste en de tweede
    was geen ronde gespeeld. De eerste echte productierun zou een KeyError
    hebben gegeven op het model EN op zijn terugval.

    Twee dingen worden hier vastgelegd: dat het model beide formaten leest, en
    dat een formaatwissel de bestaande rijen niet weggooit.
    """
    import csv, tempfile
    from pathlib import Path
    import cvhj_model as m
    import scrape_eredivisie as s

    ok = True

    # 1. rijstatus(): de kolom wint als hij er is, anders afleiden.
    gevallen = [
        ({"status": "bank", "basis": 1, "minuten": 90}, "bank", "kolom wint van afleiding"),
        ({"basis": "1", "minuten": "90"}, "basis", "begon -> basis"),
        ({"basis": "0", "minuten": "23"}, "invaller", "speelde zonder te beginnen"),
        ({"basis": "0", "minuten": "0"}, "bank", "geen minuten -> bank, niet afwezig"),
        ({"basis": "", "minuten": ""}, "bank", "lege velden"),
        ({"basis": "2", "minuten": "170", "duels": "2"}, "basis", "vensterrij met twee basisplaatsen"),
    ]
    for rij, verwacht, waarom in gevallen:
        uit = m.rijstatus(rij)
        goed = uit == verwacht
        print(f"  {'OK  ' if goed else 'FOUT'} rijstatus: {waarom} -> {uit!r}")
        ok = ok and goed

    # "afwezig" mag NOOIT worden afgeleid: bouw_pool() slaat zo'n rij helemaal
    # over, en een rij met nul minuten hoort juist mee te tellen als een duel
    # waarin hij niet speelde.
    nooit = [m.rijstatus({"basis": b, "minuten": mi})
             for b in ("0", "", "1") for mi in ("0", "", "90")]
    goed = "afwezig" not in nooit
    print(f"  {'OK  ' if goed else 'FOUT'} rijstatus leidt nooit 'afwezig' af")
    ok = ok and goed

    # 2. bouw_pool() op BEIDE formaten, met dezelfde data.
    def rij(ronde, sid, oud):
        kern = {"ronde": str(ronde), "speler": sid.replace("-", " ").title(),
                "speler_id": sid, "club": "Ajax", "minuten": "90", "goals": "0",
                "basis": "1"}
        if oud:
            return {**kern, "status": "basis", "tegenstander": "PSV",
                    "thuis_uit": "thuis", "clean_sheet": "0", "ploegpunten": "3",
                    "datum": "", "afwezig_reden": "", "opgehaald": "2026-10-23"}
        return {**{c: "" for c in s.SPELER_COLS}, **kern,
                "duels": "1", "venster": str(ronde)}

    prijs = [{"team": "Ajax", "speler": "Speler Een", "positie": "Midfielder",
              "prijs": "2.0", "speler_id": "speler-een"}]
    # norm_club() verlaagt geen kapitalen, dus de sleutels zijn de clubnamen
    # zoals ze in de CSV's staan -- niet de kleine-letterversie.
    aanval = {"Ajax": 0.1, "PSV": 0.1}
    verdediging = {"Ajax": 0.0, "PSV": 0.0}
    uitkomst = {}
    for naam, oud in (("oud", True), ("nieuw", False)):
        rijen = [rij(ro, "speler-een", oud) for ro in range(4, 10)]
        try:
            pool = m.bouw_pool(prijs, rijen, aanval, verdediging, 0.1,
                               [("Ajax", "PSV")], {}, laatste_ronde=9)
            uitkomst[naam] = round(pool[0]["E"], 6) if pool else None
        except Exception as e:                                   # noqa: BLE001
            uitkomst[naam] = f"{type(e).__name__}: {e}"
    goed = (uitkomst["oud"] is not None and uitkomst["oud"] == uitkomst["nieuw"])
    print(f"  {'OK  ' if goed else 'FOUT'} bouw_pool: oud {uitkomst['oud']} == "
          f"nieuw {uitkomst['nieuw']}")
    ok = ok and goed

    # 3. schrijf(): een formaatwissel mag de bestaande rijen niet weggooien.
    map_ = Path(tempfile.mkdtemp())
    pad = map_ / "spelers.csv"
    oude_rijen = [rij(ro, f"speler-{i}", True) for ro in (7, 8, 9) for i in range(4)]
    with open(pad, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(oude_rijen[0]))
        w.writeheader(); w.writerows(oude_rijen)
    s.schrijf(pad, s.SPELER_COLS, [rij(10, "speler-0", False)],
              ["ronde", "speler_id", "club"])
    na = s.lees(pad)
    goed = (len(na) == len(oude_rijen) + 1
            and sorted({int(r["ronde"]) for r in na}) == [7, 8, 9, 10]
            and set(na[0]) == set(s.SPELER_COLS))
    print(f"  {'OK  ' if goed else 'FOUT'} schrijf: {len(oude_rijen)} oude rijen "
          f"-> {len(na)} totaal, ronden {sorted({int(r['ronde']) for r in na})}")
    ok = ok and goed

    # En het model moet dat geconverteerde bestand nog kunnen lezen. De
    # prijslijst moet wel over DEZE spelers gaan: speler-0 heeft rijen in de
    # ronden 7 t/m 9 (oud formaat) en een in ronde 10 (nieuw), dus hij komt uit
    # het geconverteerde bestand met beide soorten rijen tegelijk.
    prijs_na = [{"team": "Ajax", "speler": "Speler 0", "positie": "Midfielder",
                 "prijs": "2.0", "speler_id": "speler-0"}]
    try:
        pool = m.bouw_pool(prijs_na, na, aanval, verdediging, 0.1,
                           [("Ajax", "PSV")], {}, laatste_ronde=9)
        goed = len(pool) == 1 and pool[0]["duels"] == 3
    except Exception as e:                                       # noqa: BLE001
        goed, pool = False, f"{type(e).__name__}: {e}"
    print(f"  {'OK  ' if goed else 'FOUT'} model leest het geconverteerde bestand "
          f"({len(pool) if goed else pool})")
    return ok and goed


# --------------------------------------------- terugkeerdatum per ronde
def test_terugkeerdatum():
    """Een afwezige met een terugkeerdatum binnen de horizon doet vanaf die
    ronde weer mee -- en een datum die al verstreken is, telt niet.

    De bron levert deze datums sinds 23-10-2026, bij 18 van de 59 afwezigen.
    Ze zijn GROF: blessuredatums staan op de eerste van de maand, en zes
    schorsingen bij vier clubs delen twee datums twee dagen na elkaar. Een te
    late datum houdt iemand onnodig buiten de pool (dezelfde kant op als de
    oude blinde uitsluiting), een te vroege laat iemand toe die niet mag
    spelen. Daarom staan hier beide grenzen vast.
    """
    import datetime
    import cvhj_model as m

    morgen = (datetime.date.today() + datetime.timedelta(days=7)).isoformat()
    gisteren = (datetime.date.today() - datetime.timedelta(days=7)).isoformat()

    ok = True
    clubrijen = [{"ronde": "10", "datum": "2026-10-23"},
                 {"ronde": "10", "datum": "2026-10-25"},
                 {"ronde": "11", "datum": "2026-10-31"},
                 {"ronde": "12", "datum": ""},
                 {"ronde": "x", "datum": "2026-11-06"}]
    datums = m.ronde_datums(clubrijen)
    goed = datums == {"10": "2026-10-23", "11": "2026-10-31"} or datums == {10: "2026-10-23", 11: "2026-10-31"}
    print(f"  {'OK  ' if goed else 'FOUT'} ronde_datums: de EERSTE speeldag per "
          f"ronde, lege en onleesbare rijen overgeslagen -> {datums}")
    ok = ok and goed

    prijs = [{"team": "Ajax", "speler": "Speler Een", "positie": "Midfielder",
              "prijs": "2.0", "speler_id": "speler-een"}]
    spelerrijen = [{"ronde": str(ro), "speler": "Speler Een", "speler_id": "speler-een",
                    "club": "Ajax", "minuten": "90", "goals": "0", "basis": "1",
                    "status": "basis"} for ro in range(4, 10)]
    aanval, verdediging = {"Ajax": 0.1, "PSV": 0.1}, {"Ajax": 0.0, "PSV": 0.0}

    def pool(afwezig, peildatum):
        return m.bouw_pool(prijs, spelerrijen, aanval, verdediging, 0.1,
                           [("Ajax", "PSV")], {}, laatste_ronde=9,
                           afwezig=afwezig, peildatum=peildatum, meld=False)

    afw = {"speler-een": {"speler": "Speler Een", "club": "Ajax",
                          "reden": "schorsing", "verwacht_terug": morgen}}
    gevallen = [
        (None, None, 1, "geen afwezigenlijst: in de pool"),
        (afw, None, 0, "afwezig, geen peildatum: uitgesloten (oud gedrag)"),
        (afw, "2026-10-23", 0, "peildatum VOOR de terugkeerdatum: uitgesloten"),
        (afw, morgen, 1, "peildatum OP de terugkeerdatum: weer in de pool"),
        (afw, "2099-01-01", 1, "peildatum na de terugkeerdatum: in de pool"),
    ]
    for a, peil, verwacht, waarom in gevallen:
        n = len(pool(a, peil))
        goed = n == verwacht
        print(f"  {'OK  ' if goed else 'FOUT'} {waarom} -> {n} speler(s)")
        ok = ok and goed

    # Een verstreken datum telt niet: staat hij nog op de lijst, dan is de
    # lijst betrouwbaarder dan de datum.
    verstreken = {"speler-een": {**afw["speler-een"], "verwacht_terug": gisteren}}
    n = len(pool(verstreken, "2099-01-01"))
    goed = n == 0
    print(f"  {'OK  ' if goed else 'FOUT'} terugkeerdatum in het verleden -> "
          f"{n} speler(s), blijft uitgesloten")
    ok = ok and goed

    # Een onleesbare datum mag niemand vrijgeven.
    for rommel in ("binnenkort", "02-11-2026", "2026-11", ""):
        stuk = {"speler-een": {**afw["speler-een"], "verwacht_terug": rommel}}
        n = len(pool(stuk, "2099-01-01"))
        goed = n == 0
        print(f"  {'OK  ' if goed else 'FOUT'} onleesbare datum {rommel!r} -> "
              f"{n} speler(s), blijft uitgesloten")
        ok = ok and goed
    return ok


# ------------------------------------- seizoensstand als terugval voor stats
def test_stats_uit_seizoen():
    """spelers_seizoen.csv als terugval voor een ontbrekende spelerstats.csv.

    Zonder dat bestand droegen assists en kaarten EXACT NUL bij aan elke
    verwachting, terwijl een assist 5/4/3/2 punten waard is en een gele kaart
    -3. De seizoensmomentopname heeft die getallen gewoon -- maar geen xG, en
    daar zat de valkuil: met xg_per90 op 0 en een gematchte speler trok de
    doelpuntenbreuk IEDERE verwachting naar nul (som over de pool 648 -> 580,
    de topspelers het hardst). Daarom hangt het gewicht van die term nu aan de
    vraag of er werkelijk een xG-waarde is.
    """
    import csv, tempfile
    from pathlib import Path
    import cvhj_model as m

    ok = True
    map_ = Path(tempfile.mkdtemp())
    pad = map_ / "spelers_seizoen.csv"
    kolommen = ["opgehaald", "speler_id", "speler", "club", "positie", "duels",
                "basisplaatsen", "minuten", "goals", "assists", "overtredingen",
                "reddingen", "nul_achter", "cijfer", "geel", "rood", "status_tekst"]

    def rij(opgehaald, sid, minuten, goals=0, assists=0, geel=0, rood=0):
        return {**{k: "" for k in kolommen}, "opgehaald": opgehaald,
                "speler_id": sid, "speler": sid.replace("-", " ").title(),
                "club": "Ajax", "positie": "Midfielder", "minuten": str(minuten),
                "goals": str(goals), "assists": str(assists),
                "geel": str(geel), "rood": str(rood)}

    # Twee momentopnamen naast elkaar: alleen de nieuwste mag meedoen, anders
    # telt een speler dubbel en verdubbelt zijn seizoenstotaal.
    rijen = [rij("2026-10-19", "speler-een", 450, goals=2, assists=1),
             rij("2026-10-23", "speler-een", 810, goals=4, assists=3, geel=2),
             rij("2026-10-23", "speler-nul", 0, goals=0, assists=0)]
    with open(pad, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=kolommen)
        w.writeheader(); w.writerows(rijen)

    stats = m.stats_uit_seizoen(pad)
    sleutel = f"{m.norm('Speler Een')}|{m.norm('Ajax')}"
    e = (stats or {}).get(sleutel, {})
    gevallen = [
        (stats is not None and len(stats) == 1, f"alleen de nieuwste stand, "
         f"en niemand zonder minuten: {len(stats or {})} speler(s)"),
        (abs(e.get("minuten_90s", 0) - 9.0) < 1e-9, f"minuten_90s = 810/90 = "
         f"{e.get('minuten_90s')}"),
        (abs(e.get("assists_per90", 0) - 3/9) < 1e-9, f"assists_per90 = 3/9 = "
         f"{e.get('assists_per90')}"),
        (e.get("gele_kaarten") == 2.0, f"gele kaarten als TOTAAL, niet per 90: "
         f"{e.get('gele_kaarten')}"),
        (e.get("xg_per90") == 0.0 and e.get("xag_per90") == 0.0,
         "xg en xag blijven leeg -- de bron heeft ze niet"),
    ]
    for goed, tekst in gevallen:
        print(f"  {'OK  ' if goed else 'FOUT'} {tekst}")
        ok = ok and goed

    goed = m.stats_uit_seizoen(map_ / "bestaat-niet.csv") is None
    print(f"  {'OK  ' if goed else 'FOUT'} ontbrekend bestand -> None")
    ok = ok and goed

    # De kern: een bron ZONDER xG mag de doelpuntenschatting niet aanraken.
    prijs = [{"team": "Ajax", "speler": "Speler Een", "positie": "Midfielder",
              "prijs": "2.0", "speler_id": "speler-een"}]
    spelerrijen = [{"ronde": str(ro), "speler": "Speler Een", "speler_id": "speler-een",
                    "club": "Ajax", "minuten": "90", "goals": "1", "basis": "1",
                    "status": "basis"} for ro in range(4, 10)]
    aanval, verdediging = {"Ajax": 0.1, "PSV": 0.1}, {"Ajax": 0.0, "PSV": 0.0}

    def e_van(fb):
        p = m.bouw_pool(prijs, spelerrijen, aanval, verdediging, 0.1,
                        [("Ajax", "PSV")], {}, laatste_ronde=9, fbref=fb, meld=False)
        return p[0]["E"] if p else None

    zonder = e_van(None)
    met_seizoen = e_van(stats)
    # xg kunstmatig gevuld: dan MOET de doelpuntenterm wel meebewegen, anders
    # is de schakelaar te grof en doet echte xG ook niets meer.
    met_xg = e_van({sleutel: {**stats[sleutel], "xg_per90": 0.9}})
    goed = met_seizoen > zonder
    print(f"  {'OK  ' if goed else 'FOUT'} assists tellen mee: E {zonder:.3f} -> "
          f"{met_seizoen:.3f} (hoger verwacht)")
    ok = ok and goed
    goed = abs(met_xg - met_seizoen) > 1e-6
    print(f"  {'OK  ' if goed else 'FOUT'} met echte xG beweegt de doelpuntenterm "
          f"wel: E {met_seizoen:.3f} -> {met_xg:.3f}")
    return ok and goed


def test_reddingspunten():
    """De reddingsterm moet aan de constanten hangen, en alleen bij keepers.

    De constante stond op 1.6 zonder dat er ooit aan gerekend was. Gemeten op
    20 keepers met >=270 minuten (510 reddingen in 155 hele wedstrijden) komt
    er 2.4 uit: 3.257 reddingen per 90 tegen 1.353 verwachte tegengoals per
    90. De oude waarde gaf 0.433 punt per 90 waar 0.651 +/- 0.041 werd
    gemeten, een gat van 5.3 standaardfouten.

    Deze test controleert niet of 2.4 het juiste getal is -- dat is een
    meting, geen eigenschap van de code. Hij controleert dat de term
    daadwerkelijk aan de constanten hangt en lineair meebeweegt, zodat een
    volgende herijking ook echt doorwerkt, en dat hij veldspelers niet raakt.
    """
    import cvhj_model as m

    ok = True
    prijs = [{"team": "Ajax", "speler": "De Keeper", "positie": "Goalkeeper",
              "prijs": "2.0", "speler_id": "de-keeper"},
             {"team": "Ajax", "speler": "De Spits", "positie": "Forward",
              "prijs": "2.0", "speler_id": "de-spits"}]
    spelerrijen = [{"ronde": str(ro), "speler": naam, "speler_id": sid,
                    "club": "Ajax", "minuten": "90", "goals": "0", "basis": "1",
                    "status": "basis"}
                   for ro in range(4, 10)
                   for naam, sid in (("De Keeper", "de-keeper"), ("De Spits", "de-spits"))]
    # PSV een flinke aanval geven, zodat er werkelijk tegendoelpunten verwacht
    # worden -- met lt = 0 zou de hele term 0 zijn en zou de test niets zeggen.
    aanval, verdediging = {"Ajax": 0.1, "PSV": 0.6}, {"Ajax": 0.0, "PSV": 0.0}

    def e_van(k):
        bewaard = m.REDDINGEN_PER_TEGENGOAL
        m.REDDINGEN_PER_TEGENGOAL = k
        try:
            pool = m.bouw_pool(prijs, spelerrijen, aanval, verdediging, 0.1,
                               [("Ajax", "PSV")], {}, laatste_ronde=9, meld=False)
            return {p["speler_id"]: p["E"] for p in pool}
        finally:
            m.REDDINGEN_PER_TEGENGOAL = bewaard

    uit0, uit1, uit2 = e_van(0.0), e_van(2.4), e_van(4.8)
    term1 = uit1["de-keeper"] - uit0["de-keeper"]
    term2 = uit2["de-keeper"] - uit0["de-keeper"]

    gevallen = [
        (m.REDDINGEN_PER_PUNT == 5,
         f"1 punt per 5 reddingen is een spelregel: REDDINGEN_PER_PUNT = "
         f"{m.REDDINGEN_PER_PUNT}"),
        (abs(m.REDDINGEN_PER_TEGENGOAL - 2.4) < 1e-9,
         f"de gemeten constante staat op 2.4 (nu {m.REDDINGEN_PER_TEGENGOAL}) -- "
         f"wijzig je die, werk dan de meting in cvhj_model.py bij"),
        (term1 > 0.01,
         f"de keeper krijgt werkelijk reddingspunten: {term1:.3f}"),
        (abs(term2 - 2 * term1) < 1e-9,
         f"de term is lineair in de constante: {term1:.3f} -> {term2:.3f} "
         f"(tweemaal verwacht)"),
        (abs(uit0["de-spits"] - uit1["de-spits"]) < 1e-9,
         f"de spits blijft onaangeroerd: {uit0['de-spits']:.3f} vs "
         f"{uit1['de-spits']:.3f}"),
    ]
    for goed, tekst in gevallen:
        print(f"  {'OK  ' if goed else 'FOUT'} {tekst}")
        ok = ok and goed

    # En de richting van het bedrag: met de oude 1.6 lag de keeper lager. Hoe
    # veel precies hangt af van de tegenstander in de fixture -- PSV heeft hier
    # bewust een zware aanval, dus het is meer dan de ~0.22 punt die bij een
    # competitiegemiddelde tegenstander hoort. De grens is daarom ruim: de test
    # hoort te vallen als de term niet meer meebeweegt, niet als iemand de
    # fixture bijstelt.
    oud = e_van(1.6)["de-keeper"]
    winst = uit1["de-keeper"] - oud
    verwacht = term1 * (2.4 - 1.6) / 2.4
    goed = abs(winst - verwacht) < 1e-9 and winst > 0
    print(f"  {'OK  ' if goed else 'FOUT'} herijking levert de keeper "
          f"{winst:+.3f} punt op, precies (2.4-1.6)/2.4 van de hele term "
          f"({verwacht:+.3f})")
    return ok and goed


def test_premiumkolommen_worden_niet_gelezen():
    """De betaalde kolommen mogen ook niet gelezen worden als ze ER STAAN.

    Dit is het hek om een betaalmuur. `Verwachte punten`, `Totaal` en
    `Per miljoen` zijn gemaskeerd voor bezoekers zonder Premium: je krijgt per
    request andere getallen (gemeten 23 oktober: uniform over [1,4], veranderd
    voor ALLE 507 spelers tussen twee scrapes terwijl prijs/positie/club/naam
    voor 0 van de 507 veranderden). Ze hier weer inlezen haalt een betaalmuur
    omlaag EN voert ruis het model in -- vandaar een test en niet alleen een
    opmerking in de code.

    De fixture zet die kolommen bewust wél op de pagina. Een test met een
    pagina zonder die kolommen zou altijd slagen en dus niets bewaken.
    """
    from scrape_prijzen import parse_rijen

    html = """<table>
      <tr><th>Speler</th><th>Club</th><th>Positie</th><th>Waarde</th>
          <th>Behaald</th><th>Verwachte punten</th><th>Totaal</th>
          <th>Per miljoen</th><th>Basiskans</th></tr>
      <tr><td><a href="/speler/jan-jansen">Jan Jansen</a></td><td>Ajax</td>
          <td>Middenvelder</td><td>2,5 mln</td>
          <td>41,0</td><td>3,17</td><td>2.683</td><td>473</td><td>82%</td></tr>
      <tr><td><a href="/speler/piet-pieters">Piet Pieters</a></td><td>PSV</td>
          <td>Verdediger</td><td>1,5 mln</td>
          <td>-7,0</td><td>1,04</td><td>1.954</td><td>488</td><td>61%</td></tr>
    </table>"""
    rijen, _, _ = parse_rijen(html)

    ok = True
    goed = len(rijen) == 2
    print(f"  {'OK  ' if goed else 'FOUT'} twee spelers gelezen ({len(rijen)})")
    ok = ok and goed
    if not goed:
        return False

    # 1. De betaalde kolommen komen in geen enkele rij voor, onder geen naam.
    verboden = ("verwacht", "totaal", "per_miljoen", "per miljoen", "basiskans")
    for r in rijen:
        gevonden = [k for k in r if any(v in k.lower() for v in verboden)]
        goed = not gevonden
        print(f"  {'OK  ' if goed else 'FOUT'} {r['speler']:14s} geen betaalde kolom "
              f"in de uitvoer{'' if goed else f': {gevonden}'}")
        ok = ok and goed

    # 2. 'behaald' wordt wel gelezen, en met het juiste teken -- die kolom is
    #    niet gemaskeerd en is de enige grondwaarheid die het project heeft.
    verw = {"Jan Jansen": 41.0, "Piet Pieters": -7.0}
    for r in rijen:
        goed = r["behaald"] == verw[r["speler"]]
        print(f"  {'OK  ' if goed else 'FOUT'} {r['speler']:14s} behaald = "
              f"{r['behaald']!r} (verwacht {verw[r['speler']]})")
        ok = ok and goed

    # 3. De prijs is niet per ongeluk uit een van de puntenkolommen gehaald.
    prijzen = {r["speler"]: r["prijs"] for r in rijen}
    goed = prijzen == {"Jan Jansen": "2.50", "Piet Pieters": "1.50"}
    print(f"  {'OK  ' if goed else 'FOUT'} prijzen ongemoeid: {prijzen}")
    return ok and goed


def test_eerste_wissels_vervuilt_de_elf_niet():
    """Op 26-10-2026 zette de bron "Eerste wissels:" in het opstellingsblok.

    Zeven extra spelerslinks, binnen dezelfde h2 als de elf. De teller kwam op
    18 en de aannemelijkheidscontrole weigerde weg te schrijven -- bij ALLE 18
    clubs tegelijk. Dat was het juiste gedrag (18 spelers wegschrijven als een
    basiself is erger), maar het betekende wel een week zonder opstellingsdata.

    De afwezigen werden al op speler_id weggefilterd; invallers zijn niet
    afwezig, dus daar hielp dat niet.

    De oplossing ankert op STRUCTUUR: de elf staan in <li> binnen <ul>, de
    andere spelers in <p>. Filteren op de tekst "Eerste wissels" zou werken tot
    de bron die zin anders formuleert, en precies dat gebeurde op 19-10-2026
    met "Niet beschikbaar:".

    In dezelfde wijziging kwamen de percentages terug, nu in een <span> NA
    </a> binnen dezelfde <li>. Het oude venster liep tot </a> en miste ze dus.
    """
    import scrape_eredivisie as s
    from bs4 import BeautifulSoup

    def speler(nr, slug, naam, pct=None):
        extra = f'<span class="ml-auto font-mono">{pct}%</span>' if pct is not None else ""
        return (f'<li><span class="w-6">{nr}</span>'
                f'<a href="/eredivisie/speler/{slug}/">{naam}</a>{extra}</li>')

    elf = [("32", "matej-kovar", "Matej Kovar", 91), ("8", "sergino-dest", "Sergino Dest", 85),
           ("4", "armando-obispo", "Armando Obispo", 80), ("18", "filip-kostic", "Filip Kostic", 68),
           ("2", "lutsharel-geertruida", "L Geertruida", 68), ("20", "guus-til", "Guus Til", 88),
           ("17", "mauro-junior", "Mauro Junior", 88), ("24", "kodai-sano", "Kodai Sano", 87),
           ("5", "ivan-perisic", "Ivan Perisic", 58), ("19", "esmir-b", "Esmir B", 51),
           ("7", "ruben-van-bommel", "Ruben van Bommel", 62)]
    afwezig = ["paul-wanner", "ricardo-pepi", "alassane-plea"]
    wissels = ["sven-mijnans", "ayoni-santos", "dennis-man", "ryan-flamingo",
               "sami-ouaissa", "noah-fernandez", "yarek-gasiorowski"]

    def links(slugs):
        return ", ".join(f'<a href="/eredivisie/speler/{x}/">{x}</a>' for x in slugs)

    def pagina(met_percentage, met_wissels):
        r = [speler(*x) if met_percentage else speler(x[0], x[1], x[2]) for x in elf]
        w = f'<p><span>Eerste wissels:</span> {links(wissels)}.</p>' if met_wissels else ""
        return (f'<html><body><h1>Vermoedelijke opstelling PSV tegen Willem II</h1>'
                f'<h2>Live: de officiele opstelling</h2>'
                f'<h2>Verwachte opstelling PSV tegen Willem II</h2>'
                f'<div><p>Keeper</p><ul>{r[0]}</ul></div>'
                f'<div><p>Verdediging</p><ul>{"".join(r[1:5])}</ul></div>'
                f'<div><p>Middenveld</p><ul>{"".join(r[5:10])}</ul></div>'
                f'<div><p>Aanval</p><ul>{r[10]}</ul></div>'
                f'<p><span>Niet beschikbaar:</span> {links(afwezig)} (blessure).</p>'
                f'{w}'
                f'<h2>Wat deze opstelling betekent</h2>'
                f'<h2>Blessures en schorsingen PSV</h2>'
                f'<p><a href="/eredivisie/speler/paul-wanner/">Paul Wanner</a> blessure</p>'
                f'</body></html>')

    ok = True
    gevallen = [
        ("met wissels en percentages (de pagina van 26-10)", True, True, 11),
        ("met wissels, zonder percentages", False, True, 0),
        ("zonder wissels, zonder percentages (zoals 23-10)", False, False, 0),
        ("zonder wissels, met percentages", True, False, 11),
    ]
    for wat, pct, wis, verw_kansen in gevallen:
        rij, _ = s.parse_opstelling(BeautifulSoup(pagina(pct, wis), "html.parser"), "PSV")
        kansen = sum(1 for x in rij if x["kans_basis"] != "")
        goed = len(rij) == 11 and kansen == verw_kansen
        print(f"  {'OK  ' if goed else 'FOUT'} {wat}: {len(rij)} spelers, "
              f"{kansen} kansen (verwacht 11 en {verw_kansen})")
        ok = ok and goed

    # De percentages horen bij de JUISTE speler: het venster mag niet
    # doorlopen naar de volgende <li>.
    rij, _ = s.parse_opstelling(BeautifulSoup(pagina(True, True), "html.parser"), "PSV")
    paren = {x["speler_id"]: x["kans_basis"] for x in rij}
    verwacht = {x[1]: x[3] for x in elf}
    fout = {k: (paren.get(k), v) for k, v in verwacht.items() if paren.get(k) != v}
    goed = not fout
    print(f"  {'OK  ' if goed else 'FOUT'} elk percentage bij de juiste speler"
          f"{'' if goed else f': {fout}'}")
    return ok and goed


def test_kaarten_top40():
    """De zichtbare kaartenlijst is een TOP-N; de JSON-LD is de volledige.

    Op 26-10-2026 lieten drie controles tegelijk af. Zes spelers gingen van 2
    naar 0 gele kaarten en Lucas Rosa van 0 naar 3 -- in een ronde waarin dat
    allebei onmogelijk is. Oorzaak: de tabel toont 40 rijen terwijl de pagina
    zelf "numberOfItems": 175 meldt. Een speler met 2 kaarten viel uit de top
    toen er genoeg spelers op 3 kwamen, en kreeg 0 toegekend omdat een slug
    die niet in de lijst stond terugviel op nul.

    Drie niveaus, en de test controleert alle drie: zichtbare lijst (met
    slug), JSON-LD (op naam en club), en anders LEEG -- niet nul. Het verschil
    tussen "nul kaarten" en "niet in de lijst" is precies waar dit op stuk
    liep.
    """
    import scrape_eredivisie as s
    from bs4 import BeautifulSoup

    jsonld = ('{"@context":"https://schema.org","@type":"ItemList",'
              '"numberOfItems":175,"itemListElement":['
              '{"@type":"ListItem","position":1,"name":"Ayoub Oufkir",'
              '"description":"Ayoub Oufkir (AZ): 4 gele kaarten"},'
              '{"@type":"ListItem","position":8,"name":"Shiloh \u0027t Zand",'
              '"description":"Shiloh \u0027t Zand (Fortuna Sittard): 3 gele kaarten"},'
              '{"@type":"ListItem","position":60,"name":"Youri Baas",'
              '"description":"Youri Baas (Ajax): 2 gele kaarten"}]}')
    html = (f'<html><body>'
            f'<script type="application/ld+json">{jsonld}</script>'
            f'<script type="application/ld+json">'
            f'{{"@type":"BreadcrumbList","itemListElement":[]}}</script>'
            f'</body></html>')
    uit = s.kaarten_uit_jsonld(BeautifulSoup(html, "html.parser"))

    ok = True
    goed = len(uit) == 3
    print(f"  {'OK  ' if goed else 'FOUT'} drie spelers uit de structured data "
          f"({len(uit)}); de BreadcrumbList telt niet mee")
    ok = ok and goed

    goed = uit.get((s.norm("Shiloh 't Zand"), s.norm("Fortuna Sittard"))) == 3
    print(f"  {'OK  ' if goed else 'FOUT'} een naam met een apostrof uit \\u0027 "
          f"wordt gelezen")
    ok = ok and goed

    gevallen = [
        ("staat in de zichtbare lijst", "ayoub-oufkir", "Ayoub Oufkir", "AZ",
         {"ayoub-oufkir": ("Ayoub Oufkir", "AZ", 4)}, 4),
        ("alleen in de JSON-LD (uit de top-40 gevallen)", "youri-baas",
         "Youri Baas", "Ajax", {}, 2),
        ("in geen van beide: LEEG, niet nul", "niemand", "Niemand", "Ajax", {}, ""),
    ]
    for wat, slug, naam, club, op_slug, verwacht in gevallen:
        w = s.kaarten_van(slug, naam, club, op_slug, uit)
        goed = w == verwacht and type(w) is type(verwacht)
        print(f"  {'OK  ' if goed else 'FOUT'} {wat}: {w!r} (verwacht {verwacht!r})")
        ok = ok and goed
    return ok


def test_speler_zonder_foto():
    """Een speler zonder pasfoto mag de hele club niet laten vallen.

    SC Cambuur leverde op 30-10-2026 tien spelers terwijl er elf in de
    opstelling stonden. Jason Ceka stond wel op de pagina, maar niet in het
    blok en niet bij de afwezigen: zijn link heeft geen <img>, en het
    avatarfilter van #28 houdt alleen links MET afbeelding over.

    Mijn eerste lezing was dat zijn kaart geen <a> had. Dat was fout, en de
    diagnostiek hielp daarbij: die meldde "10 in het blok, 10 met avatar",
    en beide getallen werden NA het filter gemeten -- dus ze waren per
    definitie gelijk. Een getal dat niet kan verschillen is geen controle.

    De weg is ZELFVALIDEREND: alleen precies elf is goed. Een afwezige of een
    invaller zonder foto mag er niet in meegelift komen.
    """
    import scrape_eredivisie as s
    from bs4 import BeautifulSoup

    def link(slug, naam, pct, foto=True):
        afb = (f'<img alt="{naam}" data-avatar="" src="https://cdn/x.png"/>'
               if foto else '<div class="bg-slate-200">?</div>')
        return (f'<a href="/eredivisie/speler/{slug}/">'
                f'<div class="relative">{afb}'
                f'<span class="absolute -bottom-1">{pct}%</span></div>'
                f'<span>{naam}</span></a>')

    elf = [("thijs-jansen", "Thijs Jansen", 88), ("morgan-costarelli", "M Costarelli", 71),
           ("billy-van-duijl", "Billy van Duijl", 80), ("ismael-baouf", "Ismael Baouf", 85),
           ("rik-mulders", "Rik Mulders", 77), ("nicky-souren", "Nicky Souren", 64),
           ("ilyes-hamache", "Ilyes Hamache", 82), ("rafik-el-arguioui", "R El Arguioui", 79),
           ("speler-negen", "Speler Negen", 70), ("speler-tien", "Speler Tien", 66),
           ("jason-ceka", "Jason Ceka", 58)]

    def pagina(zonder_foto=None, n=11, extra=""):
        k = "".join(link(sl, nm, pc, foto=(i != zonder_foto))
                    for i, (sl, nm, pc) in enumerate(elf[:n]))
        faq = "".join(f'<a href="/eredivisie/speler/{x}/">{x}</a> blessure '
                      for x in ("wout-asselman", "jamal-amofa", "derde-man"))
        return (f'<html><body>'
                f'<h1>Vermoedelijke opstelling SC Cambuur tegen Go Ahead Eagles</h1>'
                f'<h2>Verwachte opstelling SC Cambuur tegen Go Ahead Eagles</h2>'
                f'<div class="relative flex"><div class="flex">{k}</div>{extra}</div>'
                f'<h2>Wat deze opstelling betekent</h2>'
                f'<h2>Blessures en schorsingen SC Cambuur</h2>'
                f'<p>{faq}</p></body></html>')

    # Een afwezige zonder foto IN het blok mag niet als twaalfde meeliften:
    # dan zijn het twaalf links en is precies-elf niet gehaald.
    met_afwezige = link("wout-asselman", "Wout Asselman", 0, foto=False)

    ok = True
    gevallen = [
        ("elfde zonder foto (het Cambuur-geval)", pagina(zonder_foto=10), 11),
        ("alle elf met foto (de andere clubs)", pagina(), 11),
        ("eerste zonder foto", pagina(zonder_foto=0), 11),
        ("maar tien spelers: nog steeds weigeren", pagina(n=10), 0),
        ("afwezige zonder foto in het blok telt niet mee",
         pagina(zonder_foto=10, extra=met_afwezige), 11),
    ]
    for wat, html, verwacht in gevallen:
        rij, _ = s.parse_opstelling(BeautifulSoup(html, "html.parser"), "SC Cambuur")
        goed = len(rij) == verwacht
        print(f"  {'OK  ' if goed else 'FOUT'} {wat}: {len(rij)} spelers "
              f"(verwacht {verwacht})")
        ok = ok and goed

    # De speler zonder foto hoort er met zijn eigen slug, naam en percentage
    # in te staan -- niet als een lege rij die het aantal opvult.
    rij, _ = s.parse_opstelling(BeautifulSoup(pagina(zonder_foto=10),
                                              "html.parser"), "SC Cambuur")
    ids = [r["speler_id"] for r in rij]
    kansen = [r["kans_basis"] for r in rij]
    goed = ids == [sl for sl, _, _ in elf] and kansen == [p for _, _, p in elf]
    print(f"  {'OK  ' if goed else 'FOUT'} slugs en percentages blijven op hun "
          f"plaats{'' if goed else f': {ids[-2:]} / {kansen[-2:]}'}")
    return ok and goed


def test_overzicht_alle_clubs():
    """De sweep over alle 18 clubs moet afwijkingen vinden EN rust houden.

    Vier keer op rij werd een layoutwijziging bij een enkele club opgemerkt
    doordat die club niets opleverde, en toen per club gerepareerd. De sweep
    is het antwoord daarop: hij leest alle achttien en zegt in een tabel hoe
    elke pagina in elkaar zat, zodat drift te zien is voordat het een gat is.

    Twee eisen, en de tweede is de lastigste:
      1. een club zonder elf spelers, een onleesbare pagina of een terugval
         op de hele pagina is een FOUT (exitcode 1)
      2. een club die blijvend een andere route nodig heeft -- SC Cambuur met
         een speler zonder pasfoto -- is INFORMATIE. Anders staat die
         waarschuwing elke week aan, en dan leert het rapport je zichzelf
         over te slaan.
    """
    import scrape_eredivisie as s
    from bs4 import BeautifulSoup
    import io, contextlib, re

    def kaart(slug, naam, pct, foto=True):
        afb = (f'<img alt="{naam}" data-avatar="" src="x.png"/>' if foto
               else '<div class="bg-slate-200">?</div>')
        return (f'<a href="/eredivisie/speler/{slug}/"><div class="relative">'
                f'{afb}<span class="absolute">{pct}%</span></div>'
                f'<span>{naam}</span></a>')

    def pagina(club, n=11, zonder_foto=None, geen_blok=False):
        k = "".join(kaart(f"{s.norm(club)}-sp{i}", f"Speler {i}", 90 - i,
                          foto=(i != zonder_foto)) for i in range(n))
        blok = k if geen_blok else f'<div class="relative flex">{k}</div>'
        kop = "" if geen_blok else f'<h2>Verwachte opstelling {club} tegen X</h2>'
        return BeautifulSoup(
            f'<html><body><h1>Vermoedelijke opstelling {club} tegen X</h1>{kop}'
            f'{blok}<h2>Wat deze opstelling betekent</h2>'
            f'<h2>Blessures en schorsingen {club}</h2>'
            f'<p><a href="/eredivisie/speler/afw-1/">A</a> blessure</p>'
            f'</body></html>', "html.parser")

    clubs = list(s.CLUB_SLUG.values())
    echte_get = s.get

    # MET GITHUB_ACTIONS AAN, en dat is de pointe van deze test geworden.
    # Het annotatiepad draait alleen binnen Actions EN alleen als een club
    # faalt, dus het werd nooit geoefend: lokaal niet omdat de variabele er
    # niet is, in CI niet omdat er geen club faalde. Een verwijzing naar een
    # verdwenen veld bleef daardoor staan tot een test met een falende club
    # hem raakte (KeyError: 'kaarten', 30-10-2026). Een pad dat alleen bij
    # een storing loopt, moet in de test juist wel lopen.
    import os, tempfile
    def draai(plan):
        def nep(url):
            club = s.CLUB_SLUG[re.search(r"/eredivisie/([^/]+)/opstelling",
                                         url).group(1)]
            return pagina(club, **plan.get(club, {}))
        s.get = nep
        buf = io.StringIO()
        bewaard = {k: os.environ.get(k)
                   for k in ("GITHUB_ACTIONS", "GITHUB_STEP_SUMMARY")}
        samenvatting = os.path.join(tempfile.mkdtemp(), "samenvatting.md")
        os.environ["GITHUB_ACTIONS"] = "1"
        os.environ["GITHUB_STEP_SUMMARY"] = samenvatting
        try:
            with contextlib.redirect_stdout(buf):
                ok = s.overzicht_opstellingen()
        finally:
            s.get = echte_get
            for k, v in bewaard.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        uit = buf.getvalue()
        if os.path.exists(samenvatting):
            uit += "\n[SAMENVATTING]\n" + open(samenvatting,
                                                encoding="utf-8").read()
        return ok, uit

    ok = True
    # 1. Alles netjes: achttien keer elf, geen fout.
    goed, uit = draai({})
    g = goed and "Alle 18 clubs elf spelers" in uit
    print(f"  {'OK  ' if g else 'FOUT'} achttien nette clubs: geen fout gemeld")
    ok = ok and g

    # 2. Een club blijvend via de route voor een speler zonder pasfoto:
    #    informatie, GEEN fout.
    goed, uit = draai({clubs[3]: dict(zonder_foto=10)})
    g = goed and "afwijkend van" in uit and "!" not in uit
    print(f"  {'OK  ' if g else 'FOUT'} speler zonder foto bij een club: afwijking "
          f"gemeld, geen fout{'' if g else f' -- retour {goed}'}")
    ok = ok and g

    # 3. Een club zonder elf: WEL een fout, en de club wordt genoemd.
    goed, uit = draai({clubs[7]: dict(n=10)})
    g = (not goed) and "geen elf spelers" in uit and clubs[7] in uit
    print(f"  {'OK  ' if g else 'FOUT'} club met tien spelers: fout gemeld")
    ok = ok and g

    # 4. Terugval op de hele pagina: fout, want dan kan er vervuiling in.
    goed, uit = draai({clubs[5]: dict(geen_blok=True)})
    g = (not goed) and ("hele pagina" in uit or "geen elf spelers" in uit)
    print(f"  {'OK  ' if g else 'FOUT'} blok niet gevonden: fout gemeld")
    ok = ok and g

    # 5. De samenvatting mag alleen over DEZE run gaan.
    goed, uit = draai({})
    g = (f"{len(clubs)} van de {len(clubs)} clubs gelezen" in uit
         and "[SAMENVATTING]" in uit and "routes:" in uit.split("[SAMENVATTING]")[1])
    print(f"  {'OK  ' if g else 'FOUT'} samenvatting telt alleen deze run en "
          f"staat ook in de job-samenvatting")
    ok = ok and g

    # 6. Het annotatiepad: bij een falende club moeten de getallen mee, en
    #    dat mag geen KeyError opleveren op een veld dat niet meer bestaat.
    goed, uit = draai({clubs[7]: dict(n=10)})
    g = (not goed) and "::error title=" in uit and "in het kopblok" in uit
    print(f"  {'OK  ' if g else 'FOUT'} annotatie bij een falende club bevat "
          f"de getallen")
    return ok and g


def test_structuurtabel_in_het_rapport():
    """De structuurtabel hoort in controle.md, zonder de tellingen te raken.

    De broncontrole draait in de workflow VOOR het scrapen en haalt de
    achttien opstellingspagina's al op. De tabel komt daar dus gratis uit:
    geen extra request. Twee risico's om af te dekken:

      1. een blok mag geen controle WORDEN. Achttien clubs als achttien
         "ok"-regels maakt het rapport onleesbaar, en als het de tellingen
         opblaast gaat "0 fouten" iets anders betekenen dan gisteren.
      2. een formatter, niet twee. De sweep en de broncontrole gebruiken
         dezelfde tabelopmaak; zouden ze die elk zelf maken, dan ligt het
         verschil tussen twee rapporten na de eerste wijziging aan de opmaak
         in plaats van aan de bron.
    """
    import json, tempfile, os
    import scrape_eredivisie as s
    import controle as c

    st = {"PSV": {"route": "kop+avatars", "elf": 11, "links_pagina": 14,
                  "links_heel": 11, "links_blok": 11, "met_avatar": 11,
                  "ul": 0, "afwezig": 3, "kansen": [91, 88, 70], "buiten": []},
          "SC Cambuur": {"route": "kop+avatars+zonderfoto", "elf": 11,
                         "links_pagina": 14, "links_heel": 11, "links_blok": 10,
                         "met_avatar": 10, "ul": 0, "afwezig": 3,
                         "kansen": [88, 58], "buiten": []}}

    regels, routes = s.tabel_opstellingen(st)
    ok = True
    g = len(regels) == 1 + len(st) + 2 and len(routes) == 2
    print(f"  {'OK  ' if g else 'FOUT'} tabel: kop, {len(st)} clubs en een "
          f"routeregel ({len(regels)} regels, {len(routes)} routes)")
    ok = ok and g

    g = any("zonderfoto" in r and "SC Cambuur" in r for r in regels)
    print(f"  {'OK  ' if g else 'FOUT'} de route staat per club in de tabel")
    ok = ok and g

    r = c.Rapport()
    r.ok("proef", "een geslaagde controle")
    voor = (len(r.regels), len(r.fouten), len(r.waarschuwingen))
    r.blok("opstellingen: structuur van de clubpagina's", regels)
    na = (len(r.regels), len(r.fouten), len(r.waarschuwingen))
    g = voor == na
    print(f"  {'OK  ' if g else 'FOUT'} een blok verandert de tellingen niet "
          f"({voor} -> {na})")
    ok = ok and g

    map_ = tempfile.mkdtemp()
    md, js = os.path.join(map_, "c.md"), os.path.join(map_, "c.json")
    r.schrijf(md, js)
    tekst = open(md, encoding="utf-8").read()
    d = json.load(open(js, encoding="utf-8"))
    g = ("## opstellingen: structuur van de clubpagina's" in tekst
         and "SC Cambuur" in tekst and tekst.count("```") == 2
         and d["controles"] == 1 and d["fouten"] == 0
         and "SC Cambuur" in "\n".join(
             d["blokken"]["opstellingen: structuur van de clubpagina's"]))
    print(f"  {'OK  ' if g else 'FOUT'} blok staat in controle.md en "
          f"controle.json, controles blijft {d['controles']}")
    return ok and g


def test_minuut_revisie_versus_kapotte_teller():
    """Een minuut minder is een herrekening; een feit minder is een fout.

    Op 30-10-2026 zakten drie spelers elk precies een minuut terwijl al hun
    andere tellers gelijk bleven. De controle keurde de scrape daarop af en
    de verse data werd weggegooid -- op de dag voor een transferdeadline.

    Een parser die omvalt verliest een hele wedstrijd of een hele speler:
    dan zakt minuten met tientallen EN zakken duels en basisplaatsen mee.
    Een enkele minuut terwijl de rest op de komma gelijk blijft, kan de bron
    zelf: hij herrekent speelminuten en rondt anders af.

    Deze test legt vast dat het onderscheid ook werkt wanneer het misleidend
    lijkt: een minuut minder MET een duel minder is wel een fout. En er moet
    een bovengrens blijven staan, anders is de drempel een achterdeur.

    Die bovengrens stond op 2 en dekte zes weken waarnemingen van precies een
    minuut. Op 10-11-2026 (3 spelers, 7-8 minuten) en 13-11-2026 (11 spelers,
    3-9 minuten) bleek de bron grotere herrekeningen te doen, zonder dat een
    feitenteller meezakte en terwijl de spelerspagina's die lagere totalen
    zelf tonen. MINUTEN_REVISIE is daarop 15 geworden, de blessuretijd van een
    wedstrijd. Het geval van vijf minuten is daarmee een herrekening; zestien
    minuten blijft een fout, en dat laatste staat hieronder zodat de grens
    niet stilletjes verder opschuift.
    """
    import controle as c

    def stand(dag, afwijkingen=None):
        rijen = []
        clubs = [f"Club {i}" for i in range(18)]
        for i in range(450):
            r = {"opgehaald": dag, "speler_id": f"speler-{i}",
                 "speler": f"Speler {i}", "club": clubs[i % 18],
                 "positie": "Midfielder", "duels": "10", "basisplaatsen": "9",
                 "minuten": "800", "goals": "2", "assists": "1",
                 "overtredingen": "5", "reddingen": "0", "nul_achter": "0",
                 "cijfer": "7.0", "geel": "1", "rood": "0", "status_tekst": ""}
            r.update((afwijkingen or {}).get(f"speler-{i}", {}))
            rijen.append(r)
        return rijen

    gevallen = [
        ("een minuut minder, rest gelijk: waarschuwing",
         {"speler-3": {"minuten": "799"}}, 0, 1),
        ("twee minuten minder: nog steeds waarschuwing",
         {"speler-3": {"minuten": "798"}}, 0, 1),
        ("vijf minuten minder: herrekening sinds de drempel 15 is",
         {"speler-3": {"minuten": "795"}}, 0, 1),
        ("negen minuten minder (het grootste dat we zagen): herrekening",
         {"speler-3": {"minuten": "791"}}, 0, 1),
        ("zestien minuten minder: fout, de bovengrens blijft staan",
         {"speler-3": {"minuten": "784"}}, 1, 0),
        ("een minuut EN een duel minder: fout",
         {"speler-3": {"minuten": "799", "duels": "9"}}, 2, 0),
        # Dit stond hier als "een goal minder: fout" en dekte toen de regel
        # dat een feitenteller nooit daalt. Die regel is op 13-11-2026
        # weerlegd: de bron herziet beoordelingen (zie
        # test_broncorrectie_versus_wegvallende_data). Precies EEN stap in
        # EEN herzienbare teller is sindsdien een correctie. Twee stappen
        # niet, en dat is wat deze regel nu vastlegt -- de bedoeling van het
        # geval blijft dus overeind: een feitenteller die wegzakt is een fout.
        ("twee goals minder: fout, dat is geen herziening",
         {"speler-3": {"goals": "0"}}, 1, 0),
        ("drie spelers een minuut minder: drie waarschuwingen in een regel",
         {"speler-3": {"minuten": "799"}, "speler-7": {"minuten": "799"},
          "speler-9": {"minuten": "799"}}, 0, 3),
        ("niets gedaald", {}, 0, 0),
    ]

    echte_lees = c._lees
    ok = True
    for wat, afw, verwacht_f, verwacht_w in gevallen:
        rijen = stand("2026-10-26") + stand("2026-10-30", afw)
        c._lees = lambda *a, **k: rijen
        r = c.Rapport()
        try:
            import io, contextlib
            with contextlib.redirect_stdout(io.StringIO()):
                c.controleer_seizoen(r)
        finally:
            c._lees = echte_lees
        nf = len([x for x in r.fouten if "dalende" in x[2]])
        nw = r.meting.get("seizoen_minuten_revisies", 0)
        nd = r.meting.get("seizoen_dalende_tellers", 0)
        goed = nf == (1 if verwacht_f else 0) and nd == verwacht_f and nw == verwacht_w
        print(f"  {'OK  ' if goed else 'FOUT'} {wat}: {nd} dalend, "
              f"{nw} herrekend{'' if goed else f' (verwacht {verwacht_f}/{verwacht_w})'}")
        ok = ok and goed

    # En de waarschuwing mag de scrape niet blokkeren: alleen fouten doen dat.
    rijen = stand("2026-10-26") + stand("2026-10-30", {"speler-3": {"minuten": "799"}})
    c._lees = lambda *a, **k: rijen
    r = c.Rapport()
    try:
        import io, contextlib
        with contextlib.redirect_stdout(io.StringIO()):
            c.controleer_seizoen(r)
    finally:
        c._lees = echte_lees
    g = len(r.fouten) == 0 and len(r.waarschuwingen) == 1
    print(f"  {'OK  ' if g else 'FOUT'} een herrekening blokkeert de scrape niet "
          f"({len(r.fouten)} fout, {len(r.waarschuwingen)} waarschuwing)")
    return ok and g


def test_broncorrectie_versus_wegvallende_data():
    """De bron herziet beoordelingen. Dat is geen kapotte parser.

    Op 10-11 en 13-11-2026 zakte younes-namli.assists van 2 naar 1 terwijl
    duels op 2, basisplaatsen op 2 en minuten op 145 bleven staan. Beide
    runs werden afgekeurd. De spelerspagina noemt zelf 1, op zes plekken: in
    het statblok, in het blok Aanvallend, in de inleiding, in de tabel
    Cijfers per seizoen, in "Wie is Younes Namli?" en in de FAQ. De scrape
    was dus goed en werd tegengehouden omdat hij goed was.

    Een assist is een BEOORDELING: wie de beslissende pass gaf wordt na de
    wedstrijd vastgesteld en soms teruggedraaid. Datzelfde geldt voor een
    goal, geel, rood en een redding. Duels en basisplaatsen niet -- die
    komen van het wedstrijdformulier.

    Deze test is er vooral om de TANDEN vast te leggen, want dit is een
    versoepeling en die moet geen achterdeur worden. Een correctie is
    precies een herzienbare teller, precies een stap omlaag, met duels,
    basisplaatsen en minuten bekend en ongewijzigd, en hoogstens
    MAX_FEITCORRECTIES spelers in een run. Elk van die vijf voorwaarden
    heeft hieronder een geval dat faalt als hij wegvalt.
    """
    import controle as c

    def stand(dag, afwijkingen=None):
        rijen = []
        clubs = [f"Club {i}" for i in range(18)]
        for i in range(450):
            r = {"opgehaald": dag, "speler_id": f"speler-{i}",
                 "speler": f"Speler {i}", "club": clubs[i % 18],
                 "positie": "Midfielder", "duels": "2", "basisplaatsen": "2",
                 "minuten": "145", "goals": "2", "assists": "2",
                 "overtredingen": "5", "reddingen": "3", "nul_achter": "0",
                 "cijfer": "7.0", "geel": "1", "rood": "1",
                 "status_tekst": ""}
            r.update((afwijkingen or {}).get(f"speler-{i}", {}))
            rijen.append(r)
        return rijen

    vier = {f"speler-{i}": {"assists": "1"} for i in (3, 7, 9, 11)}
    drie = {f"speler-{i}": {"assists": "1"} for i in (3, 7, 9)}

    # (wat, afwijking vorige stand, afwijking nieuwe stand,
    #  verwacht aantal dalers, verwacht aantal correcties)
    gevallen = [
        # --- dit mag door: de bron draait een beoordeling terug
        ("younes-namli: assists 2 -> 1, de rest tot op de minuut gelijk",
         {}, {"speler-3": {"assists": "1"}}, 0, 1),
        ("een goal herzien (eigen goal, laatste aanraking)",
         {}, {"speler-3": {"goals": "1"}}, 0, 1),
        ("een rode kaart in beroep geseponeerd",
         {}, {"speler-3": {"rood": "0"}}, 0, 1),
        ("geel ingetrokken",
         {}, {"speler-3": {"geel": "0"}}, 0, 1),
        ("een redding die een blok was",
         {}, {"speler-3": {"reddingen": "2"}}, 0, 1),
        ("assist herkend als goal: assists omlaag, goals omhoog",
         {}, {"speler-3": {"assists": "1", "goals": "3"}}, 0, 1),
        ("precies MAX_FEITCORRECTIES spelers: nog net een handvol",
         {}, drie, 0, 3),

        # HET ANKER MAG STIJGEN, en dat ontbrak hier. Het anker eiste eerst
        # dat duels, basisplaatsen en minuten GELIJK bleven. Die eis kwam van
        # younes-namli, en die was geblesseerd: tussen de twee standen was
        # geen wedstrijd gespeeld. Over een venster waarin WEL een ronde valt
        # stijgen die tellers bij iedereen die speelde, en dan kan het anker
        # nooit kloppen.
        #
        # Op 27-11-2026 blokkeerde dat de run: jan-burger.assists 1 -> 0 met
        # duels 6 -> 7 en minuten 82 -> 163, en evan-rottier.assists 5 -> 4
        # met duels 12 -> 13 en minuten 974 -> 1064. Beide spelerspagina's
        # noemen de lagere assists zelf, op vier plekken. Correcte scrapes,
        # afgekeurd omdat er intussen gevoetbald was.
        ("jan-burger: assists omlaag terwijl duels en minuten stijgen",
         {"speler-3": {"duels": "6", "basisplaatsen": "6", "minuten": "82"}},
         {"speler-3": {"duels": "7", "basisplaatsen": "6", "minuten": "163",
                       "assists": "1"}}, 0, 1),
        ("evan-rottier: idem bij een speler met veel minuten",
         {"speler-7": {"duels": "12", "basisplaatsen": "11", "minuten": "974"}},
         {"speler-7": {"duels": "13", "basisplaatsen": "11", "minuten": "1064",
                       "assists": "1"}}, 0, 1),
        ("alles stijgt en niets zakt: geen melding",
         {"speler-3": {"duels": "12", "minuten": "900"}},
         {"speler-3": {"duels": "13", "minuten": "990"}}, 0, 0),
        ("niets gedaald", {}, {}, 0, 0),

        # --- en dit niet: hier valt data weg
        ("twee stappen in een teller: geen herziening",
         {}, {"speler-3": {"assists": "0"}}, 1, 0),
        ("twee herzienbare tellers tegelijk",
         {}, {"speler-3": {"assists": "1", "goals": "1"}}, 2, 0),
        ("duels zakt mee: hard feit van het wedstrijdformulier",
         {}, {"speler-3": {"assists": "1", "duels": "1"}}, 2, 0),
        ("basisplaatsen zakt mee",
         {}, {"speler-3": {"assists": "1", "basisplaatsen": "1"}}, 2, 0),
        ("minuten zakt mee, ook binnen de revisiedrempel: anker gebroken",
         {}, {"speler-3": {"assists": "1", "minuten": "140"}}, 2, 0),
        ("duels in beide standen leeg: leeg is niet nul",
         {"speler-3": {"duels": ""}},
         {"speler-3": {"assists": "1", "duels": ""}}, 1, 0),
        ("alleen duels zakt: altijd een fout",
         {}, {"speler-3": {"duels": "1"}}, 1, 0),
        ("alleen basisplaatsen zakt: altijd een fout",
         {}, {"speler-3": {"basisplaatsen": "1"}}, 1, 0),
        ("meer dan MAX_FEITCORRECTIES spelers: dat is een patroon",
         {}, vier, 4, 0),
    ]

    echte_lees = c._lees
    ok = True
    for wat, afw_oud, afw_nu, verwacht_d, verwacht_c in gevallen:
        rijen = stand("2026-11-10", afw_oud) + stand("2026-11-13", afw_nu)
        c._lees = lambda *a, **k: rijen
        r = c.Rapport()
        try:
            import io as _io, contextlib
            with contextlib.redirect_stdout(_io.StringIO()):
                c.controleer_seizoen(r)
        finally:
            c._lees = echte_lees
        nd = r.meting.get("seizoen_dalende_tellers", 0)
        nc = r.meting.get("seizoen_feitcorrecties", 0)
        nf = len([x for x in r.fouten if "dalende" in x[2]])
        # Een correctie mag NIET blokkeren; een daler moet dat wel.
        goed = (nd == verwacht_d and nc == verwacht_c
                and nf == (1 if verwacht_d else 0))
        print(f"  {'OK  ' if goed else 'FOUT'} {wat}: {nd} dalend, "
              f"{nc} herzien, {nf} fout"
              + ("" if goed else f" (verwacht {verwacht_d}/{verwacht_c})"))
        ok = ok and goed

    # De grens staat waar de constante zegt dat hij staat, en niet ernaast.
    g1 = c.MAX_FEITCORRECTIES == 3
    print(f"  {'OK  ' if g1 else 'FOUT'} MAX_FEITCORRECTIES is "
          f"{c.MAX_FEITCORRECTIES}")

    # Duels en basisplaatsen staan niet in de herzienbare lijst, en de vijf
    # herzienbare tellers staan er wel in. Zonder deze regel kan de lijst
    # stil uitdijen.
    g2 = (set(c.HARDE_FEITEN) == {"duels", "basisplaatsen"}
          and set(c.HERZIENBARE_FEITEN) == {"goals", "assists", "geel",
                                            "rood", "reddingen"})
    print(f"  {'OK  ' if g2 else 'FOUT'} harde en herzienbare tellers staan "
          f"waar ze horen")

    # En de melding moet de lezer naar de spelerspagina sturen in plaats van
    # naar een parser die niets mankeert. Dat was de oorspronkelijke klacht.
    rijen = stand("2026-11-10") + stand("2026-11-13",
                                        {"speler-3": {"assists": "1"}})
    c._lees = lambda *a, **k: rijen
    r = c.Rapport()
    try:
        import io as _io, contextlib
        with contextlib.redirect_stdout(_io.StringIO()):
            c.controleer_seizoen(r)
    finally:
        c._lees = echte_lees
    w = [x for x in r.waarschuwingen if "herzien" in x[2]]
    g3 = (len(r.fouten) == 0 and len(w) == 1
          and "spelerspagina" in w[0][3] and "speler-3.assists" in w[0][3])
    print(f"  {'OK  ' if g3 else 'FOUT'} een herziening blokkeert niet en "
          f"noemt speler en pagina ({len(r.fouten)} fout, {len(w)} melding)")
    return ok and g1 and g2 and g3



def test_variatietoets_meldt_dat_hij_niets_meet():
    """Een drempel hoort de uitkomst te bepalen, niet de toets uit te zetten.

    Op 13-11-2026 stond in het rapport "ok basiskansen varieren (0
    verschillende waarden over 0 spelers)", op dezelfde run waarin de kolom
    helemaal leeg was. De variatietoets klaagt pas bij vijftig of meer
    gevulde kansen, en die drempel zat IN de voorwaarde van de r.eis(). Nul
    haalde hem niet, dus kwam de toets als geslaagd uit de bus.

    Dat is dezelfde fout als de 19 uit de opmaak en als de lege kansen zelf:
    een toets die bij afwezigheid niet kan afgaan, bewaakt dat geval niet --
    en als ok gemeld leest het als een goedkeuring van iets wat niemand
    bekeken heeft.

    De drempel blijft staan; bij twintig spelers zegt variatie niets. Alleen
    de uitkomst verandert: onder de drempel meldt de toets dat hij niet
    gemeten heeft, en daarboven meet hij echt. Deze test pint ook de drempel
    zelf vast, aan beide kanten, zodat hij niet stil kan opschuiven.
    """
    import controle as c

    def rijen(kansen):
        return [{"opgehaald": "2026-11-14", "club": f"Club {i % 18}",
                 "speler": f"Speler {i}", "speler_id": f"sp{i}",
                 "kans_basis": k, "ronde": "14"}
                for i, k in enumerate(kansen)]

    echte_lees = c._lees

    def meet(kansen):
        c._lees = lambda *a, **k: rijen(kansen)
        r = c.Rapport()
        try:
            import io as _io, contextlib
            with contextlib.redirect_stdout(_io.StringIO()):
                c.controleer_opstellingen(r)
        finally:
            c._lees = echte_lees
        regel = [x for x in r.regels if "varieren" in x[2]]
        return r, (regel[0] if len(regel) == 1 else None)

    # De drempel staat hier als getal en niet als c.MIN_KANSEN_VARIATIE.
    # Anders zou deze test op de oude controle.py struikelen over een
    # ontbrekende constante in plaats van over de verkeerde uitkomst, en dan
    # bewijst hij niet wat hij hoort te bewijzen. De constante zelf wordt
    # onderaan vastgepind.
    N = 50
    spreiding = lambda n: [str(40 + (i * 7) % 55) for i in range(n)]

    gevallen = [
        # (wat, kansen, verwacht niveau, moet 'niet gemeten' melden)
        ("198 rijen, kolom helemaal leeg: niet gemeten",
         [""] * 198, "OK", True),
        ("198 rijen, allemaal 19: FOUT, de tanden blijven",
         ["19"] * 198, "FOUT", False),
        ("198 rijen, echte spreiding: gemeten en in orde",
         spreiding(198), "OK", False),
        (f"precies {N} gevuld en allemaal gelijk: FOUT, de drempel is gehaald",
         ["19"] * N, "FOUT", False),
        (f"{N - 1} gevuld en allemaal gelijk: niet gemeten",
         ["19"] * (N - 1), "OK", True),
        ("20 rijen, alles leeg: niet gemeten",
         [""] * 20, "OK", True),
    ]

    ok = True
    for wat, kansen, niveau, zwijgt in gevallen:
        r, regel = meet(kansen)
        if regel is None:
            print(f"  FOUT {wat}: geen of meer dan een variatieregel")
            ok = False
            continue
        tekst = f"{regel[2]} {regel[3]}"
        goed = (regel[0] == niveau
                and ("niet gemeten" in tekst) == zwijgt
                # en nooit meer de misleidende vorm
                and "0 verschillende waarden over 0 spelers" not in tekst)
        print(f"  {'OK  ' if goed else 'FOUT'} {wat}: {regel[0]} "
              f"-- {regel[2]}")
        ok = ok and goed

    # De regel verdwijnt niet: een toets die je niet meer ziet, kun je ook
    # niet missen als hij wegvalt.
    r, regel = meet([""] * 198)
    g1 = regel is not None and len(
        [x for x in r.regels if "basiskansen" in x[2]]) == 3
    print(f"  {'OK  ' if g1 else 'FOUT'} alle drie de kansenregels staan nog "
          f"in het rapport ({len([x for x in r.regels if 'basiskansen' in x[2]])})")

    # En nul blijft ook als waarschuwing gemeld; deze toets vervangt die niet.
    g2 = len([x for x in r.waarschuwingen if "geen basiskansen" in x[2]]) == 1
    print(f"  {'OK  ' if g2 else 'FOUT'} de waarschuwing over nul kansen "
          f"staat er nog")

    # Beide drempels bij naam, zodat je ziet welke je verschuift. getattr
    # met een terugval, want een ontbrekende constante is hier een FOUT en
    # geen crash.
    a = getattr(c, "MIN_RIJEN_KANSEN", None)
    b = getattr(c, "MIN_KANSEN_VARIATIE", None)
    g3 = a == 50 and b == 50
    print(f"  {'OK  ' if g3 else 'FOUT'} beide drempels staan op 50 "
          f"({a}, {b})")
    return ok and g1 and g2 and g3


def test_liniepaginas_leveren_de_hele_lijst():
    """De hoofdpagina geeft 100 van de 508; de vier linies samen zijn compleet.

    Op 23-11-2026 ging de bron om. /spelers/ toont sindsdien 100 rijen,
    terwijl de tabelkop nog "508 spelers" zegt en het filter "Keepers (68),
    Verdedigers (167), Middenvelders (144), Aanvallers (129)" -- samen 508.
    De vier liniepagina's zijn de volledige lijsten geworden.

    De scrape haalde die vier ook op, en kreeg er niets uit. Twee oorzaken:

    1. Een liniepagina heeft GEEN kolom Positie (die staat in de titel) en
       wel een kolom #. kies_tabel() eiste Positie, vond dus geen tabel, en
       parse_rijen() gooide een RuntimeError.
    2. Die RuntimeError werd opgevangen met `except RuntimeError: continue`.
       Vier pagina's liepen vast en het logboek zei er geen woord over. De
       melding was "slechts 100 spelers gevonden", en die wijst naar de
       hoofdpagina terwijl de oorzaak in de liniepagina's zat.

    De oude lus stopte bovendien met `if len(rijen) >= args.min: break`, en
    met deze pagina's is dat een val: 100 + 68 + 167 + 144 is 479 en haalt de
    drempel van 400, waarna de aanvallers nooit worden opgehaald.

    Dat levert geen stil verkeerd bestand op, en dat is hieronder ook
    nagerekend: de ontdubbeling komt na de lus en de hoofdpagina toont
    spelers die ook op de liniepagina's staan, dus van die 479 blijven er 379
    over en blokkeert de drempel alsnog. Het levert wel de VERKEERDE MELDING
    op -- "slechts 379 spelers" wijst naar de bron terwijl er een linie is
    overgeslagen. Daarom alle vier ophalen, en daarom staat de toets per
    linie VOOR de drempel.
    """
    import scrape_prijzen as sp

    def rij(i, slug, club, prijs, positiecel=None, nummer=False):
        cellen = []
        if nummer:
            cellen.append(f"<td>{i}</td>")
        cellen.append(f'<td><a href="/eredivisie/speler/{slug}/">'
                      f'Speler {i}</a></td>')
        cellen.append(f"<td>{club}</td>")
        if positiecel:
            cellen.append(f"<td>{positiecel}</td>")
        cellen += [f"<td>{prijs} mln</td>", "<td>12,0</td>", "<td>3,17</td>"]
        return "<tr>" + "".join(cellen) + "</tr>"

    NL = {"Goalkeeper": "Keeper", "Defender": "Verdediger",
          "Midfielder": "Middenvelder", "Forward": "Aanvaller"}

    def hoofdpagina(n, slugs=None):
        """Zoals /spelers/: MET kolom Positie, zonder #."""
        koppen = ("<tr><th>Speler</th><th>Club</th><th>Positie</th>"
                  "<th>Waarde</th><th>Behaald</th>"
                  "<th>Verwachte punten</th></tr>")
        posities = list(NL)
        rijen = [rij(i, (slugs[i] if slugs else f"hoofd-{i}"), "Ajax", "2,5",
                     positiecel=NL[posities[i % 4]])
                 for i in range(n)]
        return "<table>" + koppen + "".join(rijen) + "</table>"

    def liniepagina(n, start=0):
        """Zoals /spelers/keepers/: MET kolom #, ZONDER kolom Positie."""
        koppen = ("<tr><th>#</th><th>Speler</th><th>Club</th><th>Waarde</th>"
                  "<th>Behaald</th><th>Verwachte punten</th></tr>")
        rijen = [rij(start + i, f"linie-{start + i}", "PSV", "1,5",
                     nummer=True) for i in range(n)]
        return "<table>" + koppen + "".join(rijen) + "</table>"

    ok = True

    def met_positie(html, pos):
        """parse_rijen met een positie, en een TypeError als FOUT in plaats
        van als crash -- anders stopt de test op de signatuur en draaien de
        gevallen die het gedrag meten helemaal niet."""
        try:
            return sp.parse_rijen(html, positie=pos)
        except TypeError as e:
            return None, None, str(e)

    # --- 1. een liniepagina met de positie uit het pad
    rijen, over, _ = met_positie(liniepagina(3), "Goalkeeper")
    g = (rijen is not None and len(rijen) == 3 and over == []
         and {r["positie"] for r in rijen} == {"Goalkeeper"})
    print(f"  {'OK  ' if g else 'FOUT'} liniepagina zonder kolom Positie, met "
          f"de positie uit het pad: "
          + (f"{len(rijen)} rij(en), {sorted({r['positie'] for r in rijen})}"
             if rijen is not None else "parse_rijen kent geen positie"))
    ok = ok and g

    # --- 2. zonder die positie blijft de strenge route streng
    try:
        sp.parse_rijen(liniepagina(3))
        g = False
        melding = "geen fout"
    except RuntimeError as e:
        g = "Positie" in str(e)
        melding = str(e)[:48]
    print(f"  {'OK  ' if g else 'FOUT'} dezelfde pagina zonder positie: "
          f"RuntimeError die Positie noemt ({melding})")
    ok = ok and g

    # --- 3. de hoofdpagina blijft werken zoals hij werkte
    rijen, _, _ = sp.parse_rijen(hoofdpagina(8))
    g = len(rijen) == 8 and len({r["positie"] for r in rijen}) == 4
    print(f"  {'OK  ' if g else 'FOUT'} hoofdpagina met kolom Positie: "
          f"{len(rijen)} rijen, {len({r['positie'] for r in rijen})} posities")
    ok = ok and g

    # --- 4. en als de kolom er IS, wint die van het argument
    rijen, _, _ = met_positie(hoofdpagina(8), "Goalkeeper")
    g = rijen is not None and len({r["positie"] for r in rijen}) == 4
    print(f"  {'OK  ' if g else 'FOUT'} de kolom wint van het argument: "
          + (f"{len({r['positie'] for r in rijen})} posities, niet 1"
             if rijen is not None else "parse_rijen kent geen positie"))
    ok = ok and g

    # --- 5 t/m 7: main() van begin tot eind, met een nagebootste bron
    import tempfile, csv as _csv, io as _io, contextlib
    from pathlib import Path as _Path

    AANTAL = {"keepers": 68, "verdedigers": 167,
              "middenvelders": 144, "aanvallers": 129}

    def draai(paginas):
        """main() met een eigen get(); geeft (uitkomst, csv-rijen, opgehaald)."""
        opgehaald = []
        def nep_get(url, *a, **k):
            opgehaald.append(url)
            if url not in paginas:
                raise RuntimeError(f"niet op te halen: {url}")
            return paginas[url]
        echte_get, echt_argv = sp.get, sys.argv
        with tempfile.TemporaryDirectory() as d:
            sp.get = nep_get
            sys.argv = ["scrape_prijzen.py", "--uit", d]
            uitkomst = None
            try:
                with contextlib.redirect_stdout(_io.StringIO()):
                    sp.main()
            except SystemExit as e:
                uitkomst = str(e.code)
            finally:
                sp.get, sys.argv = echte_get, echt_argv
            pad = _Path(d) / "prijzen.csv"
            rijen = (list(_csv.DictReader(pad.open(encoding="utf-8")))
                     if pad.exists() else None)
        return uitkomst, rijen, opgehaald

    def bron(**afwijkend):
        """De hoofdpagina toont 100 van dezelfde spelers die ook op de
        liniepagina's staan -- zoals de bron het doet. Zo meet geval 5 ook
        de ontdubbeling: 100 + 508 rijen moeten 508 spelers worden."""
        p, start, alle = {}, 1000, []
        for seg, n in AANTAL.items():
            url = sp.PRIJZEN_URL.rstrip("/") + "/" + seg + "/"
            p[url] = afwijkend.get(seg, liniepagina(n, start))
            alle += [f"linie-{start + i}" for i in range(n)]
            start += n
        p[sp.PRIJZEN_URL] = hoofdpagina(100, slugs=alle[:100])
        return p

    # 5. alle vier de linies worden opgehaald, ook nadat de drempel al is
    #    gehaald, en alle vier de posities staan in het bestand
    uitkomst, rijen, opgehaald = draai(bron())
    liniehits = [u for u in opgehaald if u.rstrip("/").split("/")[-1] in AANTAL]
    telling = {}
    for r in (rijen or []):
        telling[r["positie"]] = telling.get(r["positie"], 0) + 1
    # De liniepagina is gezaghebbend over de positie, dus na het ontdubbelen
    # staan er precies 68/167/144/129 en niet de posities van de hoofdpagina.
    verwacht = {"Goalkeeper": 68, "Defender": 167,
                "Midfielder": 144, "Forward": 129}
    g = (uitkomst is None and rijen is not None and len(rijen) == 508
         and len(liniehits) == 4 and telling == verwacht)
    print(f"  {'OK  ' if g else 'FOUT'} alle vier de linies opgehaald: "
          f"{len(liniehits)} van 4, {len(rijen) if rijen else 0} spelers, "
          f"{telling or '-'}, uitkomst {uitkomst}")
    ok = ok and g

    # 6. een linie die niet te parsen is, is fataal -- ook al haalt het
    #    totaal zonder hem de drempel ruim
    uitkomst, rijen, _ = draai(bron(
        aanvallers="<table><tr><th>Nummer</th><th>Naam</th></tr></table>"))
    g = (uitkomst is not None and rijen is None
         and "aanvallers" in uitkomst and "NIET geschreven" in uitkomst)
    print(f"  {'OK  ' if g else 'FOUT'} onleesbare liniepagina is fataal en "
          f"noemt de linie: {str(uitkomst)[:60]}")
    ok = ok and g

    # 7. Een linie die wel leest maar nul rijen geeft: dat moet blokkeren MET
    #    de linie in de melding, en niet met "slechts 379 spelers" -- dat
    #    laatste wijst naar de bron terwijl de linie de oorzaak is.
    uitkomst, rijen, _ = draai(bron(aanvallers=liniepagina(0)))
    g = (uitkomst is not None and rijen is None
         and "aanvallers" in uitkomst and "nul spelers" in uitkomst
         and "slechts" not in uitkomst)
    print(f"  {'OK  ' if g else 'FOUT'} een lege linie blokkeert met de linie "
          f"in de melding: {str(uitkomst)[:58]}")
    ok = ok and g

    # 8. En waarom het per LINIE moet en niet per positie: zonder de
    #    aanvallerspagina staan er nog steeds aanvallers in het bestand,
    #    namelijk die van de hoofdpagina. Een toets per positie zou hier
    #    zwijgen.
    paginas = bron(aanvallers=liniepagina(0))
    opgehaald = []
    def nep(url, *a, **k):
        opgehaald.append(url)
        return paginas[url]
    echte_get = sp.get
    try:
        sp.get = nep
        los, _, _ = sp.parse_rijen(paginas[sp.PRIJZEN_URL])
    finally:
        sp.get = echte_get
    vw = sum(1 for r in los if r["positie"] == "Forward")
    g = vw > 0
    print(f"  {'OK  ' if g else 'FOUT'} de hoofdpagina levert zelf {vw} "
          f"aanvaller(s), dus een toets per positie zou dit missen")
    ok = ok and g
    return ok


def test_afgekapte_prijslijst_valt_op():
    """100 van de 508 spelers kwam langs elke toets die er stond.

    Toen /spelers/ op 23-11-2026 nog maar 100 van de 508 spelers ging tonen,
    weigerde scrape_prijzen.py te schrijven -- luid en duidelijk. Maar er
    zijn TWEE lezers van die pagina, en de andere faalde stil:

    1. taak_prijzen() in scrape_eredivisie.py vergeleek het aantal met het
       aangekondigde aantal op de pagina, printte bij afwijking een regel met
       een uitroepteken, en schreef de lijst daarna gewoon weg. Die taak zit
       in de maandagrun --alles, een run van een kwartier; dat ene regeltje
       was het enige spoor.

    2. controle.py had geen ondergrens op prijzen.csv. Alle toetsen die er
       stonden zijn VERHOUDINGEN: achttien clubs, vier posities, een
       prijsbereik, geen dubbele slugs, een koppelgraad in procenten. Honderd
       willekeurige spelers raken alle achttien clubs en alle vier de
       posities, en koppelen voor dezelfde 94%. Een afgekapte lijst kwam daar
       dus langs alle vijf.

    Samen hadden die twee een prijzen.csv van 100 regels kunnen opleveren
    waar niets over klaagde, en dan kiest het model maandenlang uit honderd
    spelers. Het eerste deel van deze test legt vast dat de afgekapte lijst
    niet meer geschreven wordt, het tweede dat de controle hem ziet, en het
    derde WAAROM het een telling moest zijn en geen verhouding.
    """
    import controle as c
    import scrape_eredivisie as se

    CLUBS = [f"Club {i}" for i in range(18)]
    POS = ["Goalkeeper", "Defender", "Midfielder", "Forward"]

    def prijslijst(n):
        return [{"team": CLUBS[i % 18], "speler": f"Speler {i}",
                 # binnen het plausibele bereik blijven, anders zakt de
                 # prijstoets op de fixture in plaats van op de afkapping
                 "positie": POS[i % 4], "prijs": f"{1.0 + (i % 10) * 0.5:.2f}",
                 "speler_id": f"sp{i}"} for i in range(n)]

    def seizoen(n):
        return [{"opgehaald": "2026-11-23", "speler_id": f"sp{i}",
                 "club": CLUBS[i % 18], "speler": f"Speler {i}",
                 "duels": "5", "minuten": "400"} for i in range(n)]

    def meet(aantal_prijzen, aantal_seizoen=508):
        bestanden = {"prijzen.csv": prijslijst(aantal_prijzen),
                     "spelers_seizoen.csv": seizoen(aantal_seizoen)}
        echte = c._lees
        c._lees = lambda naam, *a, **k: bestanden.get(naam, [])
        r = c.Rapport()
        try:
            import io as _io, contextlib
            with contextlib.redirect_stdout(_io.StringIO()):
                c.controleer_prijzen(r)
        finally:
            c._lees = echte
        return r

    ok = True

    # --- 1. de controle ziet de afgekapte lijst
    r = meet(100)
    aantal = [x for x in r.fouten if "spelers in de lijst" in x[2]]
    g = len(aantal) == 1 and "afgekapt" in aantal[0][3]
    print(f"  {'OK  ' if g else 'FOUT'} 100 van de 508: FOUT, en de melding "
          f"zegt afgekapt ({len(aantal)} fout)")
    ok = ok and g

    # --- 2. en laat de volle lijst met rust
    r = meet(508)
    g = len([x for x in r.fouten if "spelers in de lijst" in x[2]]) == 0
    print(f"  {'OK  ' if g else 'FOUT'} 508 spelers: geen fout "
          f"({len(r.fouten)} fout in totaal)")
    ok = ok and g

    # --- 3. WAAROM het een telling moest zijn. Dezelfde 100 regels komen
    #        langs alle verhoudingstoetsen die er al stonden.
    r = meet(100)
    verhoudingen = [x for x in r.regels
                    if any(w in x[2] for w in ("clubs", "vier posities",
                                               "plausibel bereik",
                                               "dubbele speler_id",
                                               "koppelt aan een"))]
    gezakt = [x for x in verhoudingen if x[0] == "FOUT"]
    g = len(verhoudingen) == 5 and not gezakt
    print(f"  {'OK  ' if g else 'FOUT'} de vijf oude toetsen slagen op "
          f"diezelfde 100 regels ({len(verhoudingen)} toetsen, "
          f"{len(gezakt)} gezakt) -- daarom een telling en geen verhouding")
    ok = ok and g

    # --- 4 en 5: taak_prijzen() schrijft een afgekapte lijst niet weg
    def draai_taak(gelezen, aangekondigd):
        geschreven = []
        html = (f"<html><body><p>Alle {aangekondigd} spelers die je in Coach "
                f"van het Jaar kunt kopen</p></body></html>")
        echt = (se.get, se.parse_poule_prijzen, se.schrijf)
        try:
            se.get = lambda *a, **k: html
            se.parse_poule_prijzen = lambda *a, **k: [
                (f"sp{i}", f"Speler {i}", CLUBS[i % 18], POS[i % 4], 2.0)
                for i in range(gelezen)]
            se.schrijf = lambda pad, cols, rijen, sleutel: geschreven.append(len(rijen))
            import io as _io, contextlib
            uit = _io.StringIO()
            with contextlib.redirect_stdout(uit):
                se.taak_prijzen()
        finally:
            se.get, se.parse_poule_prijzen, se.schrijf = echt
        return geschreven, uit.getvalue()

    geschreven, log = draai_taak(100, 508)
    g = geschreven == [] and "blijft ongemoeid" in log and "100 van de 508" in log
    print(f"  {'OK  ' if g else 'FOUT'} taak_prijzen schrijft 100 van de 508 "
          f"NIET weg (geschreven: {geschreven or 'niets'})")
    ok = ok and g

    geschreven, _ = draai_taak(508, 508)
    g = geschreven == [508]
    print(f"  {'OK  ' if g else 'FOUT'} en de volle lijst wel "
          f"(geschreven: {geschreven})")
    ok = ok and g

    # 95% is de grens die er al stond; die mag niet stil verschuiven.
    geschreven, _ = draai_taak(484, 508)   # 95.3%
    g1 = geschreven == [484]
    geschreven, _ = draai_taak(482, 508)   # 94.9%
    g2 = geschreven == []
    print(f"  {'OK  ' if g1 and g2 else 'FOUT'} de grens van 95% staat waar "
          f"hij stond: 484 wel, 482 niet")
    ok = ok and g1 and g2
    return ok


def test_broncontrole_leest_dezelfde_lijst_als_de_scrape():
    """Een controle met een andere parser dan de scraper controleert niets.

    Op 27-11-2026 liep de run opnieuw vast, nu op de broncontrole: "100 van
    de 508 aangekondigde spelers gelezen" en "12 clubs". De scrape kon de
    lijst op dat moment wel compleet lezen -- scrape_prijzen.py haalt sinds
    de vorige stap de vier liniepagina's op -- maar de broncontrole las de
    pagina met s.parse_poule_prijzen() en bleef op de hoofdpagina zitten.

    Dat is de derde lezer van dezelfde bron. main() in scrape_prijzen.py zag
    100 en weigerde te schrijven, taak_prijzen() in scrape_eredivisie.py zag
    100 en schreef ze weg, en deze controle zag 100 en keurde de hele run af.
    Drie implementaties, drie antwoorden, een week data.

    Nu loopt de broncontrole via sp.haal_linies(), dezelfde functie als de
    scrape. Deze test legt vast dat hij de volle lijst ziet waar de scrape
    die ziet, en dat hij nog steeds afgaat als de bron werkelijk stuk is.
    """
    import controle as c
    import scrape_prijzen as sp

    CLUBNAMEN = ["PSV", "Feyenoord", "Ajax", "AZ", "FC Twente", "FC Utrecht",
                 "NEC", "sc Heerenveen", "FC Groningen", "Sparta Rotterdam",
                 "Fortuna Sittard", "Go Ahead Eagles", "PEC Zwolle",
                 "Excelsior", "Telstar", "Willem II", "ADO Den Haag",
                 "SC Cambuur"]
    NL = {"Goalkeeper": "Keeper", "Defender": "Verdediger",
          "Midfielder": "Middenvelder", "Forward": "Aanvaller"}
    AANTAL = {"keepers": 68, "verdedigers": 167,
              "middenvelders": 144, "aanvallers": 129}

    def rij(i, slug, club, positiecel=None, nummer=False):
        cellen = [f"<td>{i}</td>"] if nummer else []
        cellen.append(f'<td><a href="/eredivisie/speler/{slug}/">'
                      f'Speler {i}</a></td>')
        cellen.append(f"<td>{club}</td>")
        if positiecel:
            cellen.append(f"<td>{positiecel}</td>")
        cellen += ["<td>2,5 mln</td>", "<td>12,0</td>"]
        return "<tr>" + "".join(cellen) + "</tr>"

    def hoofdpagina(n, slugs, clubs):
        """100 van de 508, en -- zoals de echte bron op 27-11 -- maar 12
        clubs, want de lijst is op punten gesorteerd en niet op club."""
        kop = ("<tr><th>Speler</th><th>Club</th><th>Positie</th>"
               "<th>Waarde</th><th>Behaald</th></tr>")
        pos = list(NL)
        rijen = [rij(i, slugs[i], clubs[i % len(clubs)],
                     positiecel=NL[pos[i % 4]]) for i in range(n)]
        return ("<p>Alle 508 spelers die je in Coach van het Jaar kunt "
                "kopen</p><table>" + kop + "".join(rijen) + "</table>")

    def liniepagina(n, start):
        kop = ("<tr><th>#</th><th>Speler</th><th>Club</th><th>Waarde</th>"
               "<th>Behaald</th></tr>")
        rijen = [rij(start + i, f"linie-{start + i}",
                     CLUBNAMEN[(start + i) % 18], nummer=True)
                 for i in range(n)]
        return "<table>" + kop + "".join(rijen) + "</table>"

    def bron(**afwijkend):
        p, start, alle = {}, 1000, []
        for seg, n in AANTAL.items():
            p[sp.PRIJZEN_URL.rstrip("/") + "/" + seg + "/"] = \
                afwijkend.get(seg, liniepagina(n, start))
            alle += [f"linie-{start + i}" for i in range(n)]
            start += n
        p[sp.PRIJZEN_URL] = afwijkend.get(
            "hoofd", hoofdpagina(100, alle[:100], CLUBNAMEN[:12]))
        return p

    def meet(paginas):
        echt = sp.get
        opgehaald = []
        def nep(url, *a, **k):
            opgehaald.append(url)
            if url not in paginas:
                raise RuntimeError(f"niet op te halen: {url}")
            return paginas[url]
        r = c.Rapport()
        try:
            sp.get = nep
            import io as _io, contextlib
            with contextlib.redirect_stdout(_io.StringIO()):
                c.controleer_prijslijst_bron(r)
        finally:
            sp.get = echt
        return r, opgehaald

    ok = True

    # --- 1. het geval van 27-11: hoofdpagina 100 en 12 clubs, linies compleet
    r, opgehaald = meet(bron())
    liniehits = [u for u in opgehaald if u.rstrip("/").split("/")[-1] in AANTAL]
    g = (len(r.fouten) == 0 and r.meting.get("bron_prijzen") == 508
         and len(liniehits) == 4)
    print(f"  {'OK  ' if g else 'FOUT'} 100 van de 508 op de hoofdpagina: de "
          f"linies worden erbij gehaald ({r.meting.get('bron_prijzen')} "
          f"spelers, {len(liniehits)} linies, {len(r.fouten)} fout)")
    ok = ok and g

    # --- 2. en dan kloppen de clubs ook weer. Dit was de tweede fout van
    #        27-11: 12 clubs in plaats van 18.
    clubregel = [x for x in r.regels if x[2].endswith("clubs")]
    g = len(clubregel) == 1 and clubregel[0][0] == "OK" and "18" in clubregel[0][2]
    print(f"  {'OK  ' if g else 'FOUT'} 18 clubs in plaats van 12: "
          f"{clubregel[0][2] if clubregel else 'geen clubregel'}")
    ok = ok and g

    # --- 3. een onleesbare liniepagina gaat wel af, en noemt de linie
    r, _ = meet(bron(keepers="<table><tr><th>Nr</th><th>Naam</th></tr></table>"))
    stuk = [x for x in r.fouten if "liniepagina" in x[2]]
    g = len(stuk) == 1 and "keepers" in stuk[0][3]
    print(f"  {'OK  ' if g else 'FOUT'} onleesbare liniepagina: FOUT die de "
          f"linie noemt ({len(stuk)} fout)")
    ok = ok and g

    # --- 4. en als de bron ECHT stuk is -- geen tabel op de hoofdpagina en
    #        geen linies -- blijft het een fout. De versoepeling mag geen
    #        achterdeur zijn.
    kaal = {sp.PRIJZEN_URL: "<p>Alle 508 spelers</p><table><tr><th>Nr</th>"
                            "<th>Naam</th></tr></table>"}
    r, _ = meet(kaal)
    g = len(r.fouten) >= 1
    print(f"  {'OK  ' if g else 'FOUT'} bron werkelijk stuk: nog steeds FOUT "
          f"({len(r.fouten)} fout)")
    ok = ok and g

    # --- 5. en als de hoofdpagina alles weer geeft, worden de linies NIET
    #        opgehaald. Vier verzoeken minder, en het bewijst dat de
    #        terugval een terugval is.
    vol = dict(bron())
    alle = [f"linie-{1000 + i}" for i in range(508)]
    vol[sp.PRIJZEN_URL] = hoofdpagina(508, alle, CLUBNAMEN)
    r, opgehaald = meet(vol)
    liniehits = [u for u in opgehaald if u.rstrip("/").split("/")[-1] in AANTAL]
    g = len(r.fouten) == 0 and liniehits == []
    print(f"  {'OK  ' if g else 'FOUT'} volle hoofdpagina: geen liniepagina's "
          f"opgehaald ({len(liniehits)}), {len(r.fouten)} fout")
    ok = ok and g
    return ok


def test_kans_komt_uit_tekst_niet_uit_opmaak():
    """Een percentage dat je LEEST staat in tekst, nooit in een attribuut.

    Op 06-11-2026 stond bij alle 180 spelers van alle 18 clubs precies 19 in
    opstellingen.csv. Dat getal kwam uit het tag van de VOLGENDE speler:

        <a class="flex flex-col items-center w-[19%] min-w-0" href="...">

    Vijf kaarten naast elkaar op het veld, dus 19% breed. Het leesvenster
    loopt tot de volgende spelerslink en pikte die breedte op.

    Twee valkuilen die deze test afdekt:

      1. Het venster begint en eindigt MIDDEN in een tag. Die twee halve tags
         hebben geen sluitende punthaak, dus een gewone tagfilter laat ze
         staan -- en juist in het tweede staat w-[19%].
      2. In de lijstweergave staat het percentage NA </a>, in een <span>
         binnen dezelfde <li>. Het avatarfilter van #28 houdt alleen de
         <a>...</a> fragmenten over en gooide dat weg: die opmaak was al
         onleesbaar voordat iemand het merkte.
    """
    import scrape_eredivisie as s
    from bs4 import BeautifulSoup

    def pagina(blok):
        return BeautifulSoup(
            f'<html><body><h1>Vermoedelijke opstelling PSV tegen Ajax</h1>'
            f'<h2>Verwachte opstelling PSV tegen Ajax</h2>'
            f'<div class="relative flex">{blok}</div>'
            f'<h2>Wat deze opstelling betekent</h2>'
            f'<h2>Blessures en schorsingen PSV</h2>'
            f'<p><a href="/eredivisie/speler/afw-een/">A</a> blessure</p>'
            f'</body></html>', "html.parser")

    def veld(i, pct=None):
        perc = (f'<span class="absolute -bottom-1 text-[9px]">{pct}%</span>'
                if pct is not None else "")
        return (f'<a class="flex flex-col items-center w-[19%] min-w-0" '
                f'href="/eredivisie/speler/sp{i}/"><div class="relative">'
                f'<img alt="Speler {i}" data-avatar="" src="x.png"/>{perc}'
                f'</div><span>Speler {i}</span></a>')

    def lijst(i, pct):
        return (f'<li><a href="/eredivisie/speler/sp{i}/">'
                f'<img alt="Speler {i}" data-avatar=""/>Speler {i}</a>'
                f'<span class="ml-auto font-mono">{pct}%</span></li>')

    gevallen = [
        ("veld zonder kansen: leeg, geen 19 uit de opmaak",
         "".join(veld(i) for i in range(11)), ["", "", ""]),
        ("veld met kansen in de kaart",
         "".join(veld(i, 91 - i) for i in range(11)), [91, 90, 89]),
        ("lijst met het percentage na </a>",
         "<ul>" + "".join(lijst(i, 90 - i) for i in range(11)) + "</ul>",
         [90, 89, 88]),
    ]
    ok = True
    for wat, blok, verwacht in gevallen:
        rij, _ = s.parse_opstelling(pagina(blok), "PSV")
        gelezen = [r["kans_basis"] for r in rij][:3]
        goed = len(rij) == 11 and gelezen == verwacht
        print(f"  {'OK  ' if goed else 'FOUT'} {wat}: {gelezen} "
              f"({len(rij)} spelers)")
        ok = ok and goed

    # En het geval waar het echt om gaat: een breedte in het tag van de
    # volgende speler mag nooit de kans van deze speler worden -- ook niet
    # als die breedte toevallig op een plausibel getal uitkomt.
    blok = "".join(
        f'<a class="w-[{72 + i}%] flex" href="/eredivisie/speler/sp{i}/">'
        f'<div><img alt="Speler {i}" data-avatar=""/></div>'
        f'<span>Speler {i}</span></a>' for i in range(11))
    rij, _ = s.parse_opstelling(pagina(blok), "PSV")
    gelezen = [r["kans_basis"] for r in rij]
    goed = len(rij) == 11 and all(k == "" for k in gelezen)
    print(f"  {'OK  ' if goed else 'FOUT'} breedte 72-82% in het tag wordt geen "
          f"kans: {gelezen[:4]}")
    return ok and goed


def test_controle_ziet_lege_kansen():
    """Nul kansen is ook een geval, en dat kwam er eerst ongehinderd langs.

    De variatietoets klaagt pas bij vijftig of meer GEVULDE waarden. Nul
    gevulde waarden haalden die drempel nooit, dus meldde het rapport op
    13-11-2026 "basiskansen varieren (0 verschillende waarden over 0
    spelers)" met uitkomst ok -- terwijl de kolom helemaal leeg was.

    Dezelfde fout als met die 19: een toets die bij afwezigheid niet kan
    afgaan, bewaakt dat geval niet.
    """
    import controle as c

    def rijen(kansen):
        return [{"opgehaald": "2026-11-13", "club": f"Club {i % 18}",
                 "speler": f"Speler {i}", "speler_id": f"sp{i}",
                 "kans_basis": k, "ronde": "14"}
                for i, k in enumerate(kansen)]

    echte_lees = c._lees
    def meet(kansen):
        c._lees = lambda *a, **k: rijen(kansen)
        r = c.Rapport()
        try:
            import io as _io, contextlib
            with contextlib.redirect_stdout(_io.StringIO()):
                c.controleer_opstellingen(r)
        finally:
            c._lees = echte_lees
        # Een WAARSCHUWING, niet een fout: de bron publiceert deze kansen met
        # tussenpozen, en de scrape tegenhouden daarvoor bleek te streng.
        # Zichtbaar maken was het punt, niet blokkeren.
        stuk = [x for x in r.waarschuwingen if "basiskansen" in x[2]]
        return len(stuk), r.meting.get("opstellingen_kansen_gevuld")

    ok = True
    gevallen = [
        ("198 rijen, alles leeg: WAARSCHUWING", [""] * 198, 1),
        ("198 rijen, echte spreiding: geen fout",
         [str(40 + (i * 7) % 55) for i in range(198)], 0),
        # De ondergrens blijft staan: bij een handvol rijen zegt dit niets,
        # net als bij de variatietoets hierboven.
        ("maar 20 rijen, alles leeg: geen fout (te weinig om iets van te "
         "zeggen)", [""] * 20, 0),
    ]
    for wat, kansen, verwacht in gevallen:
        n, gevuld = meet(kansen)
        goed = n == verwacht
        print(f"  {'OK  ' if goed else 'FOUT'} {wat} ({gevuld} gevuld, "
              f"{n} fout)")
        ok = ok and goed
    return ok


def test_controle_ziet_eenheidskansen():
    """Een controle die niet kan afgaan, bewaakt niets.

    "basiskansen tussen 0 en 100" liet 180 spelers met precies 19 ongemoeid
    doorlopen -- 19 ligt immers keurig tussen 0 en 100. Deze toets kijkt naar
    VARIATIE, want honderdtachtig spelers met dezelfde startkans bestaat niet.

    De drempel staat laag (hoogstens drie verschillende waarden bij vijftig
    of meer spelers) zodat een ronde waarin de bron weinig onderscheid maakt
    geen vals alarm geeft. Het gaat om het platte geval.
    """
    import controle as c

    def rijen(kansen):
        return [{"opgehaald": "2026-11-06", "club": f"Club {i % 18}",
                 "speler": f"Speler {i}", "speler_id": f"sp{i}",
                 "kans_basis": str(k), "ronde": "12"}
                for i, k in enumerate(kansen)]

    echte_lees = c._lees
    def meet(kansen):
        c._lees = lambda *a, **k: rijen(kansen)
        r = c.Rapport()
        try:
            import io, contextlib
            with contextlib.redirect_stdout(io.StringIO()):
                c.controleer_opstellingen(r)
        finally:
            c._lees = echte_lees
        stuk = [x for x in r.fouten if "varieren" in x[2] or "variëren" in x[2]]
        return len(stuk), r.meting.get("opstellingen_kansen_verschillend")

    ok = True
    gevallen = [
        ("180 spelers, allemaal 19: FOUT", [19] * 180, 1),
        ("180 spelers, 19 en 20: FOUT", [19 + (i % 2) for i in range(180)], 1),
        ("180 spelers, echte spreiding: geen fout",
         [40 + (i * 7) % 55 for i in range(180)], 0),
        ("maar 20 spelers, allemaal gelijk: geen fout (te weinig om iets "
         "van te zeggen)", [19] * 20, 0),
    ]
    for wat, kansen, verwacht in gevallen:
        n, verschillend = meet(kansen)
        goed = n == verwacht
        print(f"  {'OK  ' if goed else 'FOUT'} {wat} ({verschillend} "
              f"verschillend, {n} fout)")
        ok = ok and goed
    return ok


def test_sweep_zwijgt_over_ontbrekende_kansen():
    """Geen basiskans is geen fout; gedeeltelijk wel.

    De bron haalde de percentages op 23-10-2026 van de opstellingspagina en
    zet ze er soms weer op. Het model rekent er niet mee -- alleen met wie er
    in de elf staat. Zou de sweep dat als fout melden, dan staat hij wekenlang
    rood zonder dat er iets te doen is, en dan leer je het rapport over te
    slaan. Dezelfde afweging als in controle.controleer_bron(), en hier
    vastgelegd zodat de twee niet uit elkaar lopen.

    Dat sommige clubs wel en andere geen percentage hebben is wel een fout:
    dan weet je niet welke helft je ziet.
    """
    import io, contextlib, re
    import scrape_eredivisie as s
    from bs4 import BeautifulSoup

    def pagina(club, pct=None):
        def kaart(i):
            perc = (f'<span class="absolute">{pct - i}%</span>'
                    if pct is not None else "")
            return (f'<a class="w-[19%]" '
                    f'href="/eredivisie/speler/{s.norm(club)}-sp{i}/">'
                    f'<div><img alt="Speler {i}" data-avatar=""/>{perc}</div>'
                    f'<span>Speler {i}</span></a>')
        k = "".join(kaart(i) for i in range(11))
        return BeautifulSoup(
            f'<html><body><h1>Vermoedelijke opstelling {club} tegen X</h1>'
            f'<h2>Verwachte opstelling {club} tegen X</h2>'
            f'<div class="relative flex">{k}</div>'
            f'<h2>Wat deze opstelling betekent</h2>'
            f'<h2>Blessures en schorsingen {club}</h2>'
            f'<p><a href="/eredivisie/speler/afw-een/">A</a> blessure</p>'
            f'</body></html>', "html.parser")

    clubs = list(s.CLUB_SLUG.values())
    echte_get = s.get

    def draai(plan):
        def nep(url):
            club = s.CLUB_SLUG[re.search(r"/eredivisie/([^/]+)/opstelling",
                                         url).group(1)]
            return pagina(club, **plan.get(club, {}))
        s.get = nep
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                ok = s.overzicht_opstellingen()
        finally:
            s.get = echte_get
        return ok, buf.getvalue()

    ok = True
    goed_fout, uit = draai({})
    g = goed_fout and "geen basiskans bij alle 18 clubs" in uit
    print(f"  {'OK  ' if g else 'FOUT'} nergens een kans: gemeld, geen fout")
    ok = ok and g

    goed_fout, uit = draai({c: {"pct": 90} for c in clubs})
    g = goed_fout
    print(f"  {'OK  ' if g else 'FOUT'} overal een kans: geen fout")
    ok = ok and g

    goed_fout, uit = draai({c: {"pct": 90} for c in clubs[:9]})
    g = (not goed_fout) and "welke helft" in uit
    print(f"  {'OK  ' if g else 'FOUT'} helft wel, helft niet: fout gemeld")
    ok = ok and g

    # En de breedteklasse w-[19%] in dezelfde kaarten mag nooit als kans
    # binnensluipen -- anders was "nergens een kans" hierboven stilletjes
    # "overal 19".
    goed_fout, uit = draai({})
    g = "19" not in uit.split("routes:")[0].replace("w-[19%]", "")
    print(f"  {'OK  ' if g else 'FOUT'} de 19 uit de opmaak komt nergens in de "
          f"tabel terug")
    return ok and g


BS_PAGINA = """<html><body>
<a href="https://www.blessuresenschorsingen.nl/nieuws-over-pepi-77">nieuws</a>
<h1>Blessures en schorsingen PSV</h1>
<h3>afwezig (2)</h3>
<a href="https://www.blessuresenschorsingen.nl/sven-mijnans-3203">
  <span>Basisspeler</span><span>MID</span><span>OUT</span>
  <span>Sven Mijnans</span><span>kuitblessure</span>
  <span>10 jan. 2027</span><span>afwezig al 6 dagen</span></a>
<a href="/adamo-nagalo-12"><span>Adamo Nagalo</span><span>Schorsing</span>
  <span>1 jun. 2027</span></a>
<h3>twijfelgeval (1)</h3>
<a href="/ivan-perisic-5"><span>Ivan Perisic</span><span>50%</span></a>
<h2>Geen blessure of schorsing bekend</h2>
<a href="/joey-veerman-9"><span>Joey Veerman</span></a>
<a href="/guus-til-10"><span>Guus Til</span></a>
<h2>Laatste blessure nieuws</h2>
<a href="/luuk-de-jong-11">Luuk de Jong terug</a>
</body></html>"""


def test_tweede_blessurebron():
    """blessuresenschorsingen.nl naast pouletips (Mijnans/Zechiël, 11-12-2026).

    Mijnans miste in pouletips en moet erbij komen; een speler die pouletips
    geblesseerd houdt maar de tweede bron expliciet fit noemt, telt als
    beschikbaar; een twijfelgeval en wie onder een andere kop staat, niet.
    """
    import csv, os, tempfile
    from bs4 import BeautifulSoup
    import tweede_bron as tb
    import cvhj_model as m
    ok = True

    def eis(g, wat):
        nonlocal ok
        print(f"  {'OK  ' if g else 'FOUT'} {wat}")
        ok = ok and g

    r = tb.parse_bs_club(BeautifulSoup(BS_PAGINA, "html.parser"))
    afw = {s["speler_id"]: s for s in r["afwezig"]}
    eis(set(afw) == {"sven-mijnans", "adamo-nagalo"}, f"afwezigen gelezen: {sorted(afw)}")
    eis(afw["sven-mijnans"]["speler"] == "Sven Mijnans"
        and afw["sven-mijnans"]["verwacht_terug"] == "2027-01-10"
        and afw["sven-mijnans"]["reden"] == "blessure", "naam, datum en reden van Mijnans")
    eis(afw["adamo-nagalo"]["reden"] == "schorsing", "schorsing herkend")
    eis([s["speler_id"] for s in r["twijfel"]] == ["ivan-perisic"], "twijfelgeval apart")
    eis({s["speler_id"] for s in r["fit"]} == {"joey-veerman", "guus-til"},
        "fit-lijst stopt bij de volgende kop (geen nieuwslinks)")

    pt = [{"opgehaald": "2026-12-11", "club": "PSV", "speler": "Joey Veerman",
           "speler_id": "joey-veerman", "reden": "blessure", "verwacht_terug": "",
           "tegenstander": "Telstar", "datum": "2026-12-13"},
          {"opgehaald": "2026-12-11", "club": "PSV", "speler": "Adamo Nagalo",
           "speler_id": "adamo-nagalo", "reden": "schorsing", "verwacht_terug": "",
           "tegenstander": "Telstar", "datum": "2026-12-13"},
          {"opgehaald": "2026-12-11", "club": "Ajax", "speler": "Kasper Dolberg",
           "speler_id": "kasper-dolberg", "reden": "blessure", "verwacht_terug": "",
           "tegenstander": "SC Cambuur", "datum": "2026-12-13"}]
    rijen = tb.voeg_samen(pt, {"PSV": r}, "2026-12-11")
    bron = {x["speler_id"]: x["bron"] for x in rijen}
    eis(bron == {"joey-veerman": tb.TEGENGESPROKEN, "adamo-nagalo": "beide",
                 "sven-mijnans": "bs", "kasper-dolberg": "pouletips"}, f"bronnen: {bron}")
    eis(next(x for x in rijen if x["speler_id"] == "adamo-nagalo")["verwacht_terug"]
        == "2027-06-01", "lege terugkeerdatum aangevuld uit de tweede bron")

    pad = os.path.join(tempfile.mkdtemp(), "afwezigen.csv")
    with open(pad, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rijen[0]))
        w.writeheader()
        w.writerows(rijen)
    a, _ = m.lees_afwezigen(pad)
    eis("sven-mijnans" in a and "joey-veerman" not in a and "kasper-dolberg" in a,
        "model: Mijnans afwezig, tegengesproken Veerman beschikbaar")

    tekst = "\n".join(tb.overzicht(rijen, ["Sven Mijnans", "Guus Til"]))
    eis("Alleen in de tweede bron" in tekst and "Sven Mijnans: AFWEZIG" in tekst
        and "Guus Til: geen melding" in tekst and "tweede bron zegt fit" in tekst,
        "overzicht noemt nieuwe, tegengesproken en eigen spelers")
    return ok


def main():
    print("splits_status()\n")
    ok1 = test_splits_status()
    print("\nnaam-restcontrole (draait na elke scrape)\n")
    ok3 = test_status_restant()
    print("\nvind_bijna_match()\n")
    ok2 = test_vind_bijna_match()

    print("\nvermoedelijke basiself (opstellingspagina)\n")
    ok4 = test_vermoedelijke_elf()

    print("\nkolomformaat van spelers.csv\n")
    ok5 = test_spelers_formaat()

    print("\nterugkeerdatum per ronde\n")
    ok6 = test_terugkeerdatum()

    print("\nseizoensstand als terugval voor assists en kaarten\n")
    ok7 = test_stats_uit_seizoen()

    print("\nbetaalde kolommen blijven ongelezen\n")
    ok8 = test_premiumkolommen_worden_niet_gelezen()

    print("\nreddingspunten voor keepers\n")
    ok9 = test_reddingspunten()

    print("\nde elf blijft schoon bij 'Eerste wissels'\n")
    ok10 = test_eerste_wissels_vervuilt_de_elf_niet()

    print("\nkaartenlijst is een top-N, geen volledige lijst\n")
    ok11 = test_kaarten_top40()

    print("\neen speler zonder pasfoto\n")
    ok12 = test_speler_zonder_foto()

    print("\nalle 18 clubs in een tabel\n")
    ok13 = test_overzicht_alle_clubs()

    print("\nde structuurtabel in het controlerapport\n")
    ok14 = test_structuurtabel_in_het_rapport()

    print("\nherrekende minuten versus een kapotte teller\n")
    ok15 = test_minuut_revisie_versus_kapotte_teller()

    print("\nde basiskans komt uit tekst, niet uit opmaak\n")
    ok16 = test_kans_komt_uit_tekst_niet_uit_opmaak()

    print("\neen controle die wel kan afgaan\n")
    ok17 = test_controle_ziet_eenheidskansen()

    print("\nde sweep over ontbrekende kansen\n")
    ok18 = test_sweep_zwijgt_over_ontbrekende_kansen()

    print("\nduizendtallen in de seizoenstellers\n")
    ok19 = test_duizendscheiding()

    print("\nkaartdeltas die niet kunnen\n")
    ok20 = test_kaartdelta_onmeetbaar()

    print("\neen controle die ook bij nul kansen afgaat\n")
    ok21 = test_controle_ziet_lege_kansen()

    print("\neen broncorrectie versus data die wegvalt\n")
    ok22 = test_broncorrectie_versus_wegvallende_data()

    print("\neen variatietoets die zegt dat hij niets meet\n")
    ok23 = test_variatietoets_meldt_dat_hij_niets_meet()

    print("\nde liniepaginas van de prijzenlijst\n")
    ok24 = test_liniepaginas_leveren_de_hele_lijst()

    print("\neen afgekapte prijslijst\n")
    ok25 = test_afgekapte_prijslijst_valt_op()

    print("\nde broncontrole leest dezelfde lijst als de scrape\n")
    ok26 = test_broncontrole_leest_dezelfde_lijst_als_de_scrape()

    print("\nde tweede blessurebron\n")
    ok27 = test_tweede_blessurebron()

    print()
    if all([ok1, ok2, ok3, ok4, ok5, ok6, ok7, ok8, ok9, ok10, ok11, ok12,
            ok13, ok14, ok15, ok16, ok17, ok18, ok19, ok20, ok21,
            ok22, ok23, ok24, ok25, ok26, ok27]):
        print("OK: splits_status(), vind_bijna_match(), de opstellingsparser, het\n"
              "    kolomformaat van spelers.csv en de betaalmuurgrens gedragen zich\n"
              "    zoals verwacht.")
    else:
        sys.exit("MISLUKT: zie hierboven.")


if __name__ == "__main__":
    main()
