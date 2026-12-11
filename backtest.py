#!/usr/bin/env python3
"""
Backtest: voorspel ronde r met UITSLUITEND data uit ronden < r, vergelijk met
wat er werkelijk gebeurde.

Zonder dit heeft geen enkele modelwijziging een meetbaar effect -- je weet
alleen dat de uitvoer anders is, niet of hij beter is. Met dit script wordt
elke wijziging aan cvhj_model.py (krimpconstanten, assists, kaarten, meertraps)
een voor/na-vergelijking op dezelfde ronden.

Waarheid: waar punten_historie.csv de ronde dekt, de ECHTE CVHJ-punten per
speler (zie lees_app_punten()), inclusief wie niet speelde. Alleen voor de
overige ronden geldt nog de beperking hieronder.

Belangrijke beperking, vooraf: de "werkelijke punten" die dit script daar gebruikt
zijn een RECONSTRUCTIE uit clubs.csv en spelers.csv --
    ploegpunten + clean_sheet_bonus(positie) + goals * doelpuntwaarde(positie)
Dat mist precies dezelfde termen die het model zelf nog niet kent: assists,
kaarten, keeper-reddingen. Dit is dus geen vergelijking met je echte CVHJ-score
per speler, maar wel een eerlijke (appels-met-appels) toets van het deel dat
het model NU probeert te voorspellen. Zodra assists/kaarten in het model
komen, moet ook deze reconstructie worden uitgebreid, anders meet je jezelf
voorbij een doel dat intussen is verschoven.

Gebruik:
    python backtest.py                              # alle mogelijke ronden
    python backtest.py --vanaf 3 --tot 4
    python backtest.py --venster 3                  # kortere vormperiode
    python backtest.py --per-speler uit.csv          # ruwe voorspelling/werkelijkheid

Metrieken per ronde en totaal:
    RMSE, MAE          -- puntafwijking per speler
    Spearman-rho        -- rangcorrelatie (voor de opstellingskeuze belangrijker
                            dan de absolute foutmarge)
    dekking             -- hoeveel spelers kregen een voorspelling (E>0 in pool)
"""
import argparse
import collections
import csv
import importlib.util
import math
import unicodedata
import sys
from pathlib import Path

HIER = Path(__file__).parent


