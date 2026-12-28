#!/usr/bin/env python3
"""
CVHJ-optimalisatiemodel  —  Coach van het Jaar 2026/27
======================================================

Zelfstandig model dat op drie bestanden draait:

  clubs.csv    per club per ronde: uitslag, ploegpunten, clean sheet en de
               marktnoteringen (kans_winst / kans_gelijk / kans_verlies)
  spelers.csv  per speler per ronde: status, minuten, goals
  prijzen.csv  de CVHJ-spelerslijst: team, speler, positie, prijs

De eerste twee komen uit de scraper (pouletips). De derde is de CVHJ-lijst;
exporteer die als CSV met de kolommen team, speler, positie, prijs.

Gebruik
-------
    python cvhj_model.py --ronde 6                 # opstelling + transfers
    python cvhj_model.py --ronde 6 --transfers 1   # alleen de rondewissel
    python cvhj_model.py --ronde 6 --toon-pool 30  # top 30 van de hele markt

Pas SELECTIE, BUDGET, PROGRAMMA en INHAAL onderin aan; de rest is generiek.

Methode in het kort
-------------------
1. Uit de marktnoteringen per wedstrijd wordt met een Poisson-model een
   (lambda_thuis, lambda_uit) teruggerekend.
2. Daaruit worden met ridge-regressie aanval- en verdedigingswaarden per club
   geschat, gekrompen naar een prior uit het vorige seizoen.
3. Per speler wordt de individuele productie per 90 minuten geschat uit de
   waargenomen doelpunten, gekrompen naar een positieprior -- recency-gewogen
   (ROL_DECAY, stap 1+2) zodat een recente rolwijziging (net basisspeler
   geworden, of juist verloren) sneller doorwerkt dan een vlak seizoens-
   gemiddelde zou doen. Optioneel aangevuld met seizoenscijfers (stap 5).
4. Verwachte CVHJ-punten = ploegpunten (kans dat hij meedoet) + clean sheet
   (kans op minstens CLEANSHEET_MINUTEN_DREMPEL minuten) + individuele
   productie (doelpunten/assists/kaarten, geschaald naar VERWACHTE speeltijd
   in plaats van alleen basisplaats-kans -- zie rol_kenmerken()).
5. Optimalisatie kiest de beste elf en de beste transfers binnen de spelregels.

Beperkingen die je moet kennen
------------------------------
- ROL_DECAY en CLEANSHEET_MINUTEN_DREMPEL (stap 1+2) zijn gevalideerd met
  backtest.py op een vroeg-seizoensdataset van maar 3 evalueerbare ronden --
  een reële, maar zwakke, verbetering (RMSE 3.27->3.25, rho 0.44->0.46) die
  met zoveel data nauwelijks gevoelig bleek voor de precieze ROL_DECAY-
  waarde. Draai backtest.py opnieuw zodra er meer ronden data zijn, en
  overweeg dan de waarde bij te stellen.
- CLEANSHEET_MINUTEN_DREMPEL=60 is een AANNAME (de gangbare conventie in
  de meeste fantasy-competities), niet bevestigd bij CVHJ zelf.
- REDDINGEN_PER_TEGENGOAL is op 23-10-2026 gemeten en bijgesteld van 1.6
  naar 2.4; de oude waarde onderschatte elke keeper met ~0.22 punt per
  ronde. Wat daar NIET bij hoort is het eigen reddingstempo van de keeper:
  de spreiding die na herijking overblijft is bij 9 duels niet te
  onderscheiden van Poisson-ruis. Zie de constante zelf.
- Het rapportcijfer uit spelers_seizoen.csv is GEMETEN en bewust NIET
  toegevoegd. Tegen het seizoenstotaal lijkt het sterk (r = +0.71), maar dat
  loopt mee met speelminuten; tegen punten PER RONDE is het +0.34, en na
  correctie voor wat het model al gebruikt (minuten, doelpunten/90,
  assists/90, kaarten) blijft er r = +0.011 over. Het zit er dus al in.
- Assists en kaarten kunnen worden meegewogen via spelerstats.csv
  (scrape_statistieken.py, stap 5) -- optioneel: zonder dat bestand draait dit
  script exact als voorheen. LET OP: dat bestand bevat GEEN expected goals,
  ondanks de historie van de kolomnamen; zie de docstring van
  scrape_statistieken.py. Er is ook geen backtestbron voor assists/kaarten
  (spelers.csv houdt ze niet bij), dus de nauwkeurigheid van dat deel is
  niet gemeten, alleen wiskundig gecontroleerd op het terugvalgedrag.
- Het model optimaliseert één ronde vooruit, niet de hele periode (zie
  multi_periode.py voor een meerdere-ronden-vooruit variant).
- Het maximaliseert de verwachting, niet de kans op een hoge klassering.
"""
from __future__ import annotations

import argparse
import collections
import csv
import datetime
import itertools
import math
import time
import sys
import unicodedata
from pathlib import Path

import numpy as np

# ----------------------------------------------------------------- instellingen
BUDGET = 32.0
GEM_DOELPUNTEN = 1.38          # competitiegemiddelde per ploeg per duel

# De verwachte doelpunten van de bron liggen structureel te laag. Gemeten op
# 27-11-2026 over alle 234 gespeelde clubwedstrijden van ronde 1 t/m 13:
#
#   verwacht voor  1.28   werkelijk 1.95   verhouding 1.53
#   verwacht tegen 1.28   werkelijk 1.95   verhouding 1.53
#
# Dezelfde verhouding bij BEIDE herkomsten -- de 72 duels met xg van de bron
# zelf (1.24 -> 2.01) en de 162 die uit de marktkansen zijn teruggerekend
# (1.30 -> 1.92) -- en in elke afzonderlijke ronde dezelfde richting. Dit
# seizoen scoort simpelweg hoger dan waar die cijfers op geijkt zijn.
#
# WAT DIT RAAKT: alleen de uitkomstkansen en de keepersreddingen. De
# doelpunten- en assisttermen gebruiken lv/gem_lambda, en die verhouding
# blijft gelijk zolang gem_lambda meeschaalt -- vandaar dat de schaal op
# BEIDE plekken moet staan. Een eerdere proef waarin alleen lam() meeschaalde
# blies de aanvallers op (+0.75 bias) en wees precies de verkeerde kant op.
#
# GEMETEN EFFECT op de backtest (ronde 2-13, 2540 speler-ronden):
#   schaal 1.00:  bias +0.13  RMSE 3.47  |  K +1.16  V +0.41  M -0.18  A -0.14
#   schaal 1.25:  bias +0.08  RMSE 3.46  |  K +1.05  V +0.26  M -0.17  A -0.12
#   schaal 1.53:  bias +0.04  RMSE 3.46  |  K +1.04  V +0.15  M -0.16  A -0.12
#
# De verdedigersfout verdwijnt grotendeels; de keepersfout niet, want een
# hogere lt geeft minder clean sheets maar meer reddingspunten, en die twee
# heffen elkaar bijna op.
DOELPUNTSCHAAL = 1.53

# ------------------------------------------------------------------ ijking
# Het model is als voorspeller van een WILLEKEURIGE speler zuiver: over 2540
# speler-ronden (ronde 2 t/m 13) is de bias +0.13, en per ronde ligt hij
# tussen -0.20 en +0.26. Maar de fout loopt systematisch op met de
# verwachting zelf, gemeten op 27-11-2026:
#
#   E 0-2  (n=992) bias -0.49      E 4-5  (n=248) +0.66
#   E 2-3  (n=678)      +0.18      E 6-8  (n= 44) +1.41
#   E 3-4  (n=485)      +0.23      E 8+   (n= 15) +3.58
#
# Het model spreidt te ver uit: de spreiding van E is 1.44 waar de
# werkelijkheid 3.57 is, en juist de uitschieters naar boven zijn te hoog.
# Dat is geen fout in een term maar de winnaarsvloek: een optimalisator kiest
# per definitie de elf hoogste schattingen, en dat zijn de elf waar de
# schattingsfout het meest naar boven uitviel. De elf hoogste rijen van het
# seizoen: verwacht 10.6, geworden 6.6.
#
# NIET EEN ARTEFACT VAN DE RECONSTRUCTIE. Op de 113 rijen met ECHTE
# app-punten is het patroon sterker, niet zwakker: E 5-6 geeft +2.64 en E 6+
# geeft +3.38. De reconstructie mist assists, kaarten en reddingen, dus die
# controle was nodig voor deze ijking te rechtvaardigen.
#
# Kleinste kwadraten over alle 2540 rijen: werkelijk = 0.8154 + 0.6718 x E.
# (Op alleen de echte rijen: 2.05 + 0.36 x E -- sterker, maar n=113 en een
# smaller bereik, dus die dient als controle op het teken, niet als fit.)
#
# WAT DIT WEL EN NIET VERANDERT: een affiene transformatie laat de VOLGORDE
# intact, dus het elftal dat eruit rolt blijft hetzelfde. Wat verandert is de
# hoogte van de verwachting -- en daarmee het verschil tussen nul en een
# transfer, dat met een derde krimpt. Precies dat verschil is waar een besluit
# op rust.
#
# Het constante deel schaalt mee met p_speelt: een speler zonder wedstrijd
# hoort op nul te blijven en niet uit het niets 0.8 punt te krijgen.
IJKING_A = 0.8154
IJKING_B = 0.6718
KRIMP_CLUB = 1.0               # ridge-krimp clubratings naar de prior (vaste voet)
# Plus dit gewicht PER WEDSTRIJD in de fit, zodat de krimp meegroeit met de
# data in plaats van er na een paar ronden onder te verdwijnen. Met een vaste
# 1.0 woog de lopende markt na 16 ronden voor ~91% en de prior van vorig
# seizoen nog voor ~9%; met 0.5 per wedstrijd blijft dat het hele seizoen
# ongeveer 15/85 (zie test_clubkrimp_schaalt_mee_met_wedstrijden).
#
# Gemeten op 21-12-2026 met valideer.py's beslissingsmaat (top15_gevangen,
# ronden 2 t/m 17, stats-venster 4/6/8, met en zonder de odds van de te
# voorspellen ronde zelf in de fit -- dat laatste is wat productie doet):
#
#   vast 1.0 (oud) : 0.229 - 0.249
#   0.5 per wedstr.: 0.258 - 0.260, in alle zes de opzetten hoger
#
# Het plateau loopt van ~n/3 tot ~n; 0.5 ligt in het midden en is niet de
# piek van een enkele opzet. RMSE gaat er 0.003 op achteruit -- daarom vond de
# RMSE-ijking in calibrate.py dit nooit. Op 0 zetten geeft exact het oude model.
KRIMP_CLUB_PER_WEDSTRIJD = 0.5
# 8 en niet meer. Op 27-11-2026 is geprobeerd de krimp op te voeren om de
# overschatting van de hoogst gewaardeerde spelers weg te nemen. Gemeten op de
# maat die telt -- de elf hoogste PER RONDE, want dat is wat de optimalisator
# kiest, n=132 -- pakt dat verkeerd uit:
#
#   KRIMP  8 (nu): bias +0.07 per speler  =  +0.8 per ploeg
#   KRIMP 16     :      -0.38             =  -4.2
#   KRIMP 24     :      -0.58             =  -6.4
#   KRIMP 40     :      -0.74             =  -8.1
#
# Na de ijking hierboven is de selectiefout al weg; meer krimp schiet door en
# maakt het model te pessimistisch over precies de spelers die je opstelt.
# De verleiding om hier toch aan te draaien is groot, want op de elf hoogste
# van het HELE seizoen (n=11, de staart) ziet 8 er met +1.41 slecht uit. Die
# maat rust op elf rijen en zegt niets over een wekelijkse keuze.
KRIMP_SPELER = 8.0             # wedstrijden prior bij de individuele productie
BANK_FACTOR = 0.5              # een niet-ingevallen reserve scoort 50%
INHAAL_FACTOR = 0.85           # inhaalduel telt mee, maar met onzekerheid

# --------------------------------------------------- stap 1+2: rol en speeltijd
# ROL_DECAY: gewicht van een ronde geleden t.o.v. de meest recente ronde in het
# venster (per ronde terug in de tijd, dus 2 ronden terug weegt ROL_DECAY**2).
# Een vlak gemiddelde over `venster` ronden (het oude gedrag, ROL_DECAY=1.0)
# reageert traag op een rolwijziging: een speler die twee weken geleden net
# basisspeler werd, sleept dan nog 4 oude bankronden mee. Met een kleinere
# waarde wegen de laatste 1-2 ronden veel zwaarder, zodat zo'n wijziging
# vrijwel meteen doorwerkt -- zie bouw_pool()/rol_kenmerken() en de README.
ROL_DECAY = 0.65
# Aanname (niet geverifieerd bij CVHJ zelf, wel de gangbare conventie in bijna
# elke fantasy-competitie, waaronder de officiele Premier League-competitie):
# de clean-sheet-bonus telt alleen als de speler minstens dit aantal minuten
# heeft gespeeld. Pas aan als CVHJ een andere grens hanteert.
CLEANSHEET_MINUTEN_DREMPEL = 60

GOALWAARDE = {"Goalkeeper": 12, "Defender": 10, "Midfielder": 8, "Forward": 6}
CLEANSHEET = {"K": 5.0, "V": 3.0, "M": 0.0, "A": 0.0}
PRIOR_P90 = {"Goalkeeper": 0.30, "Defender": 0.85, "Midfielder": 1.25, "Forward": 1.75}
KORT = {"Goalkeeper": "K", "Defender": "V", "Midfielder": "M", "Forward": "A"}
# geldige selectiesamenstellingen (verdedigers, middenvelders, aanvallers);
# de bank telt 1 per linie, dus de samenstelling legt de formatie vast
FORMATIES = {(5, 4, 4): "4-3-3", (4, 5, 4): "3-4-3", (5, 5, 3): "4-4-2",
             (4, 6, 3): "3-5-2", (6, 4, 3): "5-3-2"}

