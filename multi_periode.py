#!/usr/bin/env python3
"""
Transferadvies over meerdere ronden vooruit, in plaats van alleen de eerst-
volgende -- stap 4 uit het optimalisatieplan.

Waarom dit een probleem is voor de bestaande zoeker: `beste_transfers` in
cvhj_model.py optimaliseert precies EEN ronde. Een speler met een zware
tegenstander deze week maar een makkelijke serie daarna wordt daardoor te laag
gewaardeerd, en andersom. Dit script telt de verwachte punten van de komende
`--horizon` ronden mee, met een aftakelende weging (`--decay`, standaard 0,84
per ronde verder weg) zodat een verre ronde meetelt maar niet even zwaar als
de eerstvolgende.

Wat er WEL en NIET verandert ten opzichte van cvhj_model.py:
- De clubratings en spelersproductie komen uit dezelfde `schat_clubratings` en
  `bouw_pool` als het bestaande model -- alleen het PROGRAMMA per toekomstige
  ronde verschilt, en dat komt uit dezelfde programma.csv (met --horizon
  gescrapet, zie scrape_programma.py).
- Voor toekomstige ronden zijn geen marktkansen nodig: bouw_pool gebruikt per
  wedstrijd alleen de twee clubs (via de clubratings), geen kans_thuis/
  kans_gelijk/kans_uit. Een ronde ver vooruit, zonder kansen vooraf, is dus
  even bruikbaar als de eerstvolgende.
- De bank-korting (zwakste per linie telt 50%) wordt PER RONDE toegepast,
  net als op de site. Tot 13 september 2026 gebeurde dat op de som over de
  horizon, als bewuste vereenvoudiging. Dat bleek geen vereenvoudiging maar
  een fout in de doelfunctie: de MILP maximaliseerde iets anders dan wat je
  werkelijk scoort, en onderschatte stelselmatig de ploeg waarvan de zwakste
  schakel per ronde wisselt. De extra variabelen (n per ronde) kosten niets --
  de oplostijd ging van 20 naar 140 ms bij horizon 3. waardeer_horizon() is de
  onafhankelijke referentie waartegen test_multi_periode.py dat naleest.
- Inhaalduels worden alleen voor de eerstvolgende ronde meegeteld, zoals in
  cvhj_model.py. Een inhaalduel drie ronden verderop zou dubbel tellen met de
  reguliere wedstrijd van die ronde, dus wordt dat risico hier vermeden door
  het simpelweg te laten liggen (kleine onderschatting op die ene ronde).

Oplosser: scipy.optimize.milp (HiGHS als backend -- geen extra installatie
nodig, scipy is al aanwezig). Het model kiest de spelersset EN de bankplek
per linie tegelijk als een lineair 0/1-probleem; zie de code voor de precieze
formulering. Dat vervangt de brute-force-opsomming uit cvhj_model.py, die voor
meerdere ronden tegelijk niet meer zou passen (elke extra ronde vermenigvuldigt
de kandidatenlijst die combinatorisch doorzocht moet worden).

Gebruik:
    python multi_periode.py --ronde 6 --transfers 1 --horizon 4
    python multi_periode.py --ronde 6 --transfers 1 --horizon 4 --vergelijk

--vergelijk draait ook cvhj_model.py's brute-force zoeker op ronde 0 alleen,
zodat je ziet OF en WAAROM het multi-ronde-advies afwijkt.

Validatie (zie test_multi_periode.py): met --horizon 1 moet dit script exact
dezelfde beste spelersgroep en score vinden als cvhj_model.py's brute-force
zoeker, voor hetzelfde aantal transfers -- de MILP is dan een ander
algoritme voor precies dezelfde vraag, dus het antwoord moet identiek zijn.
"""
import argparse
import collections
import datetime
import importlib.util
import sys
from pathlib import Path

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

HIER = Path(__file__).parent