def laad_model():
    spec = importlib.util.spec_from_file_location("cvhj_model", HIER / "cvhj_model.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def werkelijke_punten(spelerrijen, ronde, m, clubrijen=None):
    """{speler_id: (punten, club, positie_kort)} voor de daadwerkelijk GESPEELDE
    ronde, gereconstrueerd uit dezelfde termen die het model kent.

    `spelers.csv` bevat geen positie -- die komt uit prijzen.csv. Omdat we hier
    alleen spelers scoren die ook in de pool zaten, wordt de positie in
    `evalueer_ronde` bijgeplakt vanuit de voorspelling zelf.

    TWEE KOLOMFORMATEN. Het bestand dat op 26-10-2026 in de repo stond heeft
    `status`, `tegenstander`, `thuis_uit` en `afwezig_reden`; SPELER_COLS in
    scrape_eredivisie.py heeft die niet meer en voegt positie, duels, assists,
    geel, rood, reddingen en venster toe. De eerstvolgende scrape met een
    gespeelde ronde ertussen migreert het bestand. Twee gevolgen, en geen van
    beide meldt zichzelf:

      status ontbreekt dan. Dit las r["status"] rechtstreeks en zou een
      KeyError geven. cvhj_model.py kreeg daar in oktober rijstatus() voor,
      met "dat verschil was een stille tijdbom" erbij -- backtest.py heeft die
      harding nooit gekregen. Nu via .get(), met dezelfde afleiding: zonder
      kolom is een rij met minuten geen afwezige.

      ploegpunten wordt LEEG. ronde_uit_verschil() zet dat veld bewust op "",
      want een verschil tussen twee seizoensmomentopnamen kent geen
      wedstrijduitslag. Dat werd hier `int("" or 0)` = 0, en daarmee verloor
      de gereconstrueerde waarheid stilzwijgend haar grootste term: winst
      levert 3 punten en een gelijkspel 1, voor elke speler die meedeed. Als
      clubrijen is meegegeven, wordt het alsnog uit clubs.csv gehaald -- daar
      staat het per ronde en club, en dat is dezelfde bron die de scraper
      vroeger gebruikte om deze kolom te vullen.
    """
    ploeg = {}
    for r in (clubrijen or []):
        try:
            ploeg[(str(r["ronde"]), m.norm_club(r["club"]))] = int(r["ploegpunten"] or 0)
        except (KeyError, TypeError, ValueError):
            continue

    uit = {}
    for r in spelerrijen:
        if r["ronde"] != str(ronde):
            continue
        # Zonder status-kolom is "afwezig" niet vast te stellen uit het veld.
        # Een rij zonder minuten EN zonder duels is er dan geen bewijs van --
        # die valt verderop toch af op minuten == 0.
        if (r.get("status") or "") == "afwezig":
            continue
        sid = r.get("speler_id") or m.norm(r["speler"])
        cs = 1 if r.get("clean_sheet") in ("1", 1, "True", True) else 0
        club = m.norm_club(r["club"])
        pp = r.get("ploegpunten")
        if pp in (None, ""):
            pp = ploeg.get((str(ronde), club), 0)
        # LEEG IS NIET NUL. Ronde 1 t/m 9 heeft assists, geel, rood en reddingen
        # als LEGE velden (geverifieerd 2026-11-09: 418-458 lege velden per ronde,
        # geen enkele "0"); vanaf ronde 10 staat er "0" of een echt aantal. Leeg
        # betekent 'niet gemeten' en dat is iets anders dan 'nul gebeurd'. De vlag
        # `volledig` zegt of deze rij volledig volgens de spelregels te scoren is.
        def _getal(v):
            try:
                return int(float(v))
            except (TypeError, ValueError):
                return 0
        volledig = all((r.get(c) or "").strip() != ""
                       for c in ("assists", "geel", "rood", "reddingen"))
        uit[sid] = {
            "speler": r["speler"], "club": club,
            "ploegpunten": int(pp or 0),
            "clean_sheet": cs, "goals": int(r["goals"] or 0),
            "minuten": int(r["minuten"] or 0),
            "assists": _getal(r.get("assists")),
            "geel": _getal(r.get("geel")),
            "rood": _getal(r.get("rood")),
            "reddingen": _getal(r.get("reddingen")),
            "volledig": volledig,
        }
    return uit


def punten_met_positie(w, positie_kort, m):
    """Werkelijke CVHJ-punten voor deze speler-ronde, gegeven zijn positie.

    RECONSTRUCTIE, geen meting. spelers.csv heeft ploegpunten, clean sheets en
    doelpunten, maar geen assists, kaarten of keepersreddingen. Hoe groot dat
    gat is, is op 26-10-2026 voor het eerst gemeten tegen 86 speler-ronden met
    echte punten uit eigen_elf.csv:

      exact goed        67 van 86 (78%)
      gemiddelde fout   -0.48   (te laag: gemiste assists)
      RMSE              2.31
      te laag / te hoog 14 / 5  (elke overschatting was een gemiste kaart)

    Dat is geen kleinigheid naast een gerapporteerde model-RMSE van 3.42: als
    de twee fouten onafhankelijk zijn, komt 46% van de gemeten variantie uit de
    meetlat en niet uit het model. Gebruik daarom echte_punten() waar die
    bestaan -- zie lees_echte_punten().
    """
    lang = {"K": "Goalkeeper", "V": "Defender", "M": "Midfielder", "A": "Forward"}[positie_kort]
    p = w["ploegpunten"]
    p += w["clean_sheet"] * m.CLEANSHEET[positie_kort]
    p += w["goals"] * m.GOALWAARDE[lang]
    # Assists, kaarten en reddingen ALLEEN waar ze gemeten zijn (vanaf ronde 10).
    # Waarden volgens de spelregels, zie CVHJ_modelverantwoording.md r.101:
    # assist 5/4/3/2 naar positie, geel -3, rood -8, 1 punt per 5 reddingen.
    # De reddingen gaan met VLOERDELING: de spelregel geeft een heel punt per
    # vijf reddingen, dus drie reddingen leveren nul op, geen 0,6. Blijkt dat
    # CVHJ toch naar rato uitkeert, dan is `//` hier `/`.
    if w.get("volledig"):
        p += w["assists"] * m.ASSISTWAARDE[lang]
        p += w["geel"] * m.KAART_GEEL_PUNTEN
        p += w["rood"] * m.KAART_ROOD_PUNTEN
        p += w["reddingen"] // m.REDDINGEN_PER_PUNT
    return p


APP_PAD = "punten_historie.csv"
# Een momentopname die stil is blijven staan, herken je aan een verschil dat
# veel kleiner is dan normaal: de week erna zitten dan twee ronden in één
# verschil. Gemeten op 11-12-2026: ronde 6 (som 182) en ronde 10 (som 95)
# tegen een mediaan van ruim 600. Beide en hun opvolger vallen dan af.
STIL_DREMPEL = 0.4
_APP_CACHE = {}


def lees_app_punten(pad=APP_PAD):
    """{ronde: {speler_id: punten}} uit de 'behaald'-momentopnamen, of {}.

    DIT IS DE ECHTE MEETLAT, op één term na. punten_historie.csv bevat per
    speler het seizoenstotaal aan CVHJ-punten zoals pouletips het toont, één
    opname per week. Opname N min opname N-1 is ronde N-1 (nagelopen tegen de
    app: Mijnans 11 en Brandt 14 in ronde 15, Fonville 6, Trenskow 5).

    Wat erin ontbreekt: de reddingspunten van keepers. Pouletips rekent die
    niet mee in 'behaald', de app wel (Kovár ronde 15: app 4 = winst 3 +
    reddingen 1, historie +3; ronde 14: app 10, historie +8). Die worden in
    evalueer_ronde() weer opgeteld uit de reddingen in spelers.csv.

    Een ronde waarvan de opname stil bleef staan, valt eruit samen met de
    ronde erna (die bevat er dan twee). Liever een ronde minder dan een ronde
    met de punten van een andere erin.
    """
    pad = Path(pad)
    if not pad.is_absolute():
        pad = HIER / pad
    if not pad.exists():
        return {}
    sleutel = (str(pad), pad.stat().st_mtime)
    if sleutel in _APP_CACHE:
        return _APP_CACHE[sleutel]
    opname = collections.defaultdict(dict)
    with pad.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                opname[int(r["ronde"])][r["speler_id"]] = float(r["behaald"])
            except (KeyError, TypeError, ValueError):
                continue
    verschil = {}
    for n in sorted(opname):
        if n - 1 not in opname:
            continue
        vorig, nu = opname[n - 1], opname[n]
        verschil[n - 1] = {sid: nu[sid] - vorig[sid] for sid in nu if sid in vorig}
    sommen = sorted(sum(v.values()) for v in verschil.values())
    uit = {}
    if sommen:
        mediaan = sommen[len(sommen) // 2]
        stil = {r for r, v in verschil.items() if sum(v.values()) < STIL_DREMPEL * mediaan}
        uit = {r: v for r, v in verschil.items() if r not in stil and r - 1 not in stil}
    _APP_CACHE[sleutel] = uit
    return uit


def lees_echte_punten(pad="eigen_elf.csv"):
    """{(ronde, genormaliseerde naam): punten} uit eigen_elf.csv, of {}.

    Handmatig bijgehouden: Thomas leest ze wekelijks van de CVHJ-app af. Het
    zijn de ENIGE echte CVHJ-punten die dit project heeft -- alles wat uit
    spelers.csv komt is een reconstructie zonder assists, kaarten en
    reddingen.

    Alleen zijn BASISELF: rijen met plek "bank" worden overgeslagen. Dat is
    geen netheid maar noodzaak. Een bankspeler die invalt voor een
    basisspeler die niet speelde, telt vol mee; een bankspeler die er niet in
    komt, telt voor de helft. De app toont in beide gevallen de BIJDRAGE, niet
    de punten van de speler zelf -- dus bij een ongebruikte bankspeler is het
    getoonde getal de helft van wat hij werkelijk scoorde.
    [vastgesteld 27-11-2026 op ronde 12: elf die speelde 21, bank 0+1+5+6,
    samen precies de 33 die de app toont]

    Welke van de twee het is, valt niet uit het scherm af te lezen: dat hangt
    af van hoeveel basisspelers niet speelden en welke formatie geldig blijft.
    Een gehalveerd getal als spelerspunten invoeren is een FOUTE waarneming,
    en de meting waar dit bestand voor bestaat heeft er maar een paar nodig om
    te kantelen. Liever veertien waarnemingen minder dan veertien die mogelijk
    de helft te laag zijn.

    Dat maakt het een VERTEKENDE steekproef (spelers die het model hoog had
    staan), en daarom rapporteert evalueer_ronde() apart hoeveel rijen echt
    zijn en wat de maten los over die rijen doen. Een gemengde meetlat die je
    niet uit elkaar kunt halen, is geen verbetering.

    Ontbreekt het bestand, dan levert dit {} en draait backtest.py exact als
    voorheen.

    De sleutel is de ACHTERNAAM, kleingeschreven en zonder accenten. Dat is
    grof, maar eigen_elf.csv bevat alleen achternamen zoals de app ze toont,
    en binnen elf spelers per ronde is een botsing onwaarschijnlijk. Botst het
    toch, dan wint de reconstructie: zie evalueer_ronde().
    """
    bestand = Path(pad)
    if not bestand.exists():
        return {}
    uit, dubbel = {}, set()
    with bestand.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if not (r.get("punten") or "").strip():
                continue          # niet gespeeld of geen wedstrijd: geen waarneming
            if (r.get("plek") or "").strip().lower() == "bank":
                continue          # bijdrage, mogelijk gehalveerd -- zie hierboven
            try:
                sleutel = (int(r["ronde"]), achternaam(r["speler"]))
                waarde = float(r["punten"])
            except (KeyError, TypeError, ValueError):
                continue
            if sleutel in uit and uit[sleutel] != waarde:
                dubbel.add(sleutel)
            uit[sleutel] = waarde
    for s in dubbel:
        uit.pop(s, None)          # tegenstrijdig: liever geen waarde dan de verkeerde
    return uit


def achternaam(naam):
    """Laatste woord, kleingeschreven, zonder accenten of leestekens."""
    deel = (naam or "").strip().split()
    if not deel:
        return ""
    s = unicodedata.normalize("NFKD", deel[-1]).encode("ascii", "ignore").decode()
    return "".join(ch for ch in s.lower() if ch.isalpha())


def spearman(x, y):
    """Rangcorrelatie zonder scipy: Pearson op de rangnummers."""
    n = len(x)
    if n < 2:
        return None
    def rangen(v):
        volgorde = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[volgorde[j + 1]] == v[volgorde[i]]:
                j += 1
            gem = (i + j) / 2 + 1
            for k in range(i, j + 1):
                r[volgorde[k]] = gem
            i = j + 1
        return r
    rx, ry = rangen(x), rangen(y)
    mx, my = sum(rx) / n, sum(ry) / n
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    sy = math.sqrt(sum((b - my) ** 2 for b in ry))
    return cov / (sx * sy) if sx > 0 and sy > 0 else None


def evalueer_ronde(m, clubrijen, spelerrijen, prijsrijen, ronde, venster, min_minuten,
                   fbref=None, echte_punten=None, app_punten=None):
    """Eén ronde: fit op < ronde, voorspel ronde, vergelijk met werkelijkheid.

    Waar punten_historie.csv de ronde dekt (zie lees_app_punten()), is dat de
    waarheid, voor IEDERE speler in de pool -- ook wie niet speelde en dus 0
    scoorde. Dat hoort erbij: een speler kopen die op de bank blijft is
    precies de fout die het model moet leren vermijden. Alleen waar die
    historie ontbreekt, valt het terug op de reconstructie uit spelers.csv,
    en dan als vanouds zonder niet-spelers. app_punten={} schakelt de
    historie uit."""
    training = [r for r in clubrijen if int(r["ronde"]) < ronde]
    if not training:
        return None

    aanval, verdediging, thuisvoordeel, n_obs = m.schat_clubratings(training)
    if n_obs < 5:
        return None  # te weinig marktdata om iets zinnigs te fitten

    # Programma van de te voorspellen ronde: de WERKELIJKE paringen, uit
    # clubs.csv gehaald (dat weet immers al hoe de ronde liep). Voor de
    # puntenschatting zelf gebruikt bouw_pool alleen clubratings uit de
    # training, dus dit lekt geen toekomstige uitslagen in de voorspelling --
    # het levert alleen de WIE-tegen-WIE, die op de daadwerkelijke deadline
    # ook al bekend is.
    programma = sorted({(m.norm_club(r["club"]), m.norm_club(r["tegenstander"]))
                        for r in clubrijen if int(r["ronde"]) == ronde and r["thuis_uit"] == "thuis"})
    if not programma:
        return None

    # fbref DOORGEVEN. Zonder dit argument meet deze backtest een modelvariant
    # die niemand draait: productie (cvhj_model.py en multi_periode.py) geeft
    # spelerstats.csv wel mee, dus de assist- en kaarttermen zaten wel in het
    # advies en niet in de ijking. KRIMP_SPELER en KRIMP_CLUB werden daardoor
    # gekalibreerd op een ander model dan het model dat je gebruikt.
    #
    # Blijvende beperking, en die blijft staan: de WERKELIJKHEID hiernaast
    # (punten_met_positie) kan assists, kaarten en keepersreddingen niet
    # reconstrueren uit spelers.csv. De voorspelling bevat ze nu wel, de
    # waarheid niet. Dat maakt de RMSE een ondergrens, geen exacte maat --
    # maar het is eerlijker dan twee verschillende modellen vergelijken.
    # PER RONDE SYMMETRISCH. De waarheid kan assists en kaarten pas vanaf ronde
    # 10 scoren (eerder staan die velden leeg). Geeft de voorspelling ze wel mee
    # en de waarheid niet, dan wordt het model afgerekend op termen die de
    # meetlat niet ziet. Daarom: fbref alleen doorgeven voor ronden waarvan de
    # waarheid de volle spelregels kan toepassen. Voor ronde 1 t/m 9 voorspelt
    # en scoort hij dus ZONDER assists en kaarten -- aan beide kanten hetzelfde,
    # en identiek aan wat meting 1 t/m 5 meette.
    werkelijk = werkelijke_punten(spelerrijen, ronde, m, clubrijen)
    ronde_volledig = any(w.get("volledig") for w in werkelijk.values())

    pool = m.bouw_pool(prijsrijen, spelerrijen, aanval, verdediging, thuisvoordeel,
                       programma, {}, laatste_ronde=ronde - 1,
                       venster=venster, min_minuten=min_minuten,
                       fbref=(fbref if ronde_volledig else None))
    if not pool:
        return None

    # Echte CVHJ-punten gaan voor op de reconstructie. Ze bestaan alleen voor
    # Thomas' eigen elf (eigen_elf.csv), dus hooguit elf per ronde; de rest
    # blijft gereconstrueerd. Elke rij draagt daarom een veld `bron`, zodat de
    # twee uit elkaar te houden zijn. Een gemengde meetlat die je niet kunt
    # ontwarren is geen verbetering -- zie de samenvatting onderaan.
    echte = echte_punten if echte_punten is not None else lees_echte_punten()
    app = (app_punten if app_punten is not None else lees_app_punten()).get(ronde)

    voorspeld, echt, rijen = [], [], []
    for p in pool:
        w = werkelijk.get(p["speler_id"])
        if app is not None:
            if p["speler_id"] not in app:
                continue  # niet in de historie (nieuw of vertrokken): geen meting
            wp, bron = app[p["speler_id"]], "app"
            if p["pos"] == "K" and w is not None:
                # 'behaald' mist de reddingspunten; zie lees_app_punten().
                wp += w["reddingen"] // m.REDDINGEN_PER_PUNT
        elif w is None or w["minuten"] == 0:
            continue  # niet gespeeld deze ronde (blessure, bank, transfer) -- geen "fout", geen data
        else:
            gemeten = echte.get((ronde, achternaam(p["speler"])))
            if gemeten is None:
                wp, bron = punten_met_positie(w, p["pos"], m), "reconstructie"
            else:
                wp, bron = gemeten, "gemeten"
        voorspeld.append(p["E"]); echt.append(wp)
        rijen.append({"ronde": ronde, "speler": p["speler"], "club": p["club"], "pos": p["pos"],
                     "voorspeld": round(p["E"], 3), "werkelijk": round(wp, 3),
                     "fout": round(p["E"] - wp, 3), "bron": bron})

    if len(voorspeld) < 5:
        return None

    n = len(voorspeld)
    rmse = math.sqrt(sum((v - e) ** 2 for v, e in zip(voorspeld, echt)) / n)
    mae = sum(abs(v - e) for v, e in zip(voorspeld, echt)) / n
    bias = sum(v - e for v, e in zip(voorspeld, echt)) / n
    rho = spearman(voorspeld, echt)

    # Apart, over alleen de gemeten rijen: dat is het enige getal dat op een
    # ECHTE meetlat rust. Het is een vertekende steekproef (zijn eigen ploeg),
    # dus het hoort naast de hoofdmaat te staan en er niet in te verdwijnen.
    gem_rijen = [r for r in rijen if r["bron"] == "gemeten"]
    rmse_gemeten = (math.sqrt(sum(r["fout"] ** 2 for r in gem_rijen) / len(gem_rijen))
                    if len(gem_rijen) >= 3 else None)

    return {"ronde": ronde, "n": n, "n_pool": len(pool), "n_training_wedstrijden": n_obs,
            "n_gemeten": len(gem_rijen), "rmse_gemeten": rmse_gemeten,
            "rmse": rmse, "mae": mae, "bias": bias, "spearman": rho, "rijen": rijen}


def basislijn(m, spelerrijen, prijsrijen, ronde, venster, min_minuten,
              clubrijen=None):
    """Naïeve vergelijker: 'volgende ronde = gemiddelde van het venster',
    zonder clubratings, zonder programma. Als het model deze niet klopt,
    doet al het Poisson- en ridge-werk niets."""
    recent = {str(r) for r in range(max(1, ronde - venster), ronde)}
    vorm = collections.defaultdict(lambda: {"min": 0, "goals": 0, "duels": 0})
    for r in spelerrijen:
        if r["ronde"] not in recent or (r.get("status") or "") == "afwezig":
            continue
        # Een rij ZONDER MINUTEN is geen gespeelde wedstrijd. Tot de migratie van
        # 26-10-2026 hield de status-kolom die rijen hier buiten; die kolom bestaat
        # sindsdien niet meer, waardoor `(r.get("status") or "") == "afwezig"` nooit
        # meer waar is en afwezigen de noemer van gem_goals gingen verhogen. De
        # naieve voorspelling zakte daardoor stilletjes -- en dat is de REFERENTIE
        # waartegen het model wordt afgemeten. `duels` is per docstring hieronder
        # het aantal GESPEELDE wedstrijden in het venster, dus filteren op minuten.
        minuten = int(r["minuten"] or 0)
        if minuten == 0:
            continue
        v = vorm[r.get("speler_id") or m.norm(r["speler"])]
        v["min"] += minuten; v["goals"] += int(r["goals"] or 0); v["duels"] += 1

    werkelijk = werkelijke_punten(spelerrijen, ronde, m, clubrijen)
    prijs_pos = {r.get("speler_id") or m.norm(r["speler"]): r["positie"] for r in prijsrijen}
    KORT = {"Goalkeeper": "K", "Defender": "V", "Midfielder": "M", "Forward": "A"}

    voorspeld, echt = [], []
    for sid, v in vorm.items():
        if v["min"] < min_minuten or sid not in prijs_pos:
            continue
        w = werkelijk.get(sid)
        if w is None or w["minuten"] == 0:
            continue
        pos = KORT[prijs_pos[sid]]
        # gemiddelde CVHJ-punten per gespeelde wedstrijd in het venster,
        # geschat uit dezelfde drie termen als het echte model
        gem_goals = v["goals"] / v["duels"]
        naief = 1.5 + gem_goals * m.GOALWAARDE[prijs_pos[sid]]  # 1.5 ~ gem. ploegpunten
        voorspeld.append(naief); echt.append(punten_met_positie(w, pos, m))

    if len(voorspeld) < 5:
        return None
    n = len(voorspeld)
    rmse = math.sqrt(sum((v - e) ** 2 for v, e in zip(voorspeld, echt)) / n)
    rho = spearman(voorspeld, echt)
    return {"rmse": rmse, "n": n, "spearman": rho}


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--clubs", default="clubs.csv")
    p.add_argument("--spelers", default="spelers.csv")
    p.add_argument("--prijzen", default="prijzen.csv")
    p.add_argument("--vanaf", type=int, help="eerste te voorspellen ronde (default: vroegst mogelijke)")
    p.add_argument("--tot", type=int, help="laatste te voorspellen ronde (default: laatst bekende)")
    p.add_argument("--venster", type=int, default=6)
    p.add_argument("--min-minuten", type=int, default=60)
    p.add_argument("--per-speler", metavar="BESTAND", help="ruwe voorspelling/werkelijkheid per speler wegschrijven")
    a = p.parse_args()

    m = laad_model()
    clubrijen = m.lees(a.clubs)
    spelerrijen = m.lees(a.spelers)
    prijsrijen = m.lees(a.prijzen)

    max_ronde = max(int(r["ronde"]) for r in clubrijen)
    vanaf = a.vanaf or 2
    tot = a.tot or max_ronde

    print(f"Backtest ronde {vanaf} t/m {tot} (data beschikbaar t/m ronde {max_ronde})\n")
    print(f"{'ronde':>5s}{'n_train':>9s}{'n_pool':>8s}{'n_eval':>8s}"
          f"{'RMSE':>8s}{'MAE':>7s}{'bias':>7s}{'rho':>7s}{'RMSE naief':>12s}{'rho naief':>11s}")

    # Dezelfde statistieken als productie gebruikt; zie evalueer_ronde().
    fbref = m.lees_spelerstats(m.stats_pad("spelerstats.csv"))
    stats_soort = "spelerstats"
    if fbref is None:
        # DEZELFDE TERUGVAL ALS PRODUCTIE (cvhj_model.py en multi_periode.py).
        # spelerstats.csv heeft nooit in de repo bestaan, dus hier stond `fbref`
        # altijd leeg en ijkte deze backtest een modelvariant die niemand draait:
        # KRIMP_SPELER en KRIMP_CLUB zijn daarop gekalibreerd. Zie stats_uit_seizoen().
        fbref = m.stats_uit_seizoen("spelers_seizoen.csv")
        if fbref is not None:
            stats_soort = "seizoen"
    print("spelerstats: " + (f"{len(fbref)} spelers uit {stats_soort}" if fbref else
                             "niet gevonden, en ook geen spelers_seizoen.csv -- de "
                             "ijking meet dan het model ZONDER assists en kaarten, "
                             "terwijl het advies ze wel gebruikt"))

    resultaten, alle_rijen = [], []
    for ronde in range(vanaf, tot + 1):
        r = evalueer_ronde(m, clubrijen, spelerrijen, prijsrijen, ronde, a.venster,
                           a.min_minuten, fbref=fbref)
        b = basislijn(m, spelerrijen, prijsrijen, ronde, a.venster, a.min_minuten,
                      clubrijen)
        if r is None:
            print(f"{ronde:5d}   -- onvoldoende data om te voorspellen of te evalueren --")
            continue
        resultaten.append(r)
        alle_rijen += r["rijen"]
        rho_s = f"{r['spearman']:.3f}" if r["spearman"] is not None else "n.v.t."
        b_rmse = f"{b['rmse']:.2f}" if b else "n.v.t."
        b_rho = f"{b['spearman']:.3f}" if b and b["spearman"] is not None else "n.v.t."
        print(f"{ronde:5d}{r['n_training_wedstrijden']:9d}{r['n_pool']:8d}{r['n']:8d}"
              f"{r['rmse']:8.2f}{r['mae']:7.2f}{r['bias']:+7.2f}{rho_s:>7s}{b_rmse:>12s}{b_rho:>11s}")

    if not resultaten:
        sys.exit("\nGeen enkele ronde kon worden geëvalueerd. Te weinig data of --vanaf/--tot buiten bereik.")

    n_tot = sum(r["n"] for r in resultaten)
    rmse_tot = math.sqrt(sum(r["rmse"] ** 2 * r["n"] for r in resultaten) / n_tot)
    mae_tot = sum(r["mae"] * r["n"] for r in resultaten) / n_tot
    bias_tot = sum(r["bias"] * r["n"] for r in resultaten) / n_tot
    rhos = [r["spearman"] for r in resultaten if r["spearman"] is not None]
    rho_tot = sum(rhos) / len(rhos) if rhos else None

    print(f"\n{'TOTAAL':>5s}{'':9s}{'':8s}{n_tot:8d}{rmse_tot:8.2f}{mae_tot:7.2f}{bias_tot:+7.2f}"
          f"{(f'{rho_tot:.3f}' if rho_tot is not None else 'n.v.t.'):>7s}")

    print(f"\nInterpretatie:")
    print(f"  bias > 0  : model voorspelt structureel te HOOG")
    print(f"  bias < 0  : model voorspelt structureel te LAAG")
    print(f"  rho dicht bij 1 : het model zet spelers in de juiste volgorde,")
    print(f"                    ook als de absolute punten afwijken -- voor de")
    print(f"                    opstellingskeuze is dit belangrijker dan RMSE.")
    # Hoeveel van de waarheid hierboven GEMETEN is, en hoeveel gereconstrueerd.
    # Die twee horen uit elkaar gehouden te worden: de hoofdmaat hierboven is
    # een mengsel, en een mengsel dat je niet kunt ontwarren is geen meting.
    app_n = sum(1 for r in resultaten for x in r["rijen"] if x.get("bron") == "app")
    app_ronden = sorted({r["ronde"] for r in resultaten
                         if any(x.get("bron") == "app" for x in r["rijen"])})
    print(f"\nWAARHEID: {app_n} van {sum(r['n'] for r in resultaten)} rijen komen uit "
          f"punten_historie.csv (echte CVHJ-punten, keepers + reddingspunten),")
    print(f"  in ronde {', '.join(map(str, app_ronden)) or '-'}. Daar tellen ook "
          f"niet-spelers mee (0 punten); de RMSE ligt dus op een andere schaal")
    print(f"  dan in de gereconstrueerde ronden. Vergelijk varianten, geen ronden.")
    gemeten_n = sum(r.get("n_gemeten", 0) for r in resultaten)
    alle_n = sum(r["n"] for r in resultaten)
    if gemeten_n:
        gem_fouten = [x["fout"] for r in resultaten for x in r["rijen"]
                      if x.get("bron") == "gemeten"]
        rec_fouten = [x["fout"] for r in resultaten for x in r["rijen"]
                      if x.get("bron") != "gemeten"]
        def _rmse(v):
            return math.sqrt(sum(x * x for x in v) / len(v)) if v else float("nan")
        print(f"\nWAARHEID: GEMETEN TEGENOVER GERECONSTRUEERD")
        print(f"  {gemeten_n} van {alle_n} rijen ({100*gemeten_n/alle_n:.1f}%) komen uit "
              f"eigen_elf.csv en zijn ECHTE CVHJ-punten.")
        print(f"    RMSE over alleen die rijen        {_rmse(gem_fouten):.2f}")
        print(f"    RMSE over de gereconstrueerde rest {_rmse(rec_fouten):.2f}")
        print(f"  De eerste rust op een echte meetlat maar is een VERTEKENDE steekproef")
        print(f"  (Thomas' eigen ploeg: spelers die het model hoog had staan). De tweede")
        print(f"  mist nog steeds assists, kaarten en reddingen. Vergelijk ze dus niet")
        print(f"  alsof het dezelfde maat is.")
    else:
        print(f"\n  Geen eigen_elf.csv gevonden: alle waarheid hierboven is")
        print(f"  gereconstrueerd uit spelers.csv.")

    print(f"\n  LET OP: waar 'werkelijk' gereconstrueerd is, mist het assists, kaarten")
    print(f"  en keeper-reddingen, want die staan niet in spelers.csv. Gemeten tegen 86")
    print(f"  echte speler-ronden is die reconstructie 78% exact, met een RMSE van 2.31")
    print(f"  en een gemiddelde van -0.48 (te laag door gemiste assists, te hoog door")
    print(f"  gemiste kaarten). Dat is geen kleinigheid naast een model-RMSE rond 3.4:")
    print(f"  bij onafhankelijke fouten komt ~46% van de gemeten variantie uit de")
    print(f"  meetlat. Gebruik dit OM WIJZIGINGEN TE VERGELIJKEN, niet om een RMSE-doel")
    print(f"  op zich na te jagen.")

    if a.per_speler:
        with open(a.per_speler, "w", newline="", encoding="utf-8") as f:
            # De kolommen komen UIT de rijen, niet uit een vaste lijst hier.
            # Toen evalueer_ronde() er het veld `bron` bij kreeg -- dat zegt of
            # de werkelijke punten uit de app komen of uit de reconstructie --
            # liep deze optie vast op "dict contains fields not in fieldnames".
            # Dat bleef onopgemerkt omdat niets in de tests of de workflows
            # --per-speler draait: een vaste lijst op een plek die niemand
            # aanraakt, veroudert stil.
            velden = (list(alle_rijen[0]) if alle_rijen else
                      ["ronde", "speler", "club", "pos", "voorspeld",
                       "werkelijk", "fout", "bron"])
            w = csv.DictWriter(f, fieldnames=velden)
            w.writeheader(); w.writerows(alle_rijen)
        print(f"\nper-speler resultaten -> {a.per_speler}")


if __name__ == "__main__":
    main()