# prior uit seizoen 25/26: doelpunten voor en tegen per duel
PRIOR_AANVAL = {
    "PSV": 2.15, "Ajax": 1.80, "Feyenoord": 1.85, "FC Twente": 1.55, "AZ": 1.70,
    "NEC": 1.45, "FC Utrecht": 1.45, "sc Heerenveen": 1.35, "FC Groningen": 1.25,
    "Go Ahead Eagles": 1.20, "Sparta Rotterdam": 1.20, "Fortuna Sittard": 1.15,
    "PEC Zwolle": 1.15, "Excelsior": 1.05, "Telstar": 1.00, "Willem II": 0.95,
    "ADO Den Haag": 0.95, "SC Cambuur": 0.90}
PRIOR_TEGEN = {
    "PSV": 1.10, "Ajax": 1.20, "Feyenoord": 1.20, "FC Twente": 1.15, "FC Utrecht": 1.25,
    "AZ": 1.20, "NEC": 1.45, "sc Heerenveen": 1.45, "FC Groningen": 1.50,
    "Sparta Rotterdam": 1.45, "Go Ahead Eagles": 1.55, "Fortuna Sittard": 1.60,
    "PEC Zwolle": 1.65, "Excelsior": 1.75, "Telstar": 1.75, "Willem II": 1.85,
    "ADO Den Haag": 1.85, "SC Cambuur": 1.95}

# ---------------------------------------------- stap 5: assists en kaarten
# Assists en kaarten ontbreken in de pouletips-prijzenlijst; een seizoenstempo
# is bovendien een minder ruizige schatter van doelpuntenproductie dan de ruwe
# telling uit een venster van een paar duels. Alle drie komen uit
# spelerstats.csv (scrape_statistieken.py). Ontbreekt dat bestand, of staat een
# speler er niet in, dan telt dit blok voor 0 mee -- zie de commentaren in
# bouw_pool() voor de precieze terugvalgarantie.
ASSISTWAARDE = {"Goalkeeper": 5, "Defender": 4, "Midfielder": 3, "Forward": 2}
KAART_GEEL_PUNTEN = -3.0
KAART_ROOD_PUNTEN = -8.0
XG_GEWICHT = 0.5        # hoeveel een seizoens-90-tal weegt t.o.v. een lokaal 90-tal
KRIMP_ASSIST = 8.0      # prior-gewicht (in 90-tallen) bij de assistschatting
KRIMP_KAART = 20.0      # kaarten zijn zeldzaam; sterker krimpen dan assists

# Impliciete doelpunten-per-90-prior achter PRIOR_P90 (dat staat al in punten).
PRIOR_GOAL_RATE = {pos: PRIOR_P90[pos] / GOALWAARDE[pos] for pos in PRIOR_P90}
PRIOR_ASSIST_RATE = {"Goalkeeper": 0.01, "Defender": 0.08, "Midfielder": 0.20, "Forward": 0.15}
# kaartpriors op de korte positiecode (K/V/M/A): verdedigers en middenvelders
# maken de meeste overtredingen, keepers vrijwel nooit.
PRIOR_GEEL_RATE = {"K": 0.05, "V": 0.22, "M": 0.20, "A": 0.12}
PRIOR_ROOD_RATE = {"K": 0.005, "V": 0.015, "M": 0.012, "A": 0.008}

# ------------------------------------------------- keepersreddingen
# CVHJ geeft 1 punt per 5 reddingen. Dat is een SPELREGEL en staat vast.
REDDINGEN_PER_PUNT = 5

# Hoeveel reddingen een keeper maakt per verwacht tegendoelpunt. Dit is geen
# spelregel maar een SCHATTING, en stond tot 23-10-2026 op 1.6 zonder dat er
# ooit aan gerekend was. Gemeten op spelers_seizoen.csv van 23-10-2026, over
# 20 keepers met minstens 270 minuten -- samen 510 reddingen in 155 hele
# wedstrijden:
#
#   reddingen per 90          3.257
#   verwacht tegen per 90     1.353
#   reddingen per tegengoal   2.408   <- deze constante
#
# Drie manieren om hem te bepalen geven hetzelfde: verhouding van gemiddelden
# 2.408, gemiddelde van verhoudingen 2.412, kleinste kwadraten door de
# oorsprong 2.398. De oude 1.6 leverde 0.433 punt per 90 op waar 0.651 +/-
# 0.041 werd gemeten -- een verschil van 5.3 standaardfouten, dus geen ruis.
# Per keeper per ronde scheelt de herijking ongeveer +0.22 punt.
#
# De schaling met de tegenstander blijft staan: de werkelijke reddingspunten
# hangen samen met het verwachte aantal tegendoelpunten van de club
# (r = +0.68), dus de VORM van de formule was goed en alleen het niveau niet.
#
# WAT ER BEWUST NIET BIJ KOMT: de reddingen van de keeper zelf. Na herijking
# blijft er spreiding over (sd residu 0.136 punt per 90), maar bij 9 duels
# per keeper is de Poisson-ruis op ~29 reddingen al sqrt(29)/9/5 = 0.12. Die
# twee zijn niet te onderscheiden, dus "deze keeper maakt meer reddingen dan
# zijn club verklaart" is met deze hoeveelheid data niet vast te stellen. Voor
# die toets zijn momentopnamen van spelers_seizoen.csv over meer weken nodig
# (er staan er nu twee, 19 en 23 oktober); scrape_statistieken.py legt ze elke
# week vast, dus de data groeit er vanzelf naartoe.
REDDINGEN_PER_TEGENGOAL = 2.4


def norm_club(c: str) -> str:
    return "NEC" if c in ("N.E.C.", "N.E.C") else c


def norm(s: str) -> str:
    tr = str.maketrans({"ø": "o", "æ": "ae", "å": "a", "ð": "d", "þ": "th", "ł": "l"})
    s = (s or "").translate(tr)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return " ".join(s.split()).lower()


def vind_bijna_match(naam, club, pool):
    """Vangnet voor een naam die niet EXACT matcht met de pool, maar er wel
    duidelijk hetzelfde-speler-uitziet: zelfde club, en de genormaliseerde
    naam-woorden van de een zijn een deelverzameling van de ander (bv.
    'gjivai zechiel' zit in 'gjivai zechiel basis').

    Waarom dit nodig is: prijzen.csv's naamkolom hoort schoon te zijn --
    scrape_prijzen.py's splits_status() strript statuswoorden als 'basis'/
    'bank'/'nieuw' uit de brontekst. Maar die stripping is een regex tegen
    een website die Claude niet live kan controleren; een ongeziene
    schrijfwijze (andere hoofdletter, extra woord, ander scheidingsteken)
    kan een keer door de mazen glippen. Zonder dit vangnet krijgt zo'n
    speler dan een 'dood slot' (E=0, want geen match in selectie.csv) EN
    verschijnt hij ALS APARTE MARKTSPELER in de pool (met zijn echte E) --
    en dat levert precies een zinloos "verkoop X, koop X"-advies op, zoals
    Thomas meldde met Gjivai Zechiël op 6 september 2026 (prijzen.csv bevatte
    kennelijk 'Gjivai Zechiel basis' i.p.v. 'Gjivai Zechiel').

    Dit repareert het symptoom (de speler telt weer gewoon als 'in bezit'
    mee, met zijn echte E in plaats van 0), maar is bewust een vangnet en
    geen vervanging voor het schoonhouden van de brondata -- de aanroeper
    hoort dit luid te melden zodat de onderliggende scraper-bug alsnog
    wordt opgemerkt en gefixt, niet stilzwijgend weg te laten vallen.

    Retourneert het pool-item van de dichtstbijzijnde niet-exacte match, of
    None als er geen (eenduidige) kandidaat is.
    """
    woorden = set(norm(naam).split())
    if not woorden:
        return None
    kandidaten = []
    for p in pool:
        if p["club"] != club:
            continue
        pw = set(norm(p["speler"]).split())
        if pw == woorden:
            continue  # exacte match: hoort al gewoon gematcht te zijn, geen "bijna"
        if woorden <= pw or pw <= woorden:
            kandidaten.append(p)
    # Bij meer dan 1 kandidaat is het niet meer eenduidig welke de bedoelde
    # speler is (bv. twee bankspelers met een deels overlappende naam) --
    # dan liever terugvallen op het oude dode-slot-gedrag dan gokken.
    return kandidaten[0] if len(kandidaten) == 1 else None


MIN_MARKT = 400   # zelfde ondergrens als scrape_prijzen.py hanteert bij het schrijven


def controleer_markt(prijsrijen, pool):
    """Waarschuwt als de markt of de pool onwaarschijnlijk klein is.

    `scrape_prijzen.py` weigert een prijzen.csv met minder dan MIN_MARKT
    spelers te SCHRIJVEN. Maar het model controleerde niet wat het LEEST: een
    half bestand dat langs een andere weg in de repo belandt (een afgebroken
    run, een handmatige bewerking, een merge-ongeluk) liet het model gewoon
    doorrekenen op een onvolledige markt -- en dat merk je pas aan de uitslag,
    weken later. Vastgesteld bij de validatie van 12 september 2026: met 50 van
    de 512 spelers kwam er zonder enige melding een advies uit.

    Geen harde stop: het model mag niet weigeren te werken omdat een bron
    tegenvalt. Maar het hoort het wel te zeggen.
    """
    if len(prijsrijen) < MIN_MARKT:
        print(f"LET OP: prijzen.csv bevat maar {len(prijsrijen)} spelers (verwacht "
              f">= {MIN_MARKT}). De markt is onvolledig, dus het advies kan spelers "
              f"missen die je wel had kunnen kopen. Draai scrape_prijzen.py opnieuw.")
    if not pool:
        print("LET OP: geen enkele speler haalt de speeltijddrempel. Er valt zo niets "
              "te optimaliseren -- controleer of spelers.csv en de opgegeven ronde "
              "bij elkaar passen.")


def koppel_speler(naam, club, pool):
    """DE manier waarop een speler uit selectie.csv aan de pool gekoppeld wordt.

    Retourneert (pool-item of None, of het een bijna-match was).

    Waarom dit een eigen functie is, en niet vier keer los: deze koppeling
    gebeurde op vier plekken -- cvhj_model.main(), multi_periode's
    koppel_selectie(), de brute-force-tak in test_multi_periode.py, en het
    --vergelijk-blok van multi_periode.py. Toen vind_bijna_match() werd
    toegevoegd, kreeg maar de helft daarvan die stap. Gevolg: bij een
    vervuilde naam in prijzen.csv koppelde de MILP-tak de speler wél en de
    brute-force-tak niet, kwamen ze op verschillende scores uit, en sloeg
    test_multi_periode.py terecht alarm (17 september 2026, live).

    De test had gelijk: twee zoekers die dezelfde vraag anders beantwoorden
    IS een fout. Alleen zat de fout niet in de zoekers maar in de koppeling
    ervoor. Eén implementatie kan niet meer uit elkaar lopen.
    """
    sleutel = norm(naam)
    exact = next((p for p in pool
                  if norm(p["speler"]) == sleutel and p["club"] == club), None)
    if exact:
        return exact, False
    bijna = vind_bijna_match(naam, club, pool)
    return (bijna, True) if bijna else (None, False)


# ------------------------------------------------------------- wedstrijdmodel
def uitkomstkansen(lam_v: float, lam_t: float, K: int = 10):
    """(winst, gelijk, clean sheet) uit twee Poisson-verwachtingen."""
    pv = [math.exp(-lam_v) * lam_v ** i / math.factorial(i) for i in range(K)]
    pt = [math.exp(-lam_t) * lam_t ** j / math.factorial(j) for j in range(K)]
    winst = sum(pv[i] * pt[j] for i in range(K) for j in range(K) if i > j)
    gelijk = sum(pv[i] * pt[i] for i in range(K))
    return winst, gelijk, math.exp(-lam_t)


# Het raster van kandidaat-lambdas is bij elke aanroep hetzelfde; alleen het
# doelwit verschuift. Eenmalig voorrekenen scheelt een factor ~1300 en levert
# exact dezelfde argmin als de oorspronkelijke dubbele lus.
_GRID = np.array([x / 40 for x in range(8, 180)])
_K = np.arange(10)
_FACT = np.array([math.factorial(k) for k in range(10)], dtype=float)
_PMF = np.exp(-_GRID)[:, None] * (_GRID[:, None] ** _K[None, :]) / _FACT[None, :]
_WIN = _PMF @ (_K[:, None] > _K[None, :]).astype(float) @ _PMF.T
_GELIJK = np.einsum("ai,bi->ab", _PMF, _PMF)


def lambdas_uit_kansen(p_winst: float, p_gelijk: float):
    """Zoek de (lambda_thuis, lambda_uit) die de marktkansen reproduceren."""
    fout = (_WIN - p_winst) ** 2 + (_GELIJK - p_gelijk) ** 2
    lh, la = divmod(int(np.argmin(fout)), len(_GRID))
    return float(_GRID[lh]), float(_GRID[la])