def laad_model():
    spec = importlib.util.spec_from_file_location("cvhj_model", HIER / "cvhj_model.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def lees_programma_per_ronde(pad, m):
    """programma.csv -> {ronde: ([(thuis, uit)], {club: (tegenstander, is_thuis)})}.

    Net als cvhj_model.lees_programma, maar dan voor ALLE ronden die in het
    bestand staan in plaats van alleen de rijen zonder 'ronde'-filter -- nodig
    omdat --horizon meerdere ronden in hetzelfde bestand zet.
    """
    if not Path(pad).exists():
        return {}
    rijen = m.lees(pad)
    per_ronde = collections.defaultdict(lambda: ([], {}))
    # Per ronde: welke wedstrijden staan er wel onder, maar vallen er qua
    # datum buiten? Zie cvhj_model.verplaatst_uit_ronde(). Die worden hier
    # overgeslagen EN apart teruggegeven, want het verschil tussen "deze
    # wedstrijd is verplaatst" en "deze ronde is al begonnen" bepaalt of een
    # advies geweigerd moet worden of alleen een opmerking verdient.
    verplaatst = {}
    for ronde in {int(r["ronde"]) for r in rijen if r.get("ronde")}:
        buiten = m.verplaatst_uit_ronde(rijen, ronde)
        if buiten:
            verplaatst[ronde] = buiten
    for r in rijen:
        ronde = int(r["ronde"])
        thuis, uit = m.norm_club(r["thuis"]), m.norm_club(r["uit"])
        soort = r.get("soort", "regulier")
        programma, inhaal = per_ronde[ronde]
        if soort == "regulier":
            if (r["thuis"], r["uit"]) in verplaatst.get(ronde, {}):
                continue
            programma.append((thuis, uit))
        elif soort == "inhaal":
            inhaal[thuis] = (uit, True)
            inhaal[uit] = (thuis, False)
    return dict(per_ronde), verplaatst


def bouw_horizon_pools(m, prijsrijen, spelerrijen, aanval, verdediging, thuisvoordeel,
                       per_ronde, start_ronde, horizon, venster, min_minuten, fbref=None,
                       afwezig=None, ronde_datum=None):
    """Eén bouw_pool-aanroep per ronde in de horizon; retourneert
    {speler_id: [E_0, E_1, ...]} en de metadata-pool (van ronde 0, voor
    prijs/club/pos -- die veranderen niet binnen de horizon).

    `fbref` (m.lees_spelerstats()'s resultaat, of None) wordt ONGEWIJZIGD per ronde
    doorgegeven aan bouw_pool -- dezelfde xG/assist/kaart-schatting geldt voor
    elke ronde in de horizon, er is geen ronde-specifieke fbref-data.

    `afwezig` (m.lees_afwezigen()'s eerste retourwaarde, of None) gaat om
    dezelfde reden ongewijzigd mee, maar met een BELANGRIJKE beperking die je
    bij het lezen van het advies moet kennen: de bron noemt geen terugkeerdatum
    (de kolom verwacht_terug was op 19 okt. 2026 in 0 van de 50 rijen gevuld),
    dus wie nu afwezig is, valt uit ALLE ronden in de horizon. Voor een
    schorsing van een wedstrijd is dat te streng: die speler is over een week
    weer speelbaar en wordt hier toch de hele horizon lang weggelaten.

    `ronde_datum` ({ronde: eerste speeldag in ISO}, uit m.ronde_datums()) maakt
    die uitsluiting PER RONDE in plaats van over de hele horizon: een speler
    met een terugkeerdatum binnen de horizon doet vanaf die ronde weer mee. Dat
    was precies de voorwaarde die hier stond -- de bron levert die datums sinds
    23-10-2026, in ISO-vorm, bij 18 van de 59 afwezigen.

    Zonder `ronde_datum` blijft de uitsluiting over de hele horizon gelden, en
    dat is ook wat er gebeurt voor de 41 afwezigen zonder datum. De afweging
    daarachter staat nog steeds: hem meenemen kan een transfer NAAR een speler
    opleveren die komende ronde niet speelt -- dat kost direct punten en een
    transfer. Hem weglaten kan een betere transfer missen -- dat kost alleen de
    kans op winst."""
    reeksen = collections.defaultdict(list)
    metadata = None
    rondes_gebruikt = []
    for k in range(horizon):
        ronde = start_ronde + k
        if ronde not in per_ronde:
            break  # geen programma meer bekend -- horizon stopt hier
        programma, inhaal = per_ronde[ronde]
        inhaal_k = inhaal if k == 0 else {}  # zie module-docstring
        # Een ronde zonder ENIGE wedstrijd is het einde van de horizon. Let op
        # de volgorde: dit moet NA inhaal_k, en over allebei. Stond hier eerst
        # alleen `if not programma`, dan viel een ronde met uitsluitend
        # inhaalduels weg -- die komt in september wel degelijk voor, en dan
        # bouwde deze functie nul pools, kreeg koppel_selectie() een lege
        # kandidatenlijst, werd de hele selectie als dood slot (E=0)
        # toegevoegd en gaf de MILP 0.00 met een ongewijzigd elftal, terwijl
        # de brute-force zoeker die inhaalduels gewoon meenam. De
        # regressietest zag het verschil pas toen programma.csv voor het eerst
        # zo'n ronde bevatte (12 september 2026, live in wekelijks.yml).
        if not programma and not inhaal_k:
            break
        pool = m.bouw_pool(prijsrijen, spelerrijen, aanval, verdediging, thuisvoordeel,
                           programma, inhaal_k, laatste_ronde=start_ronde - 1,
                           venster=venster, min_minuten=min_minuten, fbref=fbref,
                           afwezig=afwezig, meld=(k == 0),
                           peildatum=(ronde_datum or {}).get(ronde))
        if metadata is None:
            metadata = {p["speler_id"]: p for p in pool}
        for p in pool:
            reeksen[p["speler_id"]].append(p["E"])
        rondes_gebruikt.append(ronde)
    return reeksen, metadata or {}, rondes_gebruikt


def bereken_multi_E(reeksen, decay):
    """E_multi[speler_id] = som over k van decay**k * E_k."""
    return {sid: sum((decay ** k) * e for k, e in enumerate(waarden))
            for sid, waarden in reeksen.items()}


def som_horizon(reeksen, decay, spelers):
    """Gedecayde som over de horizon voor een gegeven groep spelers, ZONDER
    bankkorting -- alle vijftien tellen voor 100%.

    Dit is niet de waarde van een ploeg; daarvoor is waardeer_horizon(). Deze
    functie blijft bestaan omdat hij precies bereken_multi_E() weerspiegelt
    (dood slot of niet in de pool telt als 0), wat handig is om te
    controleren dat die twee hetzelfde optellen."""
    return sum(sum((decay ** k) * e for k, e in enumerate(reeksen.get(s["speler_id"], [])))
              for s in spelers)


def ronde_e(reeksen, speler_id, k):
    """E van deze speler in ronde-index k; 0.0 als hij er niet in voorkomt."""
    waarden = reeksen.get(speler_id, ())
    return waarden[k] if k < len(waarden) else 0.0


def waardeer_horizon(m, reeksen, decay, spelers, aantal_rondes):
    """DE waarde van een ploeg over de horizon: per ronde de beste opstelling,
    met de zwakste per linie op de bank voor 50%, gedecayd opgeteld.

    Waarom dit er moet zijn. De MILP rekende met EEN bank voor de hele
    horizon, terwijl de site per ronde opnieuw opstelt. Op drie ronden scheelt
    dat zo'n 0,6% -- klein, maar niet willekeurig: het benadeelt stelselmatig
    de ploeg waarvan de zwakste schakel per ronde wisselt, en dat is juist een
    goed gespreide ploeg.

    Erger was de vergelijking die main() liet zien. Daar stond de MILP-score
    (mét bankkorting) naast som_horizon() van het huidige team (ZONDER
    bankkorting). Twee getallen op één regel, in verschillende eenheden, met
    "huidig team" ernaast alsof het een eerlijke vergelijking was. Nu rekenen
    beide kanten via deze ene functie.

    Die dubbelrol is met opzet: dit is ook de ONAFHANKELIJKE referentie
    waartegen test_multi_periode.py de MILP-score naleest. Komen die twee niet
    tot op een haar overeen, dan klopt de formulering niet -- ongeacht of de
    solver 'optimal' zegt.
    """
    totaal = 0.0
    for k in range(aantal_rondes):
        per_ronde = [{**s, "E": ronde_e(reeksen, s["speler_id"], k)} for s in spelers]
        totaal += (decay ** k) * m.opstelling(per_ronde)[2]
    return totaal


def koppel_selectie(m, selectie_in, kandidaten, extra_waarde=None):
    """Matcht selectie_in (uit lees_selectie) tegen de kandidatenlijst op naam+club.

    Voor een speler die niet exact matcht, wordt eerst m.vind_bijna_match()
    geprobeerd (zelfde club, naam-woorden een deelverzameling van elkaar --
    het vangnet voor een vervuilde naam in prijzen.csv, zie de docstring
    daar). Matcht ook dat niet (te weinig speeltijd, geblesseerd, of echt
    niet gevonden -- net als in cvhj_model.py's main()), dan wordt een dood
    slot toegevoegd aan `kandidaten` (in-place), met E=0. Als `extra_waarde`
    is meegegeven (bv. e_multi), krijgt dat dode slot daar ook een waarde
    0.0, in-place.

    Retourneert de speler_id's van de huidige 15, en (als tweede waarde) een
    lijst (selectienaam, gevonden marktnaam) voor elke bijna-match, zodat de
    aanroeper dit kan melden.
    """
    selectie_ids, bijna_match = set(), []
    for naam, (club, pos, prijs) in selectie_in.items():
        sid = m.norm(naam)
        match, was_bijna = m.koppel_speler(naam, club, kandidaten)
        if match:
            if was_bijna:
                bijna_match.append((naam, match["speler"]))
            selectie_ids.add(match["speler_id"])
        else:
            dood_id = f"__huidig__{sid}"
            kandidaten.append({"speler": naam, "speler_id": dood_id, "club": club,
                               "pos": pos, "prijs": prijs, "E": 0.0})
            if extra_waarde is not None:
                extra_waarde[dood_id] = 0.0
            selectie_ids.add(dood_id)
    return selectie_ids, bijna_match


# Miniem gewicht om gelijke oplossingen deterministisch te breken ten gunste
# van de huidige selectie. Zie de uitleg bij los_op(); de waarde is zo gekozen
# dat vijftien keer deze straf (1.5e-5) ruim onder elke betekenisvolle winst
# blijft -- en ook onder de 0,05 waarmee test_multi_periode.py scores
# vergelijkt.
TIEBREAK = 1e-6


def los_op(kandidaten, e_multi, selectie_ids, budget, transfers_toegestaan, formaties_dict,
           reeksen=None, decay=None, aantal_rondes=1):
    """De MILP: kies 15 spelers (met bankplek-korting), binnen budget/club/
    formatie/transferregels, die de som van e_multi maximaliseren.

    `kandidaten`: lijst van pool-dicts (speler, speler_id, club, pos, prijs).
    `selectie_ids`: speler_id's van de HUIDIGE 15 (voor de transferregel).
    `formaties_dict`: cvhj_model.FORMATIES, {(v,m,a)-telling: naam}.
    `reeksen`/`decay`/`aantal_rondes`: geef deze mee om de bank PER RONDE te
        laten kiezen (zie hieronder). Zonder deze drie valt de functie terug
        op één bank voor de hele horizon -- bij horizon 1 is dat hetzelfde.
    Retourneert (nieuwe_selectie: list[dict], score: float) of (None, None)
    als er geen toelaatbare oplossing is.

    BANK PER RONDE. De eerste versie koos één bankspeler per linie voor de
    hele horizon. De site stelt elke ronde opnieuw op, dus dat onderschatte
    elke ploeg, en niet gelijkmatig: juist de ploeg waarvan de zwakste schakel
    per ronde wisselt werd benadeeld. Gemeten op drie ronden: 130,21 tegen
    130,98, oftewel 0,6%. Met `reeksen` erbij krijgt elke ronde zijn eigen
    bankvariabelen. Bij horizon 1 verandert er niets -- dan is het letterlijk
    dezelfde formulering.

    TIE-BREAK. In een ronde met weinig wedstrijden heeft het overgrote deel
    van de markt E=0 (gemeten: 78% in een inhaalronde). Er zijn dan duizenden
    even goede ploegen en de solver kiest er willekeurig een; volgende week
    mogelijk een andere, zonder dat er iets te winnen valt. Daarom een
    minieme straf op elke speler die NIET in de huidige selectie zit: bij een
    exacte gelijkstand wint behoud. De straf zit alleen in de doelfunctie die
    de solver minimaliseert -- de teruggegeven `score` wordt apart uitgerekend
    en is er dus vrij van.
    """
    n = len(kandidaten)
    if n == 0:
        return None, None

    posities = ["K", "V", "M", "A"]
    formaties = list(formaties_dict.items())  # [((v,m,a), naam), ...]

    # Bank per ronde alleen als we de E per ronde kennen. Anders één bank voor
    # de hele horizon, precies zoals voorheen.
    per_ronde = reeksen is not None and decay is not None
    n_r = aantal_rondes if per_ronde else 1

    def bank_e(i, k):
        """De E waarmee een bankplek in ronde k gewogen wordt."""
        if per_ronde:
            return (decay ** k) * ronde_e(reeksen, kandidaten[i]["speler_id"], k)
        return e_multi.get(kandidaten[i]["speler_id"], 0.0)

    # Variabelen: x_0..x_{n-1} (in selectie), y_{i,k} (speler i is bankplek van
    # zijn linie in ronde k), f_0..f_{len(formaties)-1} (actieve formatie).
    n_f = len(formaties)
    n_var = n + n * n_r + n_f

    def x(i): return i
    def y(i, k=0): return n + k * n + i
    def f(j): return n + n * n_r + j

    c = np.zeros(n_var)
    for i, p in enumerate(kandidaten):
        e = e_multi.get(p["speler_id"], 0.0)
        c[x(i)] = -e         # maximaliseren = minimaliseren van -e
        if p["speler_id"] not in selectie_ids:
            c[x(i)] += TIEBREAK      # gelijkspel? dan wint behoud
        for k in range(n_r):
            c[y(i, k)] = 0.5 * bank_e(i, k)   # bank telt voor 50%

    constraints = []
    A_eq_rows, b_eq = [], []

    def eq(row, waarde):
        A_eq_rows.append(row); b_eq.append(waarde)

    # 1. precies 15 spelers
    row = np.zeros(n_var)
    for i in range(n): row[x(i)] = 1
    eq(row, 15)

    # 2. precies 2 keepers
    row = np.zeros(n_var)
    for i, p in enumerate(kandidaten):
        if p["pos"] == "K": row[x(i)] = 1
    eq(row, 2)

    # 3. precies 1 actieve formatie
    row = np.zeros(n_var)
    for j in range(n_f): row[f(j)] = 1
    eq(row, 1)

    # 4. aantal per linie (V, M, A) volgt de actieve formatie
    for li, pos in enumerate(("V", "M", "A")):
        row = np.zeros(n_var)
        for i, p in enumerate(kandidaten):
            if p["pos"] == pos: row[x(i)] = 1
        for j, (telling, _naam) in enumerate(formaties):
            row[f(j)] = -telling[li]
        eq(row, 0)

    # 5. exact 1 bankplek per linie, PER RONDE
    for k in range(n_r):
        for pos in posities:
            row = np.zeros(n_var)
            for i, p in enumerate(kandidaten):
                if p["pos"] == pos: row[y(i, k)] = 1
            eq(row, 1)

    A_ub_rows, b_ub = [], []

    def ub(row, waarde):
        A_ub_rows.append(row); b_ub.append(waarde)

    # 6. y_{i,k} <= x_i (alleen een geselecteerde speler kan de bankplek zijn)
    for k in range(n_r):
        for i in range(n):
            row = np.zeros(n_var)
            row[y(i, k)] = 1; row[x(i)] = -1
            ub(row, 0)

    # 7. budget
    row = np.zeros(n_var)
    for i, p in enumerate(kandidaten): row[x(i)] = p["prijs"]
    ub(row, budget)

    # 8. max 1 speler per club
    for club in {p["club"] for p in kandidaten}:
        row = np.zeros(n_var)
        for i, p in enumerate(kandidaten):
            if p["club"] == club: row[x(i)] = 1
        ub(row, 1)

    # 9. transferregel: hooguit `transfers_toegestaan` van de huidige 15 mogen weg
    # (selectie_ids zit altijd volledig in kandidaten -- de aanroeper vult
    # ontbrekende spelers aan met een dood slot, E=0, voordat los_op wordt
    # aangeroepen, dus de ondergrens is gewoon len(selectie_ids) - transfers).
    row = np.zeros(n_var)
    for i, p in enumerate(kandidaten):
        if p["speler_id"] in selectie_ids: row[x(i)] = 1
    constraints.append(LinearConstraint(row, len(selectie_ids) - transfers_toegestaan, np.inf))

    if A_eq_rows:
        constraints.append(LinearConstraint(np.array(A_eq_rows), np.array(b_eq), np.array(b_eq)))
    if A_ub_rows:
        constraints.append(LinearConstraint(np.array(A_ub_rows), -np.inf, np.array(b_ub)))

    integrality = np.ones(n_var)
    bounds = Bounds(0, 1)

    res = milp(c, constraints=constraints, integrality=integrality, bounds=bounds)
    if not res.success:
        return None, None


    xv = res.x[:n]
    gekozen = [kandidaten[i] for i in range(n) if xv[i] > 0.5]
    # De score los van de doelfunctie uitrekenen, zodat de TIEBREAK-straf er
    # niet in meelekt en het getal precies betekent wat het zegt.
    score = sum(e_multi.get(p["speler_id"], 0.0) for p in gekozen)
    for k in range(n_r):
        score -= 0.5 * sum(bank_e(i, k) for i in range(n) if res.x[y(i, k)] > 0.5)
    return gekozen, score


def transferladder(kandidaten, e_multi, selectie_ids, budget, maximaal, formaties_dict,
                   reeksen=None, decay=None, aantal_rondes=1):
    """Wat levert de 1e, 2e, ... transfer eigenlijk op?

    De MILP kreeg tot nu toe een vast aantal transfers mee en gebruikte dat
    altijd volledig op zodra het iets opleverde -- ook als dat een tiende punt
    was. Gemeten in een inhaalronde: de eerste transfer bracht +1,39, de
    tweede +0,10. Een transfer heeft optiewaarde (je hebt er een paar per
    periode) en die stond nergens in de formulering. Zelfs de code wist het
    half: er staat al een waarschuwing dat een transfer bewaren kan lonen bij
    een periodestart, naast een optimalisator die er niets mee deed.

    Deze functie lost het probleem k = 0..maximaal keer op en geeft per stap
    de marginale winst. Dat is geen aanname maar een meting; wat je met die
    getallen doet, bepaalt de drempel in main(). Vier keer oplossen kost bij
    250 kandidaten ongeveer 80 ms.

    Retourneert een lijst [(k, ploeg, score, marginale_winst), ...].
    """
    ladder = []
    vorige = None
    for k in range(maximaal + 1):
        ploeg, score = los_op(kandidaten, e_multi, selectie_ids, budget, k, formaties_dict,
                              reeksen=reeksen, decay=decay, aantal_rondes=aantal_rondes)
        if ploeg is None:
            break
        ladder.append((k, ploeg, score, 0.0 if vorige is None else score - vorige))
        vorige = score
    return ladder


def kies_uit_ladder(ladder, drempel):
    """De grootste k waarvoor ELKE stap tot en met k de drempel haalt.

    Bewust niet 'de beste k met winst boven de drempel': als de tweede
    transfer niets oplevert en de derde wel, dan is dat een grillig
    randgeval waarin je er beter twee kunt bewaren. Stoppen bij de eerste
    magere stap is voorspelbaar en makkelijk uit te leggen.
    """
    gekozen = ladder[0]
    for stap in ladder[1:]:
        if stap[3] < drempel:
            break
        gekozen = stap
    return gekozen


def dekking_van_ronde(per_ronde, ronde, selectie_in, volledig=None,
                      verplaatst=None):
    """Hoeveel wedstrijden van deze ronde staan er nog in het programma?

    Pouletips haalt een gespeelde wedstrijd uit het programma. Draait het
    advies dus midden in een ronde, dan ontbreken de clubs die al geweest
    zijn -- en hun spelers krijgen E=0, alsof ze niet spelen.

    `volledig` wordt afgeleid uit de ronde met de MEESTE wedstrijden in
    hetzelfde bestand, niet uit een constante 18/2. Zo blijft dit kloppen als
    de competitie ooit van omvang verandert, en meet het zichzelf aan de
    eigen bron in plaats van aan een aanname.

    `verplaatst` zijn de wedstrijden die wel onder deze ronde staan maar er
    qua datum buiten vallen (zie cvhj_model.verplaatst_uit_ronde). Die tellen
    MEE in `volledig`: de ronde is dan niet half gedraaid maar kleiner, en dat
    onderscheid bepaalt of het advies geweigerd moet worden of alleen een
    opmerking verdient. Zonder deze correctie zou een verplaatste wedstrijd
    een weigering opleveren met de uitleg "de ronde is al begonnen", en dat
    is onwaar.
    """
    duels = per_ronde[ronde][0]
    verplaatst = verplaatst or {}
    if volledig is None:
        maten = [len(v[0]) for v in per_ronde.values()]
        volledig = max(maten, default=len(duels))
    clubs = {c for duel in duels for c in duel}
    # selectie_in is {naam: (club, positie, prijs)} uit lees_selectie().
    geraakt = sorted(naam for naam, gegevens in (selectie_in or {}).items()
                     if gegevens and gegevens[0] and gegevens[0] not in clubs)
    clubs_verplaatst = {c for duel in verplaatst for c in duel}
    raakt_mij = sorted(naam for naam, gegevens in (selectie_in or {}).items()
                       if gegevens and gegevens[0] in clubs_verplaatst)
    return {"wedstrijden": len(duels) + len(verplaatst), "verwacht": volledig,
            "eigen_spelers_zonder_wedstrijd": geraakt,
            "verplaatst": dict(verplaatst),
            "eigen_spelers_verplaatst": raakt_mij}


def main():
    import math

    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--clubs", default="clubs.csv")
    p.add_argument("--spelers", default="spelers.csv")
    p.add_argument("--prijzen", default="prijzen.csv")
    p.add_argument("--programma", default="programma.csv")
    p.add_argument("--selectie", default="selectie.csv")
    p.add_argument("--perioden", default="perioden.csv")
    p.add_argument("--afwezigen", default="afwezigen.csv",
                   help="geblesseerden en geschorsten van de opstellingspagina's; "
                        "ontbreekt het, dan blijft alleen de blessurevlag uit "
                        "prijzen.csv over")
    p.add_argument("--afwezigen-max-dagen", type=int, default=4,
                   help="waarschuw als afwezigen.csv ouder is dan dit")
    p.add_argument("--seizoen", default="spelers_seizoen.csv",
                   help="seizoensmomentopname; terugval voor assists en kaarten als "
                        "spelerstats.csv ontbreekt (bevat geen verwachte goals)")
    p.add_argument("--opstellingen", default="opstellingen.csv",
                   help="vermoedelijke opstellingen; wordt gebruikt om te MELDEN wie "
                        "zijn basisplaats lijkt te zijn verloren, niet om te rekenen")
    p.add_argument("--stats", "--xg", "--fbref", dest="xg", default="spelerstats.csv",
                   help="assists/kaarten van scrape_statistieken.py; ontbreekt het, dan "
                        "draait dit script zoals vóór stap 5")
    p.add_argument("--ronde", type=int, required=True)
    p.add_argument("--transfers", default="1",
                   help="aantal transfers, of 'auto' (3 bij een periodestart, anders 1)")
    p.add_argument("--transfer-drempel", type=float, default=0.0, metavar="PUNTEN",
                   help="gebruik een transfer alleen als hij minstens dit aantal punten "
                        "oplevert; de rest bewaar je. Standaard 0.0 (alles gebruiken wat "
                        "wint, het oude gedrag) -- de transferladder in de uitvoer laat "
                        "zien wat een hogere drempel zou doen.")
    p.add_argument("--horizon", default="auto",
                   help="aantal ronden vooruit (incl. de eerstvolgende), of 'auto' "
                        "(tot de volgende periodestart, of 6 zonder perioden.csv)")
    p.add_argument("--halve-ronde", action="store_true",
                   help="doorgaan terwijl de ronde al begonnen is; standaard "
                        "weigert dit script dat, zie de uitleg bij de controle")
    p.add_argument("--decay", type=float, default=0.84, help="gewicht per ronde verder weg")
    p.add_argument("--venster", type=int, default=6)
    p.add_argument("--min-minuten", type=int, default=60)
    p.add_argument("--json", metavar="BESTAND", help="besluit machineleesbaar wegschrijven, "
                                                      "zelfde vorm als cvhj_model.py --json")
    p.add_argument("--vergelijk", action="store_true",
                   help="ook cvhj_model.py's brute-force zoeker op ronde 0 draaien, ter vergelijking")
    a = p.parse_args()

    m = laad_model()

    clubrijen = m.lees(a.clubs)
    spelerrijen = m.lees(a.spelers)
    prijsrijen = m.lees(a.prijzen)
    # HARD stoppen in plaats van stil terugvallen. Hier stond
    # `m.lees_selectie(a.selectie) or m.SELECTIE`: ontbrak selectie.csv, dan
    # draaide het advies op de hardgecodeerde ploeg van 6 september -- zonder
    # een enkele melding, ook niet in het log (cvhj_model.py printte tenminste
    # nog een LET OP). Een advies over de verkeerde ploeg is erger dan geen
    # advies; de workflow valt dan terug op cvhj_model.py en dat meldt het.
    selectie_in = m.lees_selectie(a.selectie)
    if selectie_in is None:
        sys.exit(f"GEEN SELECTIE: {a.selectie} niet gevonden. Zonder je echte "
                 f"vijftien is elk transferadvies over een andere ploeg dan de "
                 f"jouwe. Draai synchroniseer_selectie.py --schrijf, of geef "
                 f"--selectie met het juiste pad.")

    perioden = m.lees_perioden(a.perioden)
    periode, is_start, tot_volgende = m.periodestand(a.ronde, perioden)

    if str(a.transfers).lower() == "auto":
        if not perioden:
            sys.exit(f"--transfers auto vraagt om {a.perioden}, maar die is er niet.")
        a.transfers = 3 if is_start else 1
        print(f"--transfers auto -> {a.transfers}")
    else:
        a.transfers = int(a.transfers)

    if str(a.horizon).lower() == "auto":
        # Tot de volgende periodestart: daarna is de keuze toch weer helemaal
        # vrij (3 transfers), dus verder vooruitkijken heeft geen zin. Zonder
        # perioden.csv (of in de laatste periode, die geen opvolger heeft) een
        # vaste bovengrens van 6 ronden -- ruim boven de langste periode (5).
        a.horizon = tot_volgende if tot_volgende else 6
        print(f"--horizon auto -> {a.horizon}")
    else:
        a.horizon = int(a.horizon)

    if periode:
        if is_start:
            print(f"\n*** RONDE {a.ronde} START PERIODE {periode}: 3 TRANSFERS TOEGESTAAN ***")
        elif tot_volgende == 1:
            print(f"\nLET OP: volgende ronde start een nieuwe periode met 3 transfers. "
                  f"Een transfer nu bewaren kan lonen.")
        elif tot_volgende:
            print(f"Periode {periode}; volgende periodestart over {tot_volgende} ronden.")

    aanval, verdediging, thuisvoordeel, n_obs = m.schat_clubratings(clubrijen)
    print(f"Clubratings uit {n_obs} wedstrijden (thuisvoordeel x{math.exp(thuisvoordeel):.2f})")

    pad_xg = m.stats_pad(a.xg)
    fbref = m.lees_spelerstats(pad_xg)
    stats_soort = "spelerstats"
    if fbref is None:
        # Zelfde terugval als in cvhj_model.py: de seizoensmomentopname levert
        # assists en kaarten, geen verwachte goals. Zie m.stats_uit_seizoen().
        fbref = m.stats_uit_seizoen(a.seizoen)
        if fbref is not None:
            stats_soort = "seizoen"
            print(f"LET OP: {pad_xg} niet gevonden - assists en kaarten komen uit "
                  f"{a.seizoen} ({len(fbref)} spelers). Verwachte goals zitten daar "
                  f"niet in, dus de doelpuntenschatting blijft op het eigen venster.")
        else:
            stats_soort = "geen"
            print(f"LET OP: {pad_xg} niet gevonden en {a.seizoen} ook niet bruikbaar - "
                  f"het model draait zonder assists en kaarten.")
    else:
        print(f"spelerstats geladen: {len(fbref)} spelers uit {pad_xg}")

    afwezig, afw_opgehaald = m.lees_afwezigen(a.afwezigen)
    bron_afwezigen = "bestand"
    if afwezig is None:
        bron_afwezigen = "ontbreekt"
        print(f"LET OP: {a.afwezigen} niet gevonden - alleen de blessurevlag uit "
              f"prijzen.csv sluit nog spelers uit. Schorsingen worden dan niet "
              f"gezien. Draai scrape_eredivisie.py.")
    else:
        print(f"afwezigen geladen: {len({v['speler'] for v in afwezig.values()})} spelers "
              f"uit {a.afwezigen} (opgehaald {afw_opgehaald or 'onbekend'})")
        if afw_opgehaald:
            try:
                oud = (datetime.date.today() - datetime.date.fromisoformat(afw_opgehaald)).days
            except ValueError:
                oud = None
            if oud is not None and oud > a.afwezigen_max_dagen:
                bron_afwezigen = "verouderd"
                print(f"LET OP: {a.afwezigen} is {oud} dagen oud. Spelers die sindsdien "
                      f"hersteld zijn, worden nu onterecht uitgesloten.")

    # Vermoedelijke opstelling: alleen melden, geen getal aanraken. De reden
    # staat in m.lees_opstellingen() -- het percentage van de bron is geen kans.
    elf, opst_opgehaald = m.lees_opstellingen(a.opstellingen, a.ronde)
    bron_opstellingen = "bestand"
    if elf is None:
        bron_opstellingen = "ontbreekt"
        print(f"LET OP: {a.opstellingen} niet gevonden - er wordt niet gemeld wie "
              f"zijn basisplaats lijkt te zijn verloren. Draai scrape_eredivisie.py.")
    elif not elf:
        bron_opstellingen = "andere_ronde"
        print(f"LET OP: {a.opstellingen} bevat geen rijen voor ronde {a.ronde} - het "
              f"bestand gaat over een andere ronde en wordt niet gebruikt.")
    else:
        print(f"opstellingen geladen: vermoedelijke elf van {len(elf)} clubs voor "
              f"ronde {a.ronde} (opgehaald {opst_opgehaald or 'onbekend'})")

    # Eerste speeldag per ronde, zodat een afwezige met een terugkeerdatum
    # binnen de horizon vanaf die ronde weer meedoet in plaats van alle drie
    # de ronden uitgesloten te blijven.
    ronde_datum = m.ronde_datums(clubrijen)
    if afwezig and not ronde_datum.get(a.ronde):
        print(f"LET OP: geen datum voor ronde {a.ronde} in {a.clubs} - afwezigen "
              f"worden over de hele horizon uitgesloten zonder naar hun "
              f"terugkeerdatum te kijken.")

    per_ronde, verplaatst = lees_programma_per_ronde(a.programma, m)
    if a.ronde not in per_ronde:
        sys.exit(f"Geen programma voor ronde {a.ronde} in {a.programma}. "
                 f"Draai eerst scrape_programma.py --ronde {a.ronde} --horizon {a.horizon}.")

    # IS DE RONDE AL BEGONNEN? Het advies van ronde 6 liep op 12-09-2026,
    # midden in een ronde die van 11 tot 13 september duurde. Het programma
    # bevatte toen nog 5 van de 9 wedstrijden -- de gespeelde waren eruit --
    # en de acht clubs die al geweest waren bestonden voor het model niet meer.
    # Drie basisspelers kregen daardoor E=0.
    #
    # Dat is erger dan een onnauwkeurige verwachting. De zoeker ziet een speler
    # met E=0 als een dood slot en wil hem WEGDOEN, terwijl die speler enkel
    # al gespeeld heeft. Het advies raadt dan aan je beste spelers te verkopen
    # omdat ze hun punten al binnen hebben.
    #
    # Daarom weigeren, niet waarschuwen. Een waarschuwing boven een advies dat
    # er verder normaal uitziet, wordt gelezen als een formaliteit -- en dit
    # advies is niet minder nauwkeurig maar onbruikbaar. Wie de rest van een
    # halve ronde toch wil bekijken, zegt dat expliciet met --halve-ronde.
    ronde_gedekt = dekking_van_ronde(per_ronde, a.ronde, selectie_in,
                                     verplaatst=verplaatst.get(a.ronde))
    wedstrijden_nu, volledig = ronde_gedekt["wedstrijden"], ronde_gedekt["verwacht"]

    # VERPLAATST IS GEEN GESPEELD. Een wedstrijd die onder deze ronde staat
    # maar weken later valt, maakt de ronde kleiner zonder dat er iets is
    # afgewerkt. Dat weigeren met "de ronde is al begonnen" is een blokkade
    # met een onjuiste uitleg -- en een weigering die je niet kunt vertrouwen
    # leer je wegklikken. Dus: benoemen, en gewoon doorrekenen. De spelers van
    # die clubs krijgen vanzelf E=0 omdat ze geen wedstrijd hebben.
    weg = ronde_gedekt.get("verplaatst") or {}
    if weg:
        clubs = ", ".join(f"{t_}-{u}" for (t_, u) in sorted(weg))
        raakt = ronde_gedekt.get("eigen_spelers_verplaatst") or []
        print(f"LET OP: {len(weg)} wedstrijd(en) van ronde {a.ronde} worden later "
              f"gespeeld en tellen hier niet mee: {clubs}."
              + (f" In jouw selectie raakt dat: {', '.join(raakt)}." if raakt
                 else ""))

    if wedstrijden_nu < volledig:
        geraakt = ronde_gedekt["eigen_spelers_zonder_wedstrijd"]
        kop = (f"RONDE {a.ronde} IS AL BEGONNEN: het programma bevat "
               f"{wedstrijden_nu} van de {volledig} wedstrijden"
               + (f" ({len(weg)} daarvan staan hierboven als verplaatst)"
                  if weg else "") + ".")
        if not a.halve_ronde:
            sys.exit(
                f"{kop}\n"
                f"De {volledig - wedstrijden_nu} gespeelde wedstrijden staan er niet "
                f"meer in, dus hun spelers krijgen E=0 en de zoeker wil ze "
                f"WEGDOEN -- ook je beste, juist omdat ze hun punten al binnen "
                f"hebben.\n"
                + (f"In jouw selectie raakt dat: {', '.join(geraakt)}.\n"
                   if geraakt else "")
                + f"Draai dit advies voor ronde {a.ronde + 1}, of gebruik "
                  f"--halve-ronde als je bewust naar de rest van deze ronde "
                  f"wilt kijken (het resultaat is dan geen ploegadvies).")
        print(f"LET OP: {kop} Je draait met --halve-ronde, dus dit is een "
              f"advies over de REST van de ronde, geen ploegadvies."
              + (f" Zonder wedstrijd: {', '.join(geraakt)}." if geraakt else ""))

    reeksen, metadata, rondes_gebruikt = bouw_horizon_pools(
        m, prijsrijen, spelerrijen, aanval, verdediging, thuisvoordeel,
        per_ronde, a.ronde, a.horizon, a.venster, a.min_minuten, fbref=fbref,
        afwezig=afwezig, ronde_datum=ronde_datum)
    if len(rondes_gebruikt) < a.horizon:
        print(f"LET OP: programma dekt maar {len(rondes_gebruikt)}/{a.horizon} gevraagde ronden "
              f"({rondes_gebruikt}) -- horizon wordt daartoe beperkt. "
              f"Draai scrape_programma.py met --horizon {a.horizon} voor het volledige venster.")
    if not rondes_gebruikt:
        sys.exit(f"GEEN HORIZON: programma.csv bevat geen enkele wedstrijd voor ronde "
                 f"{a.ronde}. Zonder wedstrijden is elke E gelijk aan 0 en zou het "
                 f"advies 'niets doen' zijn -- dat lijkt op een uitkomst maar is het "
                 f"niet. Draai eerst scrape_programma.py --ronde {a.ronde}.")
    print(f"Horizon: ronde {rondes_gebruikt} (decay {a.decay})")

    e_multi = bereken_multi_E(reeksen, a.decay)
    kandidaten = list(metadata.values())
    m.controleer_markt(prijsrijen, kandidaten)

    # De huidige selectie moet ALTIJD als kandidaat meedoen, ook als een speler
    # (nog) niet in de horizon-pool zit (te weinig speeltijd, geblesseerd --
    # dan krijgt hij net als in cvhj_model.py een dood slot met E=0).
    selectie_ids, bijna_match = koppel_selectie(m, selectie_in, kandidaten, extra_waarde=e_multi)
    op_speler_id = {p["speler_id"]: p for p in kandidaten}

    # Huidig team (VOOR een eventuele transfer), met ronde-0-E -- exact wat
    # cvhj_model.py's "huidig" in besluit.json ook laat zien.
    selectie_huidig = [op_speler_id[sid] for sid in selectie_ids]
    eigen_buiten_elf = m.niet_in_vermoedelijke_elf(selectie_huidig, elf)
    if eigen_buiten_elf:
        print(f"\nUIT DE VERMOEDELIJKE ELF, IN JOUW SELECTIE "
              f"(de verwachting hieronder rekent hier NIET mee):")
        for naam_e, club_e, b_e, n_e in eigen_buiten_elf:
            print(f"    {naam_e:26s}{club_e:17s}begon {b_e}/{n_e} recent, staat nu niet "
                  f"in de vermoedelijke elf")

    basis_h, bank_h, totaal_h = m.opstelling(selectie_huidig)
    m.toon_selectie(basis_h, bank_h, totaal_h, sum(s["prijs"] for s in selectie_huidig),
                    kop="OPSTELLING NU (zonder transfers)")

    geblesseerd = {m.norm(r["speler"]): r.get("blessure", "") for r in prijsrijen if r.get("blessure")}
    eigen_bless = [(n, geblesseerd[m.norm(n)]) for n in selectie_in if m.norm(n) in geblesseerd]
    if eigen_bless:
        print("\nGEBLESSEERD IN JE SELECTIE:")
        for naam, duur in eigen_bless:
            print(f"    {naam} ({duur})")
    # Een dood slot heeft twee heel verschillende oorzaken, en ze onder één kop
    # zetten geeft een misleidende melding. Dit stond hier wel goed in
    # cvhj_model.py en niet in dit bestand, en dit bestand is juist het model
    # dat het advies maakt: op 23 oktober meldde de mail "Zonder recente
    # speeltijd (E=0): Artem Stepanov" over een speler met ruim voldoende
    # recente minuten die simpelweg geblesseerd is. Dat leest als een
    # vormprobleem, terwijl het een blessure is -- precies de verwarring die
    # de afwezigenbron moest wegnemen.
    doodslot = [naam for naam in selectie_in
                if f"__huidig__{m.norm(naam)}" in selectie_ids]
    ontbreekt, eigen_afwezig = [], []
    for naam in doodslot:
        club = m.norm_club(selectie_in[naam][0])
        bron_afw = afwezig.get(f"{m.norm(naam)}|{m.norm(club)}") if afwezig else None
        if bron_afw:
            eigen_afwezig.append((naam, bron_afw["reden"], bron_afw["verwacht_terug"]))
        else:
            ontbreekt.append(naam)
    if ontbreekt:
        print(f"Zonder recente speeltijd (E=0): {', '.join(ontbreekt)}")
    if eigen_afwezig:
        print("\nAFWEZIG IN JE SELECTIE (E=0, de zoeker wil ze er dus uit):")
        for naam, reden, terug in eigen_afwezig:
            staart = f", terug {terug}" if terug else ""
            print(f"    {naam} ({reden}{staart})")
    if bijna_match:
        print("LET OP MOGELIJKE NAAM-BUG IN prijzen.csv (automatisch gerepareerd, "
              "maar controleer de brondata):")
        for naam, gevonden in bijna_match:
            print(f"    '{naam}' (jouw selectie) <-> '{gevonden}' (marktdata, zelfde club)")

    ladder = transferladder(kandidaten, e_multi, selectie_ids, m.BUDGET, a.transfers,
                            m.FORMATIES, reeksen=reeksen, decay=a.decay,
                            aantal_rondes=len(rondes_gebruikt))
    if not ladder:
        sys.exit("Geen toelaatbare oplossing gevonden (budget/formatie/transferregels "
                 "sluiten alles uit) -- controleer selectie.csv en --transfers.")

    print(f"\nWAT LEVERT ELKE TRANSFER OP (gedecayde som over de horizon)")
    for k, _ploeg, score_k, marge in ladder:
        merk = "" if k == 0 else f"   {marge:+.2f} t.o.v. {k - 1}"
        print(f"  {k} transfer(s): {score_k:7.2f}{merk}")

    gebruikt, nieuw, score_horizon, _marge = kies_uit_ladder(ladder, a.transfer_drempel)
    if gebruikt < a.transfers:
        print(f"  -> {gebruikt} van de {a.transfers} transfers gebruikt; de volgende "
              f"levert minder dan de drempel ({a.transfer_drempel:.2f}) op.")
    elif a.transfer_drempel == 0.0:
        mager = [k for k, _p, _s, mrg in ladder[1:] if mrg < 0.5]
        if mager:
            print(f"  -> alle {a.transfers} transfers gebruikt, maar transfer "
                  f"{', '.join(str(k) for k in mager)} levert minder dan 0,5 punt op. "
                  f"Met --transfer-drempel 0.5 zou die vervallen en bewaar je hem.")
    # Vanaf hier betekent a.transfers "daadwerkelijk gebruikt". Dat is wat het
    # advies en de --vergelijk-tak moeten tonen; het oorspronkelijke tegoed
    # gaat apart mee naar besluit.json, zodat je achteraf kunt zien dat er een
    # transfer bewaard is en waarom.
    transfers_beschikbaar = a.transfers
    a.transfers = gebruikt

    nieuw_ids = {p["speler_id"] for p in nieuw}
    uit = [op_speler_id[sid] for sid in selectie_ids - nieuw_ids]
    inn = [p for p in nieuw if p["speler_id"] not in selectie_ids]

    # Voor het ADVIES gebruiken we, net als cvhj_model.py, de ronde-0-E van de
    # NIEUWE 15 -- niet de gedecayde horizon-som. Die som bepaalt WELKE
    # transfer wint, maar "verwacht"/"winst" in de mail betekenen overal
    # "punten voor de eerstvolgende ronde"; die betekenis blijft zo intact.
    basis_n, bank_n, totaal_n = m.opstelling(nieuw)
    winst = totaal_n - totaal_h
    t = collections.Counter(x["pos"] for x in nieuw)
    formatie = m.FORMATIES.get((t["V"], t["M"], t["A"]), "?")

    print(f"\nMULTI-RONDE ADVIES (horizon {len(rondes_gebruikt)}, decay {a.decay}, "
          f"{a.transfers} transfer(s))")
    # Beide kanten via waardeer_horizon(), dus met dezelfde bankkorting per
    # ronde. Hier stond eerder som_horizon() voor het huidige team -- zonder
    # bankkorting -- naast de MILP-score MET bankkorting. Twee getallen op een
    # regel, in verschillende eenheden, met "huidig team" ernaast alsof het
    # een eerlijke vergelijking was. Het huidige team zag er zo beter uit dan
    # het was.
    score_horizon_huidig = waardeer_horizon(m, reeksen, a.decay, selectie_huidig,
                                            len(rondes_gebruikt))
    print(f"  ronde {a.ronde}: verwacht {totaal_n:.1f} punten  ({formatie})  winst {winst:+.1f}")
    print(f"  gedecayde som over de horizon: {score_horizon:.2f}  (huidig team: {score_horizon_huidig:.2f})")
    if not uit:
        print("  geen transfer nodig -- de huidige selectie is al optimaal binnen de horizon.")
    for x in uit:
        print(f"    UIT  {x['speler']:26s}{x['club']:17s}EUR {x['prijs']:.2f}  E {x['E']:5.2f}")
    # Bij een speler die je GAAT KOPEN telt zijn speelhistorie niet als drempel:
    # dat hij nu niet in de vermoedelijke elf staat, wil je weten of hij vorige
    # maand veel begon of niet. Vandaar de drempels op 0.
    koop_buiten = {t[0] for t in m.niet_in_vermoedelijke_elf(
        inn, elf, min_duels=0, min_basisdeel=0.0)}
    for x in inn:
        e_m = e_multi.get(x["speler_id"], 0.0)
        vlag = "  << niet in de vermoedelijke elf" if x["speler"] in koop_buiten else ""
        print(f"    IN   {x['speler']:26s}{x['club']:17s}EUR {x['prijs']:.2f}  "
              f"E {x['E']:5.2f}  E(horizon) {e_m:5.2f}{vlag}")
    if winst < 1.0 and uit:
        print("  LET OP: winst < 1,0 punt -- dat is binnen de ruis van het model; "
              "niets doen is hier even verdedigbaar.")

    # DE OPSTELLING WAAR JE NAAR HANDELT. Hierboven stond alleen de opstelling
    # van de ploeg VOOR de transfers, en die bleef als enige in beeld -- met de
    # spelers erin die het advies een paar regels hoger net had verkocht. De
    # ploeg erna werd al volledig opgesteld (basis_n/bank_n, een paar regels
    # hoger), maar daarvan werd alleen `totaal_n` geprint: het goede antwoord
    # werd berekend en weggegooid. Dat de kopregel 3-4-3 meldde terwijl de
    # getoonde rijen 4-3-3 waren, was daar het zichtbare gevolg van.
    # Alleen als er daadwerkelijk iets wisselt: zonder transfers zou dit blok
    # letterlijk hetzelfde zijn als "OPSTELLING NU" hierboven, onder een kop
    # die transfers belooft die er niet zijn.
    if uit or inn:
        m.toon_selectie(basis_n, bank_n, totaal_n, sum(s["prijs"] for s in nieuw),
                        kop="OPSTELLING NA DE GEADVISEERDE TRANSFERS (dit opstellen)")

    if a.vergelijk:
        print(f"\nTER VERGELIJKING: cvhj_model.py's brute-force zoeker (ronde {a.ronde} alleen)")
        programma_0, inhaal_0 = per_ronde[a.ronde]
        pool_0 = m.bouw_pool(prijsrijen, spelerrijen, aanval, verdediging, thuisvoordeel,
                             programma_0, inhaal_0, laatste_ronde=a.ronde - 1,
                             venster=a.venster, min_minuten=a.min_minuten, fbref=fbref,
                             afwezig=afwezig, peildatum=ronde_datum.get(a.ronde))   # zelfde uitsluiting, anders vergelijk je twee pools
        selectie_0 = []
        for naam, (club, pos, prijs) in selectie_in.items():
            x, _ = m.koppel_speler(naam, club, pool_0)   # zelfde koppeling als hierboven
            selectie_0.append(x or {"speler": naam, "club": club, "pos": pos, "prijs": prijs, "E": 0.0})
        for score_bf, uit_bf, in_bf, _ in m.beste_transfers(selectie_0, pool_0, a.transfers, top=1):
            print(f"  eenronde-optimum: verwacht {score_bf:.2f} (ronde {a.ronde} alleen, geen decay)")
            for x in uit_bf:
                print(f"    UIT  {x['speler']:26s}{x['club']:17s}E {x['E']:5.2f}")
            for x in in_bf:
                print(f"    IN   {x['speler']:26s}{x['club']:17s}E {x['E']:5.2f}")
            zelfde = {x["speler"] for x in in_bf} == {x["speler"] for x in inn}
            print(f"  {'ZELFDE' if zelfde else 'AFWIJKEND'} advies t.o.v. het multi-ronde-advies hierboven.")
            if not zelfde:
                print("  Dat is het hele punt van dit script: het eenronde-advies kijkt niet "
                      "verder dan komend weekend, het multi-ronde-advies wel.")

    if a.json:
        besluit = {
            "ronde": a.ronde,
            "model": "multi_periode",
            "bron_programma": "bestand",
            "bron_selectie": "bestand",
            "bron_afwezigen": {"status": bron_afwezigen, "opgehaald": afw_opgehaald,
                               "aantal": len({v["speler"] for v in afwezig.values()}) if afwezig else 0},
            "bron_opstellingen": {"status": bron_opstellingen, "opgehaald": opst_opgehaald,
                                  "clubs": len(elf) if elf else 0},
            "buiten_vermoedelijke_elf": [{"speler": n_e, "club": c_e, "basis": b_e, "duels": d_e}
                                         for n_e, c_e, b_e, d_e in eigen_buiten_elf],
            "afwezig_in_selectie": [{"speler": n_a, "reden": r_a, "terug": t_a}
                                    for n_a, r_a, t_a in eigen_afwezig],
            "stats_bron": {**m.stats_herkomst(pad_xg), "soort": stats_soort,
                           "spelers": len(fbref) if fbref else 0},
            "gegenereerd": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
            "transfers_toegestaan": a.transfers,
            "transfers_beschikbaar": transfers_beschikbaar,
            "transfer_drempel": a.transfer_drempel,
            "transferladder": [{"transfers": k, "score": round(s, 3),
                                "marginale_winst": round(mrg, 3)}
                               for k, _p, s, mrg in ladder],
            "periode": periode,
            "periodestart": is_start,
            "ronden_tot_volgende_periode": tot_volgende,
            "huidig": {
                "verwacht": round(totaal_h, 2),
                "kosten": round(sum(x["prijs"] for x in selectie_huidig), 2),
                "basis": [{"speler": x["speler"], "club": x["club"], "pos": x["pos"],
                           "E": round(x["E"], 3)} for x in basis_h],
                "bank": [{"speler": x["speler"], "club": x["club"], "pos": x["pos"],
                          "E": round(x["E"], 3)} for x in bank_h]},
            "zonder_speeltijd": ontbreekt,
            "bijna_match": [{"selectie": naam, "marktdata": gevonden} for naam, gevonden in bijna_match],
            "geblesseerd_in_selectie": [{"speler": n, "duur": d} for n, d in eigen_bless],
            "programma": [{"thuis": h, "uit": u} for h, u in per_ronde[a.ronde][0]],
            "inhaal": sorted(per_ronde[a.ronde][1]),
            "pool_grootte": len(metadata),
            "ronde_gedekt": ronde_gedekt,
            "advies": {
                "verwacht": round(totaal_n, 2),
                "winst": round(winst, 2),
                "formatie": formatie,
                "uit": [{"speler": x["speler"], "club": x["club"], "pos": x["pos"],
                         "prijs": x["prijs"], "E": round(x["E"], 3)} for x in uit],
                "in": [{"speler": x["speler"], "club": x["club"], "pos": x["pos"],
                        "prijs": x["prijs"], "E": round(x["E"], 3)} for x in inn],
                # basis/bank NA de transfers -- dezelfde ploeg waar "verwacht"
                # en "formatie" hierboven op gebaseerd zijn. Zonder deze twee
                # kende besluit.json alleen de opstelling onder "huidig", van
                # vóór de transfers, en kon notify.py's mail dus een advies
                # tonen zonder de opstelling die erbij hoort.
                "basis": [{"speler": x["speler"], "club": x["club"], "pos": x["pos"],
                           "E": round(x["E"], 3)} for x in basis_n],
                "bank": [{"speler": x["speler"], "club": x["club"], "pos": x["pos"],
                          "E": round(x["E"], 3)} for x in bank_n],
            } if uit or inn else None,
            # Extra t.o.v. cvhj_model.py's besluit.json -- notify.py negeert
            # onbekende velden, dus dit is achterwaarts compatibel.
            "multi_ronde": True,
            "horizon": len(rondes_gebruikt),
            "horizon_rondes": rondes_gebruikt,
            "decay": a.decay,
            "verwacht_horizon": round(score_horizon, 2)}
        Path(a.json).write_text(
            __import__("json").dumps(besluit, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nbesluit -> {a.json}")


if __name__ == "__main__":
    main()