def lambdas_uit_rij(r):
    """(lambda_thuis, lambda_uit, herkomst) voor een thuisrij uit clubs.csv.

    De bron publiceert op de wedstrijdpagina zelf verwachte goals per ploeg.
    Stonden die er, dan werden ze genegeerd en werd hetzelfde getal uit de
    marktkansen teruggerekend met lambdas_uit_kansen(). Dat is een omweg langs
    een Poisson-aanname om uit te komen bij een getal dat er al staat.

    Dat de twee hetzelfde meten, is nagegaan voordat ze gemengd werden. Over
    de 9 duels van ronde 10 waar beide bestonden (22 okt. 2026):

        xg_voor  - lambda_thuis:  gemiddeld +0,058, sd 0,056, uiterste +0,14
        xg_tegen - lambda_uit:    gemiddeld +0,057, sd 0,058, uiterste +0,16

    Dezelfde schaal dus, met de bron consequent ~0,06 goal (3 a 4%) hoger.
    Die richting is in beide kolommen gelijk, wat past bij de omweg zelf:
    lambdas_uit_kansen() legt alleen winst- en gelijkspelkans vast en kan
    daarom op een paar lambdas uitkomen dat die kansen reproduceert met iets
    minder doelpunten in totaal.

    De ondergrens is een crashbeveiliging en geen modelkeuze: schat_clubratings()
    neemt log(lambda / GEM_DOELPUNTEN), en een 0 of een lege string die als 0
    binnenkomt laat de hele run omvallen met een domeinfout. Een waarde die
    geen lambda kan zijn, valt daarom terug op de marktkansen in plaats van de
    run mee te nemen.

    Een rij MET xG maar ZONDER marktkansen wordt door de aanroeper nog steeds
    overgeslagen. Dat zou nu extra waarnemingen opleveren, maar het verandert
    welke rijen in de regressie komen, en daarvan kan ik het effect vandaag
    niet nagaan -- op 22 okt. hadden alle 18 xG-rijen ook marktkansen, dus het
    zou een onbeproefde wijziging zijn zonder zichtbaar gevolg.
    """
    try:
        xv, xt = float(r.get("xg_voor") or 0), float(r.get("xg_tegen") or 0)
    except (TypeError, ValueError):
        xv = xt = 0.0
    if 0.05 < xv < 8 and 0.05 < xt < 8:
        return xv, xt, "xg"
    lh, la = lambdas_uit_kansen(int(r["kans_winst"]) / 100, int(r["kans_gelijk"]) / 100)
    return lh, la, "kansen"


def schat_clubratings(clubrijen):
    """Ridge-regressie op log-schaal, gekrompen naar de prior van vorig seizoen."""
    waarnemingen, gezien = [], set()
    herkomst = collections.Counter()
    for r in clubrijen:
        sleutel = (r["ronde"], r["club"])
        if sleutel in gezien or r["thuis_uit"] != "thuis" or not r.get("kans_winst"):
            continue
        gezien.add(sleutel)
        lh, la, bron = lambdas_uit_rij(r)
        herkomst[bron] += 1
        waarnemingen.append((norm_club(r["club"]), norm_club(r["tegenstander"]), lh, la))
    if herkomst["xg"]:
        print(f"  verwachte goals: {herkomst['xg']} duels uit de bron zelf, "
              f"{herkomst['kansen']} teruggerekend uit de marktkansen")

    clubs = sorted({c for h, a, _, _ in waarnemingen for c in (h, a)})
    ix = {c: i for i, c in enumerate(clubs)}
    n = len(clubs)
    A, y = [], []
    for h, a, lh, la in waarnemingen:
        rij = [0.0] * (2 * n + 1); rij[ix[h]] = 1; rij[n + ix[a]] = -1; rij[-1] = 1
        A.append(rij); y.append(math.log(lh / GEM_DOELPUNTEN))
        rij = [0.0] * (2 * n + 1); rij[ix[a]] = 1; rij[n + ix[h]] = -1
        A.append(rij); y.append(math.log(la / GEM_DOELPUNTEN))
    A, y = np.array(A), np.array(y)

    mu = np.array(
        [math.log(PRIOR_AANVAL.get(c, 1.2) / GEM_DOELPUNTEN) for c in clubs]
        + [math.log(GEM_DOELPUNTEN / PRIOR_TEGEN.get(c, 1.5)) for c in clubs]
        + [math.log(1.14)])
    # Krimp die meeschaalt met het aantal wedstrijden: zie KRIMP_CLUB_PER_WEDSTRIJD.
    # Het thuisvoordeel (laatste parameter) houdt zijn vaste prior van 4.0.
    P = np.eye(2 * n + 1) * (KRIMP_CLUB + KRIMP_CLUB_PER_WEDSTRIJD * len(waarnemingen))
    P[-1, -1] = 4.0
    sol = np.linalg.solve(A.T @ A + P, A.T @ y + P @ mu)
    aanval = {c: sol[ix[c]] for c in clubs}
    verdediging = {c: sol[n + ix[c]] for c in clubs}
    return aanval, verdediging, sol[-1], len(waarnemingen)


# ------------------------------------------------------------------ spelerspool
def rol_kenmerken(rijen, decay):
    """Recency-gewogen rol-/speeltijdkenmerken uit een lijst
    (ronde_offset, minuten, goals, status) -- offset 0 is de meest recente
    ronde in het venster. Vervangt het oude vlakke gemiddelde (stap 1+2):

    - p_speelt: kans dat de speler AAN het spel komt (elke minuut telt).
      Stuurt de ploegpunten -- die krijg je zodra je meedoet.
    - p_60plus: kans dat hij minstens CLEANSHEET_MINUTEN_DREMPEL minuten
      speelt. Stuurt de clean-sheet-bonus, die (aanname, zie de constante)
      aan die drempel gebonden is -- een invaller van 20 minuten telt voor
      de ploegpunten mee, maar niet voor de clean sheet.
    - speelfractie: verwacht aandeel van de wedstrijd dat hij speelt
      (gewogen minuten / 90). Zet een per-90-productieschatting (doelpunten,
      assists, kaarten) om in een verwachting VOOR DEZE WEDSTRIJD -- een
      speler die vaak na 60 minuten wordt gewisseld, moet minder productie
      toegerekend krijgen dan iemand die altijd de volle wedstrijd speelt,
      ook al starten ze allebei even vaak.
    - n90/goals: gewogen minuten/90 en gewogen doelpunten, voor dezelfde
      krimpformule als voorheen (ind90) maar dan recency-gewogen in plaats
      van een plat seizoensgemiddelde.

    Retourneert None als `rijen` leeg is (kan niet voorkomen via bouw_pool()'s
    eigen aanroep, want die filtert al op v["min"] >= min_minuten, maar wel
    verdedigd voor los hergebruik/tests).
    """
    totaal_gewicht = gew_minuten = gew_goals = 0.0
    gew_speelt = gew_60plus = gew_basis = 0.0
    for offset, minuten, goals, status in rijen:
        g = decay ** offset
        totaal_gewicht += g
        gew_minuten += g * minuten
        gew_goals += g * goals
        if minuten > 0:
            gew_speelt += g
        if minuten >= CLEANSHEET_MINUTEN_DREMPEL:
            gew_60plus += g
        if status == "basis":
            gew_basis += g
    if totaal_gewicht == 0:
        return None
    return {
        "n90": gew_minuten / 90,
        "goals": gew_goals,
        "p_speelt": gew_speelt / totaal_gewicht,
        "p_60plus": gew_60plus / totaal_gewicht,
        "speelfractie": min(0.97, gew_minuten / (90 * totaal_gewicht)),
        "p_basis": min(0.97, 0.15 + 0.85 * gew_basis / totaal_gewicht),
    }


def ronde_datums(clubrijen):
    """{ronde: eerste speeldag als ISO-tekst} uit clubs.csv.

    Uit clubs.csv en niet uit programma.csv, om een domme maar echte reden: de
    datum staat daar al in ISO ("2026-10-23"), terwijl programma.csv de lange
    Nederlandse vorm heeft ("vrijdag 23 oktober 2026, 20:00"). Een maandnamen-
    tabel onderhouden om aan een datum te komen die elders kant-en-klaar staat,
    is werk dat alleen fout kan gaan.

    De EERSTE speeldag van de ronde, niet de laatste. Een speler die halverwege
    het weekend terugkeert, heeft de wedstrijd van vrijdag al gemist, en de
    verwachting hoort niet te doen alsof hij meespeelt.
    """
    uit = {}
    for r in clubrijen:
        d = (r.get("datum") or "").strip()[:10]
        if len(d) != 10 or d[4] != "-":
            continue
        try:
            ronde = int(r["ronde"])
        except (TypeError, ValueError):
            continue
        if ronde not in uit or d < uit[ronde]:
            uit[ronde] = d
    return uit


def rijstatus(r):
    """De rol van een speler in één rij van spelers.csv: basis/invaller/bank/afwezig.

    Het OUDE kolomformaat heeft een kolom `status` met precies die waarde. Het
    nieuwe, dat de scraper schrijft sinds de ombouw naar momentopnamen, heeft
    die kolom niet: daar staan `basis` en `duels` als GETALLEN, omdat één rij
    over meer dan één ronde kan gaan.

    Dat verschil was een stille tijdbom. bouw_pool() las r["status"] zonder
    terugval, en het nieuwe formaat is tot 23-10-2026 nooit weggeschreven --
    de eerste momentopname leverde geen ronderijen op en de tweede ook niet,
    want er was geen ronde tussen de twee gespeeld. De eerste keer dat er wél
    productie uit het verschil zou komen, was de maandag erna, en dan was dit
    een KeyError geweest op zowel multi_periode.py als zijn terugval. Gemeten
    op dezelfde data in beide formaten: oud 275 spelers in de pool, nieuw
    KeyError.

    Afleiden kan exact voor een rij over één ronde, en dat is wat beide
    formaten in de praktijk bevatten: begon hij, dan is het basis; speelde hij
    zonder te beginnen, dan invaller; stond hij erbij zonder minuten, dan bank.
    Voor een rij over MEER ronden met zowel een basisplaats als een bankzitting
    is één label per definitie een vereenvoudiging -- dan wint basis, want de
    kans dat hij komende ronde begint is dan hoger dan die van een pure
    bankzitter. Dat is een aanname; de nette oplossing is rol_kenmerken() per
    ronde laten rekenen in plaats van per rij, en dat is een grotere ingreep
    dan het weghalen van deze valkuil.

    "afwezig" wordt NIET afgeleid. bouw_pool() slaat zo'n rij helemaal over, en
    dat is iets anders dan een rij met nul minuten: die laatste hoort mee te
    tellen als een duel waarin hij niet speelde, want dat drukt de kans dat hij
    komende ronde aan het spel komt. Alleen de expliciete kolom mag die rij
    laten verdwijnen.
    """
    if r.get("status"):
        return r["status"]
    try:
        basis = float(r.get("basis") or 0)
    except (TypeError, ValueError):
        basis = 0
    try:
        minuten = float(r.get("minuten") or 0)
    except (TypeError, ValueError):
        minuten = 0
    if basis > 0:
        return "basis"
    return "invaller" if minuten > 0 else "bank"


def bouw_pool(prijsrijen, spelerrijen, aanval, verdediging, thuisvoordeel,
              programma, inhaal, laatste_ronde, venster=6, min_minuten=60, fbref=None,
              afwezig=None, meld=True, peildatum=None):
    """Verwachte CVHJ-punten per speler voor de komende ronde.

    `afwezig` is het resultaat van lees_afwezigen(), of None. Het is een
    AANVULLING op de blessurevlag in prijzen.csv, geen vervanging: de twee
    bronnen zijn gemeten en overlappen maar gedeeltelijk (19 okt. 2026: 7
    spelers staan op de opstellingspagina als afwezig zonder vlag in
    prijzen.csv, en 1 speler heeft een vlag in prijzen.csv zonder op een
    opstellingspagina te staan). Wie in EEN van de twee staat, valt uit de
    pool. afwezig=None laat uitsluitend de oude prijzen.csv-vlag over, dus
    identiek gedrag aan de versie hiervoor.

    `peildatum` is de eerste speeldag van de ronde waarvoor deze pool wordt
    gebouwd, als ISO-tekst, of None. Met een peildatum valt een afwezige speler
    WEER IN de pool zodra zijn `verwacht_terug` op of voor die dag ligt. Zonder
    peildatum geldt de uitsluiting onverkort -- het gedrag van hiervoor.

    Dat die kolom bruikbaar is, is gemeten en niet aangenomen. Op 23-10-2026 was
    hij bij 18 van de 59 afwezigen gevuld, in ISO-vorm, en worden er daarvan 3
    binnen een horizon van drie ronden weer speelbaar. De overige 41 hebben geen
    datum en blijven dus precies zo uitgesloten als voorheen.

    LEES DIE DATUMS NIET NAUWKEURIGER DAN ZE ZIJN. De blessuredatums staan op
    de eerste van de maand (2027-01-01, 2027-03-01, 2027-05-01, 2027-07-01):
    dat zijn emmers, geen afspraken. En zes schorsingen bij vier verschillende
    clubs delen twee datums twee dagen na elkaar (2027-01-28 en 2027-01-29),
    wat niet is hoe echte schorsingen verlopen -- dat lijkt een standaardwaarde
    van de bron. Een te LATE datum houdt een speler onnodig uit de pool, en dat
    is dezelfde kant op als de oude blinde uitsluiting: het kost een kans, geen
    punten. Een te VROEGE datum laat iemand toe die nog niet mag spelen, en dat
    is de gevaarlijke kant. Daarom twee grenzen:

    - een datum die al VERSTREKEN is, telt niet. Staat een speler nog op de
      afwezigenlijst terwijl zijn terugkeerdatum voorbij is, dan is die datum
      stil blijven staan of is hij alsnog langer uit; de lijst is dan de
      betrouwbaarste van de twee en hij blijft uitgesloten.
    - vrijgeven gebeurt alleen per ronde, op de EERSTE speeldag van die ronde.
      Een speler die zaterdag terugkeert, heeft de vrijdagwedstrijd gemist.

    Let op de asymmetrie van de twee fouten. Een afwezige speler die in de
    pool blijft, kan GEKOCHT worden -- dat kost een transfer en een ronde.
    Een aanwezige speler die onterecht wordt uitgesloten, kan niet gekocht
    worden -- dat kost alleen de kans op winst. Daarom is de uitsluiting
    ruim (elke bron volstaat) en wordt elke uitsluiting met naam en reden
    geprint: dat is het enige punt waarop jij een verkeerde uitsluiting kunt
    zien. Een verouderd afwezigen.csv sluit herstelde spelers uit, dus
    main() waarschuwt bij een oude `opgehaald`-datum.

    `fbref` is het resultaat van lees_spelerstats(), of None. Achterwaartse
    compatibiliteit is hier bewust getoetst, niet aangenomen:
    - fbref=None (bestand ontbreekt): de doelpuntenschatting is WISKUNDIG
      IDENTIEK aan de oude formule (de fbref-term krijgt gewicht 0, dus valt
      volledig weg uit de breuk), en assists/kaarten dragen exact 0.0 bij.
      Dit is precies het gedrag van vóór stap 5.
    - fbref is geladen maar een speler staat er niet in (transfer, te weinig
      minuten bij FBref, naam/club niet gematcht): dezelfde 0-bijdrage voor
      die ene speler, alsof fbref voor hem afwezig was.
    - fbref is geladen EN de speler is gematcht: de doelpuntenschatting wordt
      een gewogen drieweg-menging (lokaal venster, FBref-seizoen, prior) in
      plaats van de oude tweeweg-menging (lokaal, prior); assists en kaarten
      krijgen een eigen tweeweg-menging (FBref, prior).
    """
    recent = {str(r) for r in range(max(1, laatste_ronde - venster + 1), laatste_ronde + 1)}
    vorm = collections.defaultdict(lambda: {"min": 0, "goals": 0, "basis": 0, "duels": 0, "rijen": []})
    # Tweede ingang op naam+club. De join met prijzen.csv loopt op de slug uit
    # pouletips' eigen href, en die is niet altijd dezelfde als de slug in
    # spelers.csv: een pas aangetrokken speler staat daar bijvoorbeeld als
    # "alexander-veselov-nieuw". Mist de slug, dan valt de opzoeking terug op
    # naam+club -- maar alleen als die combinatie precies EEN speler oplevert,
    # anders koppel je twee naamgenoten aan elkaar en dat is erger dan niets.
    op_naam_club = collections.defaultdict(list)
    for r in spelerrijen:
        # rijstatus() i.p.v. r["status"]: het nieuwe kolomformaat van
        # spelers.csv heeft die kolom niet. Zie de docstring daar.
        status = rijstatus(r)
        if r["ronde"] not in recent or status == "afwezig":
            continue
        sid = r.get("speler_id") or norm(r["speler"])
        sleutel = f"{norm(r['speler'])}|{norm_club(r.get('club', ''))}"
        if sid not in op_naam_club[sleutel]:
            op_naam_club[sleutel].append(sid)
        v = vorm[sid]
        minuten, goals = int(r["minuten"] or 0), int(r["goals"] or 0)
        v["min"] += minuten
        v["goals"] += goals
        # Tellen met het GETAL als het er staat. In het oude formaat is `basis`
        # 0 of 1 en bestaat `duels` niet, dus dit komt daar op precies hetzelfde
        # uit als "+1 als status basis is". In het nieuwe formaat kan een rij
        # over twee ronden gaan met twee basisplaatsen, en die moeten dan ook
        # voor twee tellen -- anders onderschat je iedereen met een vensterrij.
        try:
            v["basis"] += int(float(r.get("basis") or 0)) if "basis" in r else (
                1 if status == "basis" else 0)
            v["duels"] += max(1, int(float(r.get("duels") or 1)))
        except (TypeError, ValueError):
            v["basis"] += 1 if status == "basis" else 0
            v["duels"] += 1
        # offset 0 = meest recente ronde in het venster, groter = ouder --
        # invoer voor rol_kenmerken()'s recency-weging (stap 1+2).
        v["rijen"].append((laatste_ronde - int(r["ronde"]), minuten, goals, status))

    gem_lambda = DOELPUNTSCHAAL * sum(GEM_DOELPUNTEN * math.exp(a)
                                      for a in aanval.values()) / len(aanval)

    def lam(club, fixtures):
        for thuis, uit in fixtures:
            if club == thuis:
                return (DOELPUNTSCHAAL * GEM_DOELPUNTEN
                        * math.exp(aanval[thuis] - verdediging[uit] + thuisvoordeel),
                        DOELPUNTSCHAAL * GEM_DOELPUNTEN
                        * math.exp(aanval[uit] - verdediging[thuis]))
            if club == uit:
                return (DOELPUNTSCHAAL * GEM_DOELPUNTEN
                        * math.exp(aanval[uit] - verdediging[thuis]),
                        DOELPUNTSCHAAL * GEM_DOELPUNTEN
                        * math.exp(aanval[thuis] - verdediging[uit] + thuisvoordeel))
        return None

    pool = []
    via_naam = 0
    uitgesloten, hervat = [], []
    for r in prijsrijen:
        club, positie = norm_club(r["team"]), r["positie"]
        if club not in aanval or positie not in GOALWAARDE:
            continue
        # Joinen op de slug, niet op de naam: die is stabiel over accenten
        # ('Soren Tengstedt') en immuun voor spelling die per pagina verschilt.
        v = vorm.get(r.get("speler_id") or norm(r["speler"]))
        if v is None:
            kandidaten = op_naam_club.get(f"{norm(r['speler'])}|{norm(club)}", [])
            if len(kandidaten) == 1:
                v = vorm.get(kandidaten[0])
                via_naam += 1
        if r.get("blessure"):
            # Pouletips markeert de speler als geblesseerd. Hem in de pool laten
            # betekent dat de zoeker hem kan KOPEN; dat wil je nooit.
            continue
        if not v or v["min"] < min_minuten:   # uitgestelde duels drukken de teller
            continue
        # Afwezig volgens de opstellingspagina (blessure of schorsing). Eerst
        # op slug, dan op naam+club -- dezelfde twee ingangen als de join
        # hierboven, om dezelfde reden: de slug is stabiel waar hij bestaat,
        # en 1 van de 50 rijen had er op 19 okt. geen die in spelers.csv
        # voorkwam. De naam uit prijzen.csv kan een statusteken bevatten
        # ("Artem Stepanov !"); norm() haalt dat eraf, dus de sleutel klopt.
        #
        # Deze controle staat BEWUST hier, achter de speeltijddrempel en de
        # blessurevlag, en niet bovenaan de lus. Bovenaan onderschepte hij op
        # 22 okt. 2026 47 van de 50 afwezigen, terwijl er maar 2 van die 47
        # werkelijk uit de pool verdwenen: de andere 45 vielen toch al af op
        # te weinig minuten of op de vlag uit prijzen.csv. Dan meldt hij 47
        # uitsluitingen die 45 keer niets doen -- en een melding die vooral
        # ruis is, lees je na twee weken niet meer. Hier noemt hij precies de
        # spelers die anders KOOPBAAR waren geweest, en dat is ook de enige
        # groep waar een onterechte uitsluiting je iets kost.
        bron_afw = None
        if afwezig:
            sid_prijs = r.get("speler_id")
            bron_afw = ((afwezig.get(sid_prijs) if sid_prijs else None)
                        or afwezig.get(f"{norm(r['speler'])}|{norm(club)}"))
        if bron_afw and peildatum:
            # Terug op of voor de eerste speeldag van deze ronde? Dan hoort hij
            # erin. Een verstreken datum telt niet -- zie de docstring.
            terug = (bron_afw.get("verwacht_terug") or "").strip()[:10]
            vandaag = datetime.date.today().isoformat()
            if len(terug) == 10 and terug >= vandaag and terug <= peildatum:
                hervat.append((r["speler"], club, bron_afw["reden"], terug))
                bron_afw = None
        if bron_afw:
            uitgesloten.append((r["speler"], club, bron_afw["reden"],
                                bron_afw.get("verwacht_terug", "")))
            continue
        rol = rol_kenmerken(v["rijen"], ROL_DECAY)
        n90 = rol["n90"]           # recency-gewogen i.p.v. het vlakke seizoenstotaal
        p_speelt = rol["p_speelt"]
        p_60plus = rol["p_60plus"]
        speelfractie = rol["speelfractie"]

        # fbref-entry opzoeken (of niets: telt dan overal voor 0 mee, zie de
        # docstring hierboven). sleutel exact zoals lees_spelerstats() hem opbouwt.
        fb = fbref.get(f"{norm(r['speler'])}|{norm(club)}") if fbref is not None else None
        fb_n90 = fb["minuten_90s"] if fb else 0.0

        # 1. doelpunten: drieweg-menging lokaal venster (nu recency-gewogen) /
        #    fbref-xG / prior. fb_n90=0 (fbref ontbreekt of speler niet
        #    gematcht) elimineert de fbref-term volledig uit teller EN noemer.
        # Het gewicht van de fbref-term hangt af van of er WERKELIJK een
        # xG-waarde is, niet alleen van of de speler gematcht is. Dat scheelt
        # een stille ramp zodra de statistieken van een bron komen die geen xG
        # heeft -- zoals spelers_seizoen.csv, dat alleen waargenomen goals,
        # assists en kaarten bevat. Met xg_per90 = 0 en fb_n90 > 0 trok deze
        # breuk de doelpuntenschatting van IEDERE gematchte speler naar nul;
        # gemeten op de stand van 23-10-2026 kromp de som van de verwachte
        # punten over de pool daardoor van 648 naar 580, en juist de
        # topspelers het hardst (Julian Brandt -1,09).
        #
        # Zonder xG blijft de doelpuntenschatting nu precies wat ze zonder
        # bron zou zijn, en dragen alleen assists en kaarten bij. Dat is ook
        # het enige eerlijke: waargenomen goals in een veld stoppen dat xG
        # heet, geeft de doelpuntenterm een tweede portie van dezelfde
        # waarneming onder een naam die liegt.
        heeft_xg = bool(fb and fb.get("xg_per90"))
        fb_gewicht = fb_n90 * XG_GEWICHT if heeft_xg else 0.0
        fb_doel_punten = (fb["xg_per90"] * GOALWAARDE[positie]) if heeft_xg else 0.0
        ind90 = (rol["goals"] * GOALWAARDE[positie]
                 + fb_gewicht * fb_doel_punten
                 + PRIOR_P90[positie] * KRIMP_SPELER) / (n90 + fb_gewicht + KRIMP_SPELER)

        pos = KORT[positie]

        # 2. assists: fbref (gemiddelde van assists/90 en xAG/90, ter demping
        #    van ruis) gekrompen naar een positieprior. Zonder fbref-bestand
        #    (fbref is None) is dit exact 0.0 -- de "poort" uit de docstring.
        e_assist90 = 0.0
        if fbref is not None:
            # Het gemiddelde van assists en xAG dempt de ruis van een klein
            # aantal assists. Heeft de bron geen xAG, dan is er niets om mee
            # te dempen en wordt het de assistvoet alleen. Dat expliciet
            # opschrijven in plaats van xag_per90 met assists_per90 vullen:
            # dat laatste geeft hetzelfde getal, maar dan staat er in het
            # bestand een xAG die geen xAG is, en daar komt later iemand op
            # terug met een verkeerde conclusie.
            if fb and fb.get("xag_per90"):
                assist_obs = (fb["assists_per90"] + fb["xag_per90"]) / 2
            else:
                assist_obs = fb["assists_per90"] if fb else 0.0
            e_assist90 = ((fb_n90 * assist_obs + KRIMP_ASSIST * PRIOR_ASSIST_RATE[positie])
                          * ASSISTWAARDE[positie] / (fb_n90 + KRIMP_ASSIST))

        # 3. kaarten: fbref-totalen omgerekend naar per-90, gekrompen naar een
        #    positieprior (korte code). Ook hier: geen fbref-bestand -> 0.0.
        e_kaart90 = 0.0
        if fbref is not None:
            geel_obs = (fb["gele_kaarten"] / fb_n90) if fb and fb_n90 > 0 else 0.0
            rood_obs = (fb["rode_kaarten"] / fb_n90) if fb and fb_n90 > 0 else 0.0
            geel90 = (fb_n90 * geel_obs + KRIMP_KAART * PRIOR_GEEL_RATE[pos]) / (fb_n90 + KRIMP_KAART)
            rood90 = (fb_n90 * rood_obs + KRIMP_KAART * PRIOR_ROOD_RATE[pos]) / (fb_n90 + KRIMP_KAART)
            e_kaart90 = geel90 * KAART_GEEL_PUNTEN + rood90 * KAART_ROOD_PUNTEN

        def punten(fixtures, weging=1.0):
            paar = lam(club, fixtures)
            if paar is None:
                return 0.0
            lv, lt = paar
            winst, gelijk, cs = uitkomstkansen(lv, lt)
            # p_speelt/p_60plus/speelfractie i.p.v. één vlakke p_basis (stap 1+2):
            # ploegpunten en kaartrisico horen bij "komt aan het spel", een
            # clean sheet (aanname: CLEANSHEET_MINUTEN_DREMPEL) bij "speelt
            # lang genoeg", en per-90-schattingen (doelpunten/assists) horen
            # geschaald te worden naar VERWACHTE speelminuten, niet naar
            # basisplaats-kans alleen -- zie rol_kenmerken().
            e = p_speelt * (3 * winst + gelijk)
            e += p_60plus * cs * CLEANSHEET[pos]
            e += speelfractie * ind90 * (lv / gem_lambda)
            e += speelfractie * e_assist90 * (lv / gem_lambda)   # assists volgen de aanval, net als doelpunten
            e += speelfractie * e_kaart90                        # kaartrisico schaalt met speelminuten
            if pos == "K":
                # reddingspunten: 1 punt per REDDINGEN_PER_PUNT reddingen
                # (spelregel), en het aantal reddingen geschat uit de
                # verwachte tegendoelpunten (gemeten, zie de constante)
                e += (speelfractie * REDDINGEN_PER_TEGENGOAL * lt
                      / REDDINGEN_PER_PUNT)
            # IJking als laatste stap, op het totaal (zie de constanten): het
            # model spreidt te ver uit en juist de hoogste schattingen zijn te
            # hoog. Het constante deel schaalt mee met p_speelt, zodat wie
            # niet speelt op nul blijft.
            return weging * (IJKING_A * p_speelt + IJKING_B * e)

        E = punten(programma)
        if club in inhaal:
            tegen, is_thuis = inhaal[club]
            E += punten([(club, tegen)] if is_thuis else [(tegen, club)], INHAAL_FACTOR)

        pool.append({"speler": r["speler"], "speler_id": r.get("speler_id") or norm(r["speler"]),
                     "club": club, "pos": pos,
                     "prijs": float(r["prijs"]), "E": E,
                     "min": v["min"], "goals": v["goals"], "basis": v["basis"],
                     "duels": v["duels"]})
    if via_naam and meld:
        print(f"  {via_naam} speler(s) gekoppeld op naam+club omdat de slug uit "
              f"prijzen.csv niet in spelers.csv voorkomt")
    # `meld` staat uit bij de tweede en latere ronde van een horizon. De
    # uitsluiting is voor elke ronde dezelfde (de bron geeft geen
    # terugkeerdatum), dus multi_periode.py drukte dit blok op 23 oktober drie
    # keer woordelijk af -- een keer per ronde in de horizon. Een melding die
    # je drie keer achter elkaar ziet, lees je de derde keer niet meer, en
    # daarmee ook de eerste niet.
    if hervat and meld:
        print(f"  {len(hervat)} afwezige(n) weer in de pool: terug op of voor "
              f"{peildatum}, de eerste speeldag van deze ronde:")
        for naam, club_h, reden, terug in sorted(hervat):
            print(f"    {naam:26s}{club_h:17s}{reden}, terug {terug}")
    if uitgesloten and meld:
        print(f"  {len(uitgesloten)} speler(s) met voldoende speeltijd uitgesloten op "
              f"afwezigen.csv (waren anders koopbaar):")
        for naam, club_u, reden, terug in sorted(uitgesloten):
            staart = f", terug {terug}" if terug else ""
            print(f"    {naam:26s}{club_u:17s}{reden}{staart}")
    return pool


# ---------------------------------------------------------------- optimalisatie
def opstelling(selectie):
    """Beste elf: per linie gaat de zwakste naar de bank en telt voor 50%."""
    basis, bank, totaal = [], [], 0.0
    for pos in "KVMA":
        lijn = sorted([s for s in selectie if s["pos"] == pos], key=lambda s: -s["E"])
        if not lijn:
            continue
        basis += lijn[:-1]
        bank.append(lijn[-1])
        totaal += sum(s["E"] for s in lijn[:-1]) + BANK_FACTOR * lijn[-1]["E"]
    return basis, bank, totaal


def samenstelling_geldig(selectie):
    t = collections.Counter(s["pos"] for s in selectie)
    return t["K"] == 2 and (t["V"], t["M"], t["A"]) in FORMATIES


def beste_transfers(selectie, pool, aantal, budget=BUDGET, top=5, per_slot=2):
    """Verkoop `aantal` spelers en koop er evenveel terug, binnen de spelregels."""
    kandidaten = [p for p in pool if norm(p["speler"]) not in {norm(s["speler"]) for s in selectie}]
    resultaten = []
    for uit in itertools.combinations(range(len(selectie)), aantal):
        rest = [selectie[i] for i in range(len(selectie)) if i not in uit]
        bezet = {s["club"] for s in rest}
        ruimte = budget - sum(s["prijs"] for s in rest)
        groepen = collections.defaultdict(list)
        for k in kandidaten:
            if k["club"] not in bezet and k["prijs"] <= ruimte:
                groepen[(k["club"], k["pos"])].append(k)
        kort = []
        for v in groepen.values():
            kort += sorted(v, key=lambda x: -x["E"])[:per_slot]
        for combo in itertools.combinations(kort, aantal):
            if len({c["club"] for c in combo}) < aantal:
                continue
            if sum(c["prijs"] for c in combo) > ruimte + 1e-9:
                continue
            nieuw = rest + list(combo)
            if not samenstelling_geldig(nieuw):
                continue
            _, _, score = opstelling(nieuw)
            resultaten.append((score, [selectie[i] for i in uit], list(combo), nieuw))
    resultaten.sort(key=lambda x: -x[0])
    uniek, gezien = [], set()
    for r in resultaten:
        sleutel = tuple(sorted(s["speler"] for s in r[1]))
        if sleutel in gezien:
            continue
        gezien.add(sleutel)
        uniek.append(r)
        if len(uniek) >= top:
            break
    return uniek


# ------------------------------------------------------------------------ i/o
def lees(pad):
    with open(pad, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


MAANDEN = {"januari": 1, "februari": 2, "maart": 3, "april": 4, "mei": 5,
           "juni": 6, "juli": 7, "augustus": 8, "september": 9,
           "oktober": 10, "november": 11, "december": 12}

# Hoeveel dagen een wedstrijd van het midden van zijn ronde mag afliggen.
# Een speelronde loopt van vrijdag tot en met maandag, dus vier dagen; tien
# geeft ruimte voor een duel dat een paar dagen is verschoven zonder uit zijn
# ronde te vallen. Ter vergelijking: het geval waarvoor dit bestaat ligt er
# acht WEKEN naast.
RONDE_SPREIDING_DAGEN = 10

# Minder dan dit aantal leesbare datums in een ronde: niets uitsluiten. Met
# twee of drie datums is "het midden" geen midden, en een wedstrijd ten
# onrechte laten vallen is erger dan er een te veel meenemen -- dan mist de
# speler een wedstrijd die wel gespeeld wordt.
MINIMUM_DATUMS = 4


def datum_van(tekst):
    """De datum uit een programma-regel, of None.

    Drie vormen komen voor in programma.csv:
      "zondag 13 december 2026, 20:00"                        -> 13-12-2026
      "weekend van vrijdag 5 tot en met zondag 7 februari 2027" -> 07-02-2027
      "Uitgesteld"                                            -> None

    Bij een bereik telt de LAATSTE datum: dat is de uiterste dag waarop het
    duel valt, en voor de vraag "hoort dit bij deze ronde" is die het veiligst.
    """
    import datetime
    import re as _re
    laatste = None
    for m in _re.finditer(r"(\d{1,2})\s+([a-z]+)\s+(\d{4})", (tekst or "").lower()):
        dag, maand, jaar = m.group(1), m.group(2), m.group(3)
        if maand in MAANDEN:
            try:
                laatste = datetime.date(int(jaar), MAANDEN[maand], int(dag))
            except ValueError:
                pass
    return laatste


def verplaatst_uit_ronde(rijen, ronde):
    """Welke wedstrijden staan wel ONDER deze ronde maar vallen er buiten?

    Op 09-12-2026 stond FC Twente - Sparta Rotterdam onder ronde 16, te spelen
    in "weekend van vrijdag 5 tot en met zondag 7 februari 2027" -- acht weken
    na de rest van die ronde. Geen van beide programma-lezers keek naar de
    datumkolom, dus het model dichtte Marvin Young 1.19 punten toe voor een
    wedstrijd die dat weekend niet gespeeld werd, en zette hem in de basis.

    De maat is de MEDIAAN van de ronde, niet de vroegste datum: een ronde die
    op donderdag begint mag niet haar eigen maandagduel uitsluiten. Bij te
    weinig leesbare datums wordt er niets uitgesloten -- een wedstrijd ten
    onrechte laten vallen kost een speler een hele wedstrijd, en dat is erger
    dan de fout die hier gerepareerd wordt.

    Geeft {(thuis, uit): datum} terug voor de rijen die er NIET bij horen.
    """
    van_ronde = [r for r in rijen
                 if str(r.get("ronde", "")) == str(ronde)
                 and (r.get("soort") or "regulier") == "regulier"]
    datums = {}
    for r in van_ronde:
        d = datum_van(r.get("datum"))
        if d is not None:
            datums[(r["thuis"], r["uit"])] = d
    if len(datums) < MINIMUM_DATUMS:
        return {}
    op_rij = sorted(datums.values())
    midden = op_rij[len(op_rij) // 2]
    return {k: d for k, d in datums.items()
            if abs((d - midden).days) > RONDE_SPREIDING_DAGEN}


def lees_programma(pad, ronde=None):
    """programma.csv -> (PROGRAMMA, INHAAL).

    PROGRAMMA is [(thuis, uit)] voor de komende ronde; INHAAL is
    {club: (tegenstander, is_thuis)} voor uitgestelde duels in dezelfde periode.
    Zonder bestand valt het model terug op de blokken onderin dit script.

    `ronde` filtert de reguliere wedstrijden op de kolom `ronde`. Dat moet,
    sinds scrape_eredivisie.py meerdere ronden vooruit schrijft: op 22 okt.
    2026 stonden er 54 wedstrijden in (ronde 10 t/m 15) en laadde deze functie
    ze alle 54 in één lijst. bouw_pool()'s lam() neemt dan de EERSTE wedstrijd
    die hij voor een club vindt, dus het ging alleen goed omdat het bestand op
    ronde gesorteerd staat -- een eigenschap van de scraper, niet van dit
    formaat. De melding "54 wedstrijden, verwacht 9" stond daarbij elke run aan
    en was dus geen melding meer.

    multi_periode.py heeft hier zijn eigen lees_programma_per_ronde() voor; dit
    pad is de terugval in wekelijks.yml en liep nog op de oude aanname.

    `ronde=None` leest het bestand ongefilterd, zoals voorheen, en een bestand
    zonder kolom `ronde` blijft ook met een opgegeven ronde werken (dan valt er
    niets te filteren). Inhaalduels worden NIET op ronde gefilterd: `soort`
    legt al vast of een uitgesteld duel voor of na de deadline van deze ronde
    valt, en in welke ronde zo'n rij staat valt hier niet te controleren -- het
    bestand bevat er op dit moment geen enkele.
    """
    if not Path(pad).exists():
        return None, None
    programma, inhaal = [], {}
    rijen = lees(pad)
    # Wedstrijden die onder deze ronde staan maar er qua datum buiten vallen:
    # zie verplaatst_uit_ronde(). Zonder ronde valt er niets te vergelijken.
    buiten = verplaatst_uit_ronde(rijen, ronde) if ronde is not None else {}
    for r in rijen:
        thuis, uit = norm_club(r["thuis"]), norm_club(r["uit"])
        soort = r.get("soort", "regulier")
        if soort == "regulier":
            if ronde is not None and r.get("ronde") and str(r["ronde"]) != str(ronde):
                continue
            if (r["thuis"], r["uit"]) in buiten:
                continue
            programma.append((thuis, uit))
        elif soort == "inhaal":
            inhaal[thuis] = (uit, True)
            inhaal[uit] = (thuis, False)
        # "inhaal_later" wordt bewust genegeerd: dat duel valt na de deadline
        # van deze ronde en hoort bij de volgende beslissing. Meetellen zou de
        # betrokken spelers een dubbele wedstrijd toedichten die ze deze ronde
        # niet spelen.
    return programma, inhaal


def lees_afwezigen(pad):
    """afwezigen.csv -> ({sleutel: {...}}, opgehaald) of (None, None).

    De sleutels zijn speler_id EN norm(speler)|norm(club), zodat bouw_pool()
    op beide kan opzoeken. `opgehaald` is de nieuwste ophaaldatum in het
    bestand; die bepaalt of de lijst nog bruikbaar is.

    Waarom dit bestand bestaat naast de blessurevlag in prijzen.csv: het komt
    van de opstellingspagina per club, met een reden (blessure of schorsing)
    en soms een terugkeerdatum. Schorsingen staan niet als blessure in
    prijzen.csv. De kolom `verwacht_terug` was op 19 okt. 2026 in 0 van de 50
    rijen gevuld, dus er hangt hier bewust GEEN logica aan: hij wordt alleen
    doorgegeven en geprint. Een leeg bestand (alleen een kopregel) levert een
    lege dict op en geen None -- dat is "niemand afwezig", een geldig antwoord,
    en dat is iets anders dan "niet gescrapet".
    """
    if not Path(pad).exists():
        return None, None
    afwezig, opgehaald = {}, None
    rijen = lees(pad)
    # Een kolomnaam die wegvalt, is in dit project twee keer eerder de oorzaak
    # geweest van uren zoeken. Hier zegt hij wat er mist in plaats van een
    # KeyError op de eerste rij -- en belangrijker: hij stopt, want stil
    # doorgaan met een onleesbare afwezigenlijst betekent dat er niemand wordt
    # uitgesloten terwijl het bestand er wel staat.
    if rijen:
        mist = {"speler", "club", "reden"} - set(rijen[0])
        if mist:
            raise SystemExit(f"{pad}: kolom(men) {sorted(mist)} ontbreken "
                             f"(gevonden: {sorted(rijen[0])}). Draai scrape_eredivisie.py "
                             f"opnieuw, of verwijder het bestand om zonder te rekenen.")
    # ALLEEN DE NIEUWSTE MOMENTOPNAME PER CLUB. afwezigen.csv groeit aan: elke
    # run schrijft de afwezigen van elke club er opnieuw bij. Alle rijen nemen
    # betekent dat wie ooit geblesseerd was, dat voor altijd blijft -- en een
    # afwezige krijgt E=0, dus de zoeker wil hem verkopen.
    #
    # Gemeten op 04-12-2026: 126 spelers stonden als afwezig in het bestand,
    # terwijl de scrape van 3 december er 61 meldde. Van de 65 die bleven
    # hangen hadden er 45 in hun laatste wedstrijd gewoon gespeeld. Julian
    # Brandt was op 20 november geblesseerd gemeld, speelde in ronde 14 weer
    # 74 minuten in de basis en stond in de opstelling van 3 december -- en
    # het advies wilde hem verkopen met E=0.
    #
    # DE RUN is de eenheid, niet de club. Eerst stond hier een regel per club
    # -- "mist een club in de laatste run, houd dan zijn vorige lijst" -- maar
    # die klopt niet: dit bestand krijgt alleen een rij voor wie afwezig IS.
    # Excelsior en sc Heerenveen hebben het hele seizoen zes en zeven
    # afwezigen gehad en staan in de meeste runs op nul. Voor hen betekent
    # "geen rijen" gewoon dat er niemand mist, en een regel per club zou hun
    # enige oude melding eeuwig vasthouden -- precies de fout die hier
    # gerepareerd wordt.
    #
    # Prijs hiervan: kan de bron de blessureblok van een club een keer niet
    # lezen, dan gelden zijn afwezigen die run als beschikbaar. Dat is zichtbaar
    # -- controle.py meldt per club "geen blok met blessures of schorsingen
    # gevonden" -- en daar hoort het ook thuis, want dat is een leesfout en
    # geen modelbesluit.
    nieuwste = max((r.get("opgehaald") or "" for r in rijen), default="")

    for r in rijen:
        club = norm_club(r.get("club", ""))
        d = r.get("opgehaald") or ""
        if d != nieuwste:
            continue
        # Pouletips meldt hem afwezig, de tweede bron noemt hem expliciet fit
        # (Zechiël, dec. 2026: speelde terwijl pouletips hem geblesseerd
        # hield). Dan telt hij als beschikbaar -- zichtbaar, niet stil.
        if r.get("bron") == "pouletips-tegengesproken":
            print(f"  {r['speler']} ({club}): pouletips zegt {r.get('reden')}, "
                  f"tweede bron zegt fit -> telt als beschikbaar")
            continue
        post = {"speler": r["speler"], "club": club, "reden": r.get("reden", ""),
                "verwacht_terug": r.get("verwacht_terug", "")}
        if r.get("speler_id"):
            afwezig[r["speler_id"]] = post
        afwezig[f"{norm(r['speler'])}|{norm(club)}"] = post
        if d and (opgehaald is None or d > opgehaald):
            opgehaald = d
    return afwezig, opgehaald


def lees_opstellingen(pad, ronde):
    """opstellingen.csv -> ({club: {sleutel: basiskans 0..1}}, opgehaald), of (None, None).

    De vermoedelijke opstelling per club voor `ronde`. Per club de elf namen
    die de bron verwacht, met het percentage dat hij eraan hangt. Sleutels als
    bij lees_afwezigen(): speler_id EN norm(speler)|norm(club).

    Per CLUB, en niet als een platte spelerslijst, omdat de twee vragen die je
    eraan stelt verschillend zijn. "Staat deze speler in de elf van zijn club?"
    heeft alleen betekenis als die club in het bestand staat; ontbreekt de club,
    dan is afwezigheid geen uitspraak. Die twee gevallen door elkaar halen levert
    precies het soort stille fout op waar dit project al een paar keer op is
    vastgelopen.

    Alleen de rijen van `ronde`. Dat is geen nette-code-kwestie maar de
    beveiliging zelf: dit bestand geldt voor EEN wedstrijd. Staat er nog de
    opstelling van vorige week in, dan levert het filter nul rijen en gebeurt
    er niets -- zichtbaar afwezig in plaats van stil fout.

    DE PERCENTAGES WORDEN NIET ALS KANS GEBRUIKT, en dat is een meting en geen
    voorzichtigheid. Op 22 okt. 2026 gaven 129 spelers die alle zes ronden van
    het venster begonnen (historische basisfrequentie 1,00) gemiddeld 0,83 en
    maximaal 0,92 -- de bron zegt nooit 100%, ook niet over een onbetwiste
    basisspeler. Rechtstreeks als kans invullen kromp de som van de verwachte
    punten over de pool met 8% (652 -> 601) en drukte vaste basisspelers naar
    rotatiespelers toe. IJken kan niet met een momentopname van een ronde die
    nog niet gespeeld is, dus wordt het percentage bewaard en niet gebruikt.

    Wat WEL zonder ijking bruikbaar is, is het lidmaatschap van de elf: dat is
    een binair gegeven waar de kalibratie van het percentage niet aan raakt.
    Zie niet_in_vermoedelijke_elf().
    """
    if not Path(pad).exists():
        return None, None
    elf, opgehaald = {}, None
    rijen = lees(pad)
    if rijen:
        mist = {"speler", "club", "kans_basis", "ronde"} - set(rijen[0])
        if mist:
            raise SystemExit(f"{pad}: kolom(men) {sorted(mist)} ontbreken "
                             f"(gevonden: {sorted(rijen[0])}). Draai scrape_eredivisie.py "
                             f"opnieuw, of verwijder het bestand om zonder te rekenen.")
    # ALLEEN DE NIEUWSTE MOMENTOPNAME. opstellingen.csv groeit aan: elke run
    # schrijft de elf van dezelfde ronde er opnieuw bij. Alle rijen van de
    # ronde nemen levert dus de SOM van alle runs op, en dan blijft een speler
    # die uit de opstelling is gehaald er voor altijd in staan.
    #
    # Op 06-11-2026 zag dit 14 Ajax-spelers voor ronde 12: elf uit de scrape
    # van 2 november plus drie nieuwe van 5 november. Julian Brandt viel op
    # 1 november uit met een hamstring en stond op 5 november niet meer in de
    # vermoedelijke elf -- maar wel nog in die van 2 november, en dus gold hij
    # als basisspeler. Juist de speler die eruit is gehaald, is de speler over
    # wie je gewaarschuwd wilt worden.
    #
    # Een club die in de nieuwste run ontbreekt, krijgt geen uitspraak in
    # plaats van een verouderde: zie niet_in_vermoedelijke_elf(), waar een
    # ontbrekende club betekent dat er niets over zijn spelers gezegd wordt.
    van_ronde = [r for r in rijen if str(r.get("ronde")) == str(ronde)]
    nieuwste = max((r.get("opgehaald") or "" for r in van_ronde), default="")
    for r in van_ronde:
        if (r.get("opgehaald") or "") != nieuwste:
            continue
        try:
            p = float(r["kans_basis"]) / 100.0
        except (TypeError, ValueError):
            p = None
        club = norm_club(r.get("club", ""))
        per_club = elf.setdefault(club, {})
        if r.get("speler_id"):
            per_club[r["speler_id"]] = p
        per_club[f"{norm(r['speler'])}|{norm(club)}"] = p
        d = r.get("opgehaald") or ""
        if d and (opgehaald is None or d > opgehaald):
            opgehaald = d
    return elf, opgehaald


def niet_in_vermoedelijke_elf(spelers, elf, min_duels=3, min_basisdeel=0.5):
    """Welke van `spelers` ontbreken in de vermoedelijke elf van hun eigen club.

    Dit is de enige manier waarop de opstellingsbron hier meeweegt, en ze
    verandert geen enkel getal: ze levert een lijst namen op om bovenaan het
    advies te zetten. De reden staat in lees_opstellingen(): het percentage
    van de bron is geen kans, maar wie er wel of niet in de elf staat is een
    feit waar die kalibratie niet aan raakt.

    Gemeld wordt alleen een speler die volgens de eigen data recent GEWOON
    speelde -- anders meld je elke bankzitter en is de melding binnen twee
    weken weg. `min_duels` en `min_basisdeel` staan daarom als argument en niet
    als constante in de code: het zijn afkapgrenzen die je wilt kunnen zien en
    verschuiven, niet aannames die ergens verstopt zitten. Op 22 okt. 2026
    leverde 0,5 over minstens 3 duels 8 namen op over de hele markt.

    Een speler wiens club NIET in het bestand staat, wordt overgeslagen: dan is
    ontbreken geen uitspraak. Dat is ook waarom `elf` per club is ingedeeld.

    Retourneert [(speler, club, basis, duels)], gesorteerd op basisdeel
    aflopend. Zonder `elf` (bestand ontbreekt) een lege lijst.
    """
    if not elf:
        return []
    uit = []
    for x in spelers:
        club = norm_club(x.get("club", ""))
        if club not in elf:
            continue
        sid = x.get("speler_id")
        sleutel_naam = f"{norm(x['speler'])}|{norm(club)}"
        if (sid and sid in elf[club]) or sleutel_naam in elf[club]:
            continue
        duels, basis = int(x.get("duels") or 0), int(x.get("basis") or 0)
        if duels < min_duels or basis / duels < min_basisdeel:
            continue
        uit.append((x["speler"], club, basis, duels))
    uit.sort(key=lambda t: (-(t[2] / t[3]), t[0]))
    return uit


def lees_perioden(pad):
    """perioden.csv -> [(periode, start_ronde)], oplopend.

    CVHJ deelt het seizoen in 8 perioden van 4 of 5 ronden. Voorafgaand aan
    elke periode mag je 3 transfers doen in plaats van 1. Die grenzen staan
    vast in de spelregels, dus ze horen in een bestand en niet in een schatting.
    """
    if not Path(pad).exists():
        return []
    uit = []
    for r in lees(pad):
        uit.append((int(r["periode"]), int(r["start_ronde"])))
    return sorted(uit, key=lambda x: x[1])


def periodestand(ronde, perioden):
    """(periode_nr, is_start, ronden_tot_volgende_start) voor deze ronde."""
    if not perioden:
        return None, False, None
    huidig = None
    for nr, start in perioden:
        if start <= ronde:
            huidig = nr
    is_start = any(start == ronde for _, start in perioden)
    volgende = [start for _, start in perioden if start > ronde]
    tot = (min(volgende) - ronde) if volgende else None
    return huidig, is_start, tot


def lees_selectie(pad):
    """selectie.csv (speler, club, positie, prijs) -> {naam: (club, pos, prijs)}.

    `positie` mag Engels of de korte vorm K/V/M/A zijn. Dit bestand is de
    toestand van je ploeg: na een doorgevoerde transfer wordt het bijgewerkt,
    zodat de volgende ronde zonder handwerk start.
    """
    if not Path(pad).exists():
        return None
    selectie = {}
    for r in lees(pad):
        pos = r["positie"].strip()
        pos = KORT.get(pos, pos)
        if pos not in ("K", "V", "M", "A"):
            raise SystemExit(f"onbekende positie {r['positie']!r} voor {r['speler']}")
        selectie[r["speler"]] = (norm_club(r["club"]), pos, float(r["prijs"]))
    if len(selectie) != 15:
        raise SystemExit(f"{pad}: {len(selectie)} spelers, verwacht 15")
    return selectie


def stats_pad(pad, standaard="spelerstats.csv", terugval=("xg.csv", "fbref.csv")):
    """Het te gebruiken statistiekenbestand: `pad`, of een oudere naam ervan.

    Het bestand is drie keer van bron gewisseld en twee keer van naam, en het
    FORMAAT is al die tijd identiek gebleven. De naamgeschiedenis, nieuw naar
    oud: spelerstats.csv (pouletips) <- xg.csv (Sofascore) <- fbref.csv
    (FBref). Een repo waar nog een van de oude namen in staat blijft dus gewoon
    werken -- die data is alleen niet meer actueel.

    De laatste naam is bewust NIET meer naar de inhoud vernoemd als "xG": daar
    zit geen expected-goals-model achter (zie scrape_statistieken.py). Een
    bestandsnaam die je met documentatie moet corrigeren, is een verkeerde naam.
    """
    if Path(pad).exists():
        return pad
    if pad == standaard:
        for oud in terugval:
            if Path(oud).exists():
                return oud
    return pad



def stats_herkomst(pad):
    """Welk statistiekenbestand is gebruikt en hoe oud het is.

    Gaat mee naar besluit.json, zodat notify.py het in de mail kan melden.
    Twee dingen zijn hier de moeite waard om te zien: een bestandsnaam die
    niet spelerstats.csv is (dan komt de data uit xg.csv of fbref.csv --
    bronnen die sinds januari 2026 dood zijn), en een bestand dat ouder is
    dan een week (dan is de wekelijkse scrape stilletjes mislukt, want die
    stap draait met continue-on-error).
    """
    bestand = Path(pad)
    if not bestand.exists():
        return {"bestand": None, "leeftijd_dagen": None}
    leeftijd = (time.time() - bestand.stat().st_mtime) / 86400.0
    return {"bestand": bestand.name, "leeftijd_dagen": round(leeftijd, 1)}


def lees_spelerstats(pad):
    """spelerstats.csv (scrape_statistieken.py) -> {norm(speler)|norm(club): {...}}, of None.

    None betekent "bestand ontbreekt" en is het signaal voor bouw_pool() om de
    hele stap-5-bijdrage over te slaan (0.0), niet alleen de prior te gebruiken
    -- zie de docstring van bouw_pool(). De sleutel wordt hier met cvhj_model.py's
    EIGEN norm() opgebouwd uit de losse speler/club-kolommen, niet met de
    interne speler_key van de bron: die twee normaliseren verschillend (spaties vs. streepjes)
    en zouden nooit matchen.
    """
    if not Path(pad).exists():
        return None
    uit = {}
    for r in lees(pad):
        club = norm_club(r["club"])
        sleutel = f"{norm(r['speler'])}|{norm(club)}"
        uit[sleutel] = {
            "minuten_90s": float(r["minuten_90s"] or 0),
            "goals_per90": float(r["goals_per90"] or 0),
            "xg_per90": float(r["xg_per90"] or 0),
            "assists_per90": float(r["assists_per90"] or 0),
            "xag_per90": float(r["xag_per90"] or 0),
            "gele_kaarten": float(r["gele_kaarten"] or 0),
            "rode_kaarten": float(r["rode_kaarten"] or 0),
        }
    return uit


def stats_uit_seizoen(pad):
    """spelers_seizoen.csv -> dezelfde vorm als lees_spelerstats(), of None.

    Terugval voor een ontbrekende spelerstats.csv. Dat bestand stond op
    23-10-2026 niet in de repo, en daarmee droegen assists en kaarten EXACT
    NUL bij aan elke verwachting -- terwijl een assist 5/4/3/2 punten waard is
    en een gele kaart -3. De seizoensmomentopname die de scraper wel bijwerkt
    bevat die getallen gewoon: 405 van de 505 spelers met minuten, 136 met
    assists, 40 met een gele kaart.

    Alleen de NIEUWSTE momentopname. Het bestand bewaart elke ophaaldatum
    naast elkaar; door alle rijen lezen zou een speler twee keer meedoen en
    zijn seizoenstotaal verdubbelen.

    WAT HIER NIET IN ZIT, en met opzet leeg blijft: xg_per90 en xag_per90. De
    bron heeft ze niet. Leeglaten is geen slordigheid maar het signaal waarop
    bouw_pool() de doelpuntenterm ongemoeid laat -- zie daar. De gemeten
    gevolgen van de alternatieven, op de stand van 23-10-2026:

      niets (nu):                     som E over de pool 648,1
      xg gevuld met waargenomen goals:                   644,1
      xg op 0 met het OUDE gewicht:                      579,5  <- stil kapot
      xg leeg met het nieuwe gewicht:                    637,0  <- dit

    Die laatste schuift midvelders omhoog op assists (Gloukh +1,05, Yegoian
    +0,73) en verdedigers omlaag op kaarten (Floranus -0,77, Alders -0,58).
    Dat is de richting die de spelregels voorschrijven, en de
    doelpuntenschatting blijft er bit voor bit buiten.

    De sleutel wordt met EIGEN norm() opgebouwd uit speler en club, net als in
    lees_spelerstats(), zodat beide bronnen op dezelfde manier matchen.
    """
    if not Path(pad).exists():
        return None
    rijen = lees(pad)
    if not rijen or "minuten" not in rijen[0]:
        return None
    laatste = max((r.get("opgehaald") or "") for r in rijen)
    uit = {}
    for r in rijen:
        if (r.get("opgehaald") or "") != laatste:
            continue
        try:
            minuten = float(r.get("minuten") or 0)
        except (TypeError, ValueError):
            continue
        if minuten <= 0:
            continue          # zonder speeltijd is elke voet per 90 zinloos
        n90 = minuten / 90.0

        def getal(kolom):
            try:
                return float(r.get(kolom) or 0)
            except (TypeError, ValueError):
                return 0.0

        club = norm_club(r.get("club", ""))
        uit[f"{norm(r.get('speler', ''))}|{norm(club)}"] = {
            "minuten_90s": n90,
            "goals_per90": getal("goals") / n90,
            "xg_per90": 0.0,
            "assists_per90": getal("assists") / n90,
            "xag_per90": 0.0,
            "gele_kaarten": getal("geel"),
            "rode_kaarten": getal("rood"),
        }
    return uit or None


def toon_selectie(basis, bank, totaal, kosten, kop="OPSTELLING"):
    """Print een opstelling onder een EXPLICIETE kop.

    `kop` bestaat omdat deze functie twee verschillende ploegen kan tonen: de
    ploeg die je NU hebt, en de ploeg NA de geadviseerde transfers. Zolang
    beide onder dezelfde kop "OPSTELLING" verschenen, waren ze in de uitvoer
    niet te onderscheiden -- en dat is precies hoe een advies ("UIT Jeff
    Hardeveld") naast een opstelling MET Hardeveld kon staan zonder dat het
    opviel (gemeld 16 oktober 2026). Een blok dat zijn eigen ploegtoestand
    niet benoemt, kan die fout stil maken.

    De standaardwaarde houdt de uitvoer van bestaande aanroepers ongewijzigd.
    """
    t = collections.Counter(s["pos"] for s in basis + bank)
    formatie = FORMATIES.get((t["V"], t["M"], t["A"]), "?")
    print(f"\n{kop}  {formatie}   verwacht {totaal:.1f} punten   kosten EUR {kosten:.2f}")
    for pos, naam in (("K", "Keeper"), ("V", "Verdediging"), ("M", "Middenveld"), ("A", "Aanval")):
        rij = [s for s in basis if s["pos"] == pos]
        for s in sorted(rij, key=lambda s: -s["E"]):
            print(f"  {naam:12s} {s['speler']:26s}{s['club']:17s}EUR {s['prijs']:.2f}  E {s['E']:5.2f}")
    print("  ---- bank (50%) ----")
    for s in sorted(bank, key=lambda s: -s["E"]):
        print(f"  {s['pos']:12s} {s['speler']:26s}{s['club']:17s}EUR {s['prijs']:.2f}  E {s['E']:5.2f}")


def main():
    p = argparse.ArgumentParser(description="CVHJ-optimalisatie")
    p.add_argument("--clubs", default="clubs.csv")
    p.add_argument("--spelers", default="spelers.csv")
    p.add_argument("--prijzen", default="prijzen.csv")
    p.add_argument("--ronde", type=int, required=True, help="komende speelronde")
    p.add_argument("--transfers", default="3",
                   help="aantal transfers, of 'auto' (3 bij een periodestart, anders 1)")
    p.add_argument("--perioden", default="perioden.csv",
                   help="periodegrenzen; leeg bestand = geen periodelogica")
    p.add_argument("--toon-pool", type=int, default=0, help="top N van de hele markt")
    p.add_argument("--venster", type=int, default=6, help="hoeveel ronden vorm meetellen")
    p.add_argument("--min-minuten", type=int, default=60, help="drempel om in de pool te komen")
    p.add_argument("--programma", default="programma.csv",
                   help="programma van de komende ronde (scrape_programma.py)")
    p.add_argument("--selectie", default="selectie.csv",
                   help="huidige vijftien; valt terug op het blok onderin")
    p.add_argument("--afwezigen", default="afwezigen.csv",
                   help="geblesseerden en geschorsten van de opstellingspagina's "
                        "(scrape_eredivisie.py); ontbreekt het, dan blijft alleen "
                        "de blessurevlag uit prijzen.csv over")
    p.add_argument("--afwezigen-max-dagen", type=int, default=4,
                   help="waarschuw als afwezigen.csv ouder is dan dit; een oude "
                        "lijst sluit herstelde spelers uit")
    p.add_argument("--seizoen", default="spelers_seizoen.csv",
                   help="seizoensmomentopname; terugval voor assists en kaarten als "
                        "spelerstats.csv ontbreekt (bevat geen verwachte goals)")
    p.add_argument("--opstellingen", default="opstellingen.csv",
                   help="vermoedelijke opstellingen; wordt gebruikt om te MELDEN wie "
                        "zijn basisplaats lijkt te zijn verloren, niet om te rekenen")
    # --xg en --fbref blijven als alias werken: het bestand heette eerder zo.
    # Het BESTANDSFORMAAT is nooit veranderd, alleen de naam -- stats_pad()
    # vindt een oude xg.csv of fbref.csv vanzelf nog.
    p.add_argument("--stats", "--xg", "--fbref", dest="xg", default="spelerstats.csv",
                   help="assists/kaarten van scrape_statistieken.py; ontbreekt het, dan "
                        "draait dit script zoals vóór stap 5")
    p.add_argument("--json", metavar="BESTAND",
                   help="besluit machineleesbaar wegschrijven")
    a = p.parse_args()

    # Waar de invoer vandaan komt gaat mee naar besluit.json. De terugval op
    # de hardgecodeerde waarden uit september staat hier al jaren, maar was
    # alleen in het log zichtbaar -- en de mail zag er daarna volstrekt
    # normaal uit. Zie notify.blokkerende_waarschuwingen().
    bron_programma, bron_selectie = "bestand", "bestand"
    programma, inhaal = lees_programma(a.programma, ronde=a.ronde)
    if programma is None:
        programma, inhaal = PROGRAMMA, INHAAL
        bron_programma = "hardgecodeerd"
        print(f"LET OP: {a.programma} niet gevonden - het hardgecodeerde "
              f"PROGRAMMA onderin wordt gebruikt.")
    selectie_in = lees_selectie(a.selectie)
    if selectie_in is None:
        selectie_in = SELECTIE
        bron_selectie = "hardgecodeerd"
        print(f"LET OP: {a.selectie} niet gevonden - de hardgecodeerde "
              f"SELECTIE onderin wordt gebruikt.")
    # Nul wedstrijden is geen waarschuwing maar een stop: elke lambda wordt dan
    # 0, elke E wordt 0, en de zoeker levert een opgewekt advies op basis van
    # niets. multi_periode.py stopt hier al om dezelfde reden.
    if not programma and not inhaal:
        sys.exit(f"Geen wedstrijden voor ronde {a.ronde} in {a.programma}. Zonder "
                 f"wedstrijden is elke verwachting 0 en zegt het advies niets. "
                 f"Draai eerst de scraper, of controleer de kolom `ronde`.")
    if len(programma) != 9:
        print(f"LET OP: {len(programma)} wedstrijden voor ronde {a.ronde} in het "
              f"programma, verwacht 9.")

    perioden = lees_perioden(a.perioden)
    periode, is_start, tot_volgende = periodestand(a.ronde, perioden)
    if str(a.transfers).lower() == "auto":
        if not perioden:
            sys.exit(f"--transfers auto vraagt om {a.perioden}, maar die is er niet.")
        a.transfers = 3 if is_start else 1
        print(f"--transfers auto -> {a.transfers}")
    else:
        a.transfers = int(a.transfers)

    if periode:
        if is_start:
            print(f"\n*** RONDE {a.ronde} START PERIODE {periode}: 3 TRANSFERS TOEGESTAAN ***")
            if a.transfers != 3:
                print(f"    (je draait nu met {a.transfers}; met --transfers 3 benut je ze)")
        elif tot_volgende == 1:
            print(f"\nLET OP: volgende ronde start een nieuwe periode met 3 transfers. "
                  f"Een transfer nu bewaren kan lonen.")
        elif tot_volgende:
            print(f"Periode {periode}; volgende periodestart over {tot_volgende} ronden.")

    clubrijen, spelerrijen, prijsrijen = lees(a.clubs), lees(a.spelers), lees(a.prijzen)
    aanval, verdediging, thuisvoordeel, n_obs = schat_clubratings(clubrijen)
    print(f"Clubratings uit {n_obs} wedstrijden met marktnotering "
          f"(thuisvoordeel x{math.exp(thuisvoordeel):.2f})")

    pad_xg = stats_pad(a.xg)
    fbref = lees_spelerstats(pad_xg)
    stats_soort = "spelerstats"
    if fbref is None:
        # Terugval op de seizoensmomentopname, die de scraper wel bijwerkt.
        # Die heeft geen xG, dus de doelpuntenschatting blijft ongemoeid --
        # alleen assists en kaarten komen erbij, en die droegen zonder dit
        # bestand exact nul bij. Zie stats_uit_seizoen().
        fbref = stats_uit_seizoen(a.seizoen)
        if fbref is not None:
            stats_soort = "seizoen"
            print(f"LET OP: {pad_xg} niet gevonden - assists en kaarten komen uit "
                  f"{a.seizoen} ({len(fbref)} spelers). Verwachte goals zitten daar "
                  f"niet in, dus de doelpuntenschatting blijft op het eigen venster.")
        else:
            stats_soort = "geen"
            print(f"LET OP: {pad_xg} niet gevonden en {a.seizoen} ook niet bruikbaar - "
                  f"het model draait zonder assists en kaarten. Draai "
                  f"scrape_statistieken.py of scrape_eredivisie.py.")

    afwezig, afw_opgehaald = lees_afwezigen(a.afwezigen)
    bron_afwezigen = "bestand"
    if afwezig is None:
        bron_afwezigen = "ontbreekt"
        print(f"LET OP: {a.afwezigen} niet gevonden - alleen de blessurevlag uit "
              f"prijzen.csv sluit nog spelers uit. Schorsingen worden dan niet "
              f"gezien. Draai scrape_eredivisie.py.")
    elif afw_opgehaald:
        try:
            oud = (datetime.date.today() - datetime.date.fromisoformat(afw_opgehaald)).days
        except ValueError:
            oud = None
        if oud is not None and oud > a.afwezigen_max_dagen:
            bron_afwezigen = "verouderd"
            print(f"LET OP: {a.afwezigen} is van {afw_opgehaald} ({oud} dagen oud). "
                  f"Spelers die sindsdien hersteld zijn, worden nu onterecht "
                  f"uitgesloten.")

    # De eerste speeldag van DEZE ronde, zodat een afwezige met een
    # terugkeerdatum op of voor die dag weer meedoet. Ontbreekt de datum, dan
    # blijft de uitsluiting blind -- precies zoals voorheen.
    datums = ronde_datums(clubrijen)
    peildatum = datums.get(a.ronde)
    if afwezig and not peildatum:
        print(f"LET OP: geen datum voor ronde {a.ronde} in {a.clubs} - afwezigen "
              f"worden uitgesloten zonder naar hun terugkeerdatum te kijken.")

    pool = bouw_pool(prijsrijen, spelerrijen, aanval, verdediging, thuisvoordeel,
                     programma, inhaal, laatste_ronde=a.ronde - 1,
                     venster=a.venster, min_minuten=a.min_minuten, fbref=fbref,
                     afwezig=afwezig, peildatum=peildatum)
    print(f"{len(pool)} spelers met voldoende speeltijd in de pool")
    controleer_markt(prijsrijen, pool)
    if fbref is not None:
        pool_sleutels = {f"{norm(x['speler'])}|{norm(x['club'])}" for x in pool}
        n_match = len(pool_sleutels & fbref.keys())
        print(f"  spelerstats gekoppeld: {n_match}/{len(pool)} spelers uit de pool "
              f"({pad_xg} bevat {len(fbref)} spelers)")

    geblesseerd = {norm(r["speler"]): r.get("blessure", "")
                   for r in prijsrijen if r.get("blessure")}
    selectie, ontbreekt, bijna_match, eigen_afwezig = [], [], [], []
    for naam, (club, pos, prijs) in selectie_in.items():
        x, was_bijna = koppel_speler(naam, club, pool)
        if x:
            selectie.append(x)
            if was_bijna:   # vermoedelijk dezelfde speler, vervuilde naam in prijzen.csv
                bijna_match.append((naam, x["speler"]))
        else:  # niet in de pool: dood slot, E = 0
            selectie.append({"speler": naam, "club": club, "pos": pos, "prijs": prijs,
                             "E": 0.0, "min": 0, "goals": 0, "basis": 0, "duels": 0})
            # Twee heel verschillende redenen om buiten de pool te vallen, en
            # ze onder een kop zetten geeft een misleidende melding: een
            # geschorste spits heeft juist WEL recente speeltijd. Apart dus.
            bron_afw = afwezig.get(f"{norm(naam)}|{norm(club)}") if afwezig else None
            if bron_afw:
                eigen_afwezig.append((naam, bron_afw["reden"], bron_afw["verwacht_terug"]))
            else:
                ontbreekt.append(naam)
    if bijna_match:
        print("LET OP MOGELIJKE NAAM-BUG IN prijzen.csv (automatisch gerepareerd, "
              "maar controleer de brondata):")
        for naam, gevonden in bijna_match:
            print(f"    '{naam}' (jouw selectie) <-> '{gevonden}' (marktdata, zelfde club)")
    if ontbreekt:
        print(f"Zonder recente speeltijd (E=0): {', '.join(ontbreekt)}")
    if eigen_afwezig:
        print("\nAFWEZIG IN JE SELECTIE (E=0, de zoeker wil ze er dus uit):")
        for naam, reden, terug in eigen_afwezig:
            staart = f", terug {terug}" if terug else ""
            print(f"    {naam} ({reden}{staart})")
    eigen_bless = [(n, geblesseerd[norm(n)]) for n in selectie_in if norm(n) in geblesseerd]
    if eigen_bless:
        print("\nGEBLESSEERD IN JE SELECTIE (vlag in prijzen.csv):")
        for naam, duur in eigen_bless:
            print(f"    {naam} ({duur or 'geen duur gemeld'})")

    # Vermoedelijke opstelling: alleen melden, geen getal aanraken. Zie
    # lees_opstellingen() voor waarom het percentage niet als kans meerekent.
    elf, opst_opgehaald = lees_opstellingen(a.opstellingen, a.ronde)
    bron_opstellingen = "bestand"
    if elf is None:
        bron_opstellingen = "ontbreekt"
        print(f"LET OP: {a.opstellingen} niet gevonden - er wordt niet gemeld wie "
              f"zijn basisplaats lijkt te zijn verloren. Draai scrape_eredivisie.py.")
    elif not elf:
        bron_opstellingen = "andere_ronde"
        print(f"LET OP: {a.opstellingen} bevat geen rijen voor ronde {a.ronde} - het "
              f"bestand gaat over een andere ronde en wordt niet gebruikt.")
    eigen_buiten_elf = niet_in_vermoedelijke_elf(selectie, elf)
    if eigen_buiten_elf:
        print(f"\nUIT DE VERMOEDELIJKE ELF, IN JOUW SELECTIE "
              f"(de verwachting hieronder rekent hier NIET mee):")
        for naam, club_e, b, n in eigen_buiten_elf:
            print(f"    {naam:26s}{club_e:17s}begon {b}/{n} recent, staat nu niet in "
                  f"de vermoedelijke elf")

    basis, bank, totaal = opstelling(selectie)
    toon_selectie(basis, bank, totaal, sum(s["prijs"] for s in selectie),
                  kop="OPSTELLING NU (zonder transfers)")

    if a.toon_pool:
        print(f"\nTOP {a.toon_pool} VAN DE HELE MARKT")
        for x in sorted(pool, key=lambda x: -x["E"])[:a.toon_pool]:
            print(f"  {x['speler']:26s}{x['club']:17s}{x['pos']}  EUR {x['prijs']:.2f}  "
                  f"E {x['E']:5.2f}  ({x['min']}' {x['goals']}g basis {x['basis']}/{x['duels']})")

    opties = []
    # De opstelling van de BESTE optie, om na de transferlijst te tonen. Zie het
    # blok onder deze lus; `beste_transfers` levert de opties al gesorteerd op
    # score, dus de eerste iteratie is de beste.
    beste = None
    if a.transfers:
        print(f"\nBESTE {a.transfers} TRANSFER(S)")
        for score, uit, inn, nieuw_sel in beste_transfers(selectie, pool, a.transfers):
            t = collections.Counter(x["pos"] for x in nieuw_sel)
            print(f"\n  verwacht {score:.1f}  ({FORMATIES.get((t['V'], t['M'], t['A']), '?')})"
                  f"   winst {score - totaal:+.1f}")
            for x in uit:
                print(f"    UIT  {x['speler']:26s}{x['club']:17s}EUR {x['prijs']:.2f}  E {x['E']:5.2f}")
            # Bij een speler die je GAAT KOPEN telt zijn speelhistorie niet als
            # drempel: dat hij nu niet in de vermoedelijke elf staat, wil je
            # weten of hij vorige maand veel begon of niet. Vandaar de
            # drempels op 0 hier, in plaats van de standaard uit de selectie.
            koop_buiten = {n for n, _, _, _ in niet_in_vermoedelijke_elf(
                inn, elf, min_duels=0, min_basisdeel=0.0)}
            for x in inn:
                vlag = "  << niet in de vermoedelijke elf" if x["speler"] in koop_buiten else ""
                print(f"    IN   {x['speler']:26s}{x['club']:17s}EUR {x['prijs']:.2f}  "
                      f"E {x['E']:5.2f}{vlag}")
            # `score` IS opstelling(nieuw_sel)[2] (zie beste_transfers), dus
            # basis/bank hieronder horen bij exact dat getal.
            basis_sel, bank_sel, _ = opstelling(nieuw_sel)
            if beste is None:
                beste = (nieuw_sel, basis_sel, bank_sel, score)
            opties.append({
                "verwacht": round(score, 2),
                "winst": round(score - totaal, 2),
                "formatie": FORMATIES.get((t["V"], t["M"], t["A"]), "?"),
                "uit": [{"speler": x["speler"], "club": x["club"], "pos": x["pos"],
                         "prijs": x["prijs"], "E": round(x["E"], 3)} for x in uit],
                "in": [{"speler": x["speler"], "club": x["club"], "pos": x["pos"],
                        "prijs": x["prijs"], "E": round(x["E"], 3)} for x in inn],
                # basis/bank NA de transfers. Stonden hier niet, waardoor
                # besluit.json (en dus notify.py's mail) alleen de opstelling
                # van de ploeg VOOR de transfers kende, onder "huidig". Wie de
                # mail las, zag een advies zonder de opstelling die erbij hoort.
                "basis": [{"speler": x["speler"], "club": x["club"], "pos": x["pos"],
                           "E": round(x["E"], 3)} for x in basis_sel],
                "bank": [{"speler": x["speler"], "club": x["club"], "pos": x["pos"],
                          "E": round(x["E"], 3)} for x in bank_sel],
                "selectie": [{"speler": x["speler"], "club": x["club"], "pos": x["pos"],
                              "prijs": x["prijs"]} for x in nieuw_sel]})

    # DE OPSTELLING WAAR JE NAAR HANDELT. Dit blok ontbrak, en daardoor was de
    # enige opstelling in de uitvoer die van de ploeg VOOR de transfers -- met
    # de spelers erin die het advies een paar regels hoger net had verkocht.
    # Berekend werd ze al: beste_transfers() scoort elke kandidaatploeg via
    # opstelling(). Ze werd alleen nooit getoond.
    if beste is not None:
        _sel_na, basis_na, bank_na, totaal_na = beste
        toon_selectie(basis_na, bank_na, totaal_na,
                      sum(s["prijs"] for s in _sel_na),
                      kop="OPSTELLING NA DE GEADVISEERDE TRANSFERS (dit opstellen)")

    if a.json:
        besluit = {
            "ronde": a.ronde,
            "model": "cvhj_model (eenronde-terugval)",
            "bron_programma": bron_programma,
            "bron_selectie": bron_selectie,
            "bron_afwezigen": {"status": bron_afwezigen, "opgehaald": afw_opgehaald,
                               "aantal": len({v["speler"] for v in afwezig.values()}) if afwezig else 0},
            "bron_opstellingen": {"status": bron_opstellingen, "opgehaald": opst_opgehaald,
                                  "clubs": len(elf) if elf else 0},
            "buiten_vermoedelijke_elf": [{"speler": n, "club": c, "basis": b, "duels": d}
                                         for n, c, b, d in eigen_buiten_elf],
            "stats_bron": {**stats_herkomst(pad_xg), "soort": stats_soort,
                           "spelers": len(fbref) if fbref else 0},
            "gegenereerd": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
            "transfers_toegestaan": a.transfers,
            "periode": periode,
            "periodestart": is_start,
            "ronden_tot_volgende_periode": tot_volgende,
            "huidig": {
                "verwacht": round(totaal, 2),
                "kosten": round(sum(x["prijs"] for x in selectie), 2),
                "basis": [{"speler": x["speler"], "club": x["club"], "pos": x["pos"],
                           "E": round(x["E"], 3)} for x in basis],
                "bank": [{"speler": x["speler"], "club": x["club"], "pos": x["pos"],
                          "E": round(x["E"], 3)} for x in bank]},
            "zonder_speeltijd": ontbreekt,
            "afwezig_in_selectie": [{"speler": n, "reden": rd, "terug": t}
                                    for n, rd, t in eigen_afwezig],
            "bijna_match": [{"selectie": naam, "marktdata": gevonden} for naam, gevonden in bijna_match],
            "geblesseerd_in_selectie": [{"speler": n, "duur": d} for n, d in eigen_bless],
            "programma": [{"thuis": h, "uit": u} for h, u in programma],
            "inhaal": sorted(inhaal),
            "pool_grootte": len(pool),
            "opties": opties,
            "advies": opties[0] if opties else None}
        Path(a.json).write_text(
            __import__("json").dumps(besluit, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nbesluit -> {a.json}")


# ==================== WEKELIJKS AANPASSEN ====================================
# Programma van de komende ronde: (thuisclub, uitclub)
PROGRAMMA = [
    ("FC Twente", "ADO Den Haag"), ("Go Ahead Eagles", "FC Groningen"),
    ("Fortuna Sittard", "Ajax"), ("SC Cambuur", "NEC"),
    ("Excelsior", "FC Utrecht"), ("sc Heerenveen", "Telstar"),
    ("PSV", "Sparta Rotterdam"), ("PEC Zwolle", "Feyenoord"),
    ("AZ", "Willem II"),
]
# Inhaalwedstrijden in dezelfde periode: club -> (tegenstander, thuis?)
INHAAL = {
    "Ajax": ("Willem II", True), "Willem II": ("Ajax", False),
}
# Huidige selectie: naam -> (club, positie, prijs)
SELECTIE = {
    "Kjetil Haug": ("Go Ahead Eagles", "K", 1.50),
    "Stijn van Gassel": ("Excelsior", "K", 1.75),
    "Ryan Flamingo": ("PSV", "V", 3.00),
    "Jeff Hardeveld": ("Telstar", "V", 2.00),
    "Deveron Fonville": ("NEC", "V", 2.00),
    "Aske Adelgaard": ("FC Twente", "V", 1.50),
    "Sekou Sylla": ("ADO Den Haag", "V", 1.50),
    "Oscar Gloukh": ("Ajax", "M", 2.75),
    "Gjivai Zechiël": ("Feyenoord", "M", 2.00),
    "Shunsuke Mito": ("Sparta Rotterdam", "M", 2.00),
    "Mohamed Ihattaren": ("Fortuna Sittard", "M", 2.00),
    "Mexx Meerdink": ("AZ", "A", 2.50),
    "David Min": ("FC Utrecht", "A", 1.75),
    "Brynjólfur Willumsson": ("FC Groningen", "A", 1.75),
    "Jacob Trenskow": ("sc Heerenveen", "A", 2.25),
}
# =============================================================================

if __name__ == "__main__":
    main()
