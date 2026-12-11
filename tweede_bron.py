#!/usr/bin/env python3
"""
Tweede blessurebron (blessuresenschorsingen.nl) en het wijzigingsoverzicht.

WAAROM. Pouletips was de enige bron voor afwezigen, en op 11-12-2026 bleek
die twee kanten op mis te gaan:
  - Sven Mijnans (PSV) was sinds ~5 december uit met een kuitblessure, maar
    stond niet in de scrape van 7 december. Het model rekende 8,2 punten.
  - Gjivai Zechiël (Feyenoord) stond als geblesseerd, maar speelde op 8
    december elf minuten in de Champions League. Het advies wilde hem
    verkopen.
blessuresenschorsingen.nl had beide goed: Mijnans "OUT, terug 10 jan.",
Zechiël onder "Geen blessure of schorsing bekend". robots.txt staat alles toe.

SAMENVOEGEN, per club waarvan de tweede bron gelezen is:
  - afwezig volgens een van beide          -> afwezig (bron 'pouletips',
                                              'beide' of 'bs')
  - pouletips afwezig, maar de tweede bron noemt hem EXPLICIET fit
    (onder "Geen blessure ..." of "weer beschikbaar")
                                           -> bron 'pouletips-tegengesproken';
                                              lees_afwezigen() telt hem dan
                                              als beschikbaar en meldt dat.
Een twijfelgeval of een speler die de tweede bron niet noemt, verandert niets.
Kan de tweede bron een club niet lezen, dan geldt pouletips alleen, zoals
voorheen. Een fout hier mag de pouletips-scrape nooit breken.

    python tweede_bron.py            # wijzigingsoverzicht uit afwezigen.csv
"""
import collections
import csv
import re
import sys
import unicodedata
from pathlib import Path

BS_BASE = "https://www.blessuresenschorsingen.nl"
# Clubnaam zoals in afwezigen.csv -> slug op blessuresenschorsingen.nl
BS_SLUG = {
    "ADO Den Haag": "ado-den-haag", "Ajax": "ajax", "AZ": "az",
    "Excelsior": "excelsior", "FC Groningen": "fc-groningen",
    "FC Twente": "fc-twente", "FC Utrecht": "fc-utrecht",
    "Feyenoord": "feyenoord", "Fortuna Sittard": "fortuna-sittard",
    "Go Ahead Eagles": "go-ahead-eagles", "NEC": "n.e.c.-nijmegen",
    "PEC Zwolle": "pec-zwolle", "PSV": "psv", "SC Cambuur": "sc-cambuur",
    "sc Heerenveen": "sc-heerenveen", "Sparta Rotterdam": "sparta-rotterdam",
    "Telstar": "telstar", "Willem II": "willem-ii",
}
SPELER_LINK = re.compile(r"^(?:https?://(?:www\.)?blessuresenschorsingen\.nl)?"
                         r"/([a-z0-9][a-z0-9.\-]*?)-(\d+)/?$")
LABEL = re.compile(r"^(afwezig|twijfelgeval|weer beschikbaar)\s*\(\d+\)$", re.I)
GEEN = re.compile(r"geen blessure of schorsing bekend", re.I)
MAAND = {"jan": 1, "feb": 2, "mrt": 3, "maa": 3, "apr": 4, "mei": 5, "jun": 6,
         "jul": 7, "aug": 8, "sep": 9, "okt": 10, "nov": 11, "dec": 12}
DATUM = re.compile(r"(\d{1,2})\s+([a-z]{3})[a-z]*\.?\s+(\d{4})", re.I)
TEGENGESPROKEN = "pouletips-tegengesproken"


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def datum_bs(tekst):
    """'10 jan. 2027' -> '2027-01-10', anders ''."""
    m = DATUM.search(tekst or "")
    if not m or m.group(2).lower() not in MAAND:
        return ""
    return f"{int(m.group(3)):04d}-{MAAND[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"


def reden_bs(tekst):
    t = (tekst or "").lower()
    if "schorsing" in t or "geschorst" in t:
        return "schorsing"
    if "ziek" in t:
        return "ziek"
    return "blessure"


def parse_bs_club(soup):
    """Een clubpagina -> {'afwezig': [...], 'twijfel': [...], 'fit': [...]}.

    Elke speler is een dict met speler, speler_id (slug zonder het nummer),
    reden en verwacht_terug. De sectie bepaalt de groep: de laatste kop
    ("afwezig (5)", "twijfelgeval (1)", "weer beschikbaar (2)" of "Geen
    blessure of schorsing bekend") voor de spelerslink. Spelerslinks voor de
    eerste kop (nieuws, navigatie) tellen niet mee.
    """
    groep_van = {"afwezig": "afwezig", "twijfelgeval": "twijfel",
                 "weer beschikbaar": "fit", "geen": "fit"}
    uit = {"afwezig": [], "twijfel": [], "fit": []}
    sectie, huidig, gezien = None, None, set()
    from bs4 import NavigableString, Tag
    for el in soup.descendants:
        if isinstance(el, Tag) and re.fullmatch(r"h[1-6]", el.name or ""):
            kop = " ".join(el.get_text(" ").split())
            if not (LABEL.match(kop) or GEEN.search(kop)):
                sectie, huidig = None, None   # een andere kop sluit de lijst af
            continue
        if isinstance(el, Tag) and el.name == "a":
            m = SPELER_LINK.search(el.get("href", ""))
            if m and sectie and m.group(1) not in gezien:
                gezien.add(m.group(1))
                huidig = {"slug": m.group(1), "tekst": [], "groep": groep_van[sectie]}
                uit[huidig["groep"]].append(huidig)
            continue
        if not isinstance(el, NavigableString):
            continue
        t = " ".join(str(el).split())
        if not t:
            continue
        m = LABEL.match(t)
        if m or GEEN.search(t):
            sectie = m.group(1).lower() if m else "geen"
            huidig = None
        elif huidig is not None:
            huidig["tekst"].append(t)
    for groep, spelers in uit.items():
        for s in spelers:
            delen = s.pop("tekst")
            # De naam is het tekstdeel dat woorden met de slug deelt; rol,
            # positie, status en blessure staan er ook tussen.
            slugw = set(norm(s["slug"].replace("-", " ")).split())
            naam = next((d for d in delen if set(norm(d).split()) & slugw
                         and not re.search(r"\d", d)), "")
            s["speler"] = naam or s["slug"].replace("-", " ").title()
            s["speler_id"] = s.pop("slug")
            s["reden"] = reden_bs(" ".join(delen))
            s["verwacht_terug"] = datum_bs(" ".join(delen))
            s.pop("groep")
    return uit


def haal_bs(get, clubs):
    """{club: parse_bs_club(...)} voor de clubs die te lezen waren.

    `get` is scrape_eredivisie.get. Een club die niets oplevert (geen enkele
    speler in welke groep dan ook) telt als NIET gelezen: dan is de pagina
    verbouwd, niet ineens de hele selectie verdwenen.
    """
    uit = {}
    for club in clubs:
        slug = BS_SLUG.get(club)
        if not slug:
            continue
        try:
            r = parse_bs_club(get(f"{BS_BASE}/{slug}"))
        except Exception as e:
            print(f"  {club} (tweede bron): ! {type(e).__name__}: {e}")
            continue
        if not any(r.values()):
            print(f"  {club} (tweede bron): niets gelezen   <-- CONTROLEER")
            continue
        uit[club] = r
    return uit


def _sleutels(r):
    return {norm(r.get("speler_id", "").replace("-", " ")), norm(r.get("speler", ""))} - {""}


def voeg_samen(pt_rijen, bs, opgehaald):
    """pouletips-rijen + tweede bron -> rijen met kolom `bron`. Zie de module-uitleg."""
    uit = []
    per_club = collections.defaultdict(list)
    for r in pt_rijen:
        per_club[r["club"]].append(r)
    for club in sorted(set(per_club) | set(bs)):
        pt = per_club.get(club, [])
        b = bs.get(club)
        if b is None:
            uit += [dict(r, bron="pouletips") for r in pt]
            continue
        afw = {k: s for s in b["afwezig"] for k in _sleutels(s)}
        fit = {k for s in b["fit"] for k in _sleutels(s)}
        gedekt = set()
        for r in pt:
            ks = _sleutels(r)
            treffer = next((afw[k] for k in ks if k in afw), None)
            if treffer:
                gedekt |= _sleutels(treffer)
                rij = dict(r, bron="beide")
                if not rij.get("verwacht_terug"):
                    rij["verwacht_terug"] = treffer["verwacht_terug"]
            elif ks & fit:
                rij = dict(r, bron=TEGENGESPROKEN)
            else:
                rij = dict(r, bron="pouletips")
            uit.append(rij)
        ref = pt[0] if pt else {}
        for s in b["afwezig"]:
            if _sleutels(s) & gedekt:
                continue
            uit.append({"opgehaald": opgehaald, "club": club, "speler": s["speler"],
                        "speler_id": s["speler_id"], "reden": s["reden"],
                        "verwacht_terug": s["verwacht_terug"],
                        "tegenstander": ref.get("tegenstander", ""),
                        "datum": ref.get("datum", ""), "bron": "bs"})
    return uit


# ------------------------------------------------------- wijzigingsoverzicht
def overzicht(rijen, eigen=()):
    """Tekstregels: wat er veranderde tussen de laatste twee runs.

    `eigen` zijn spelersnamen uit je eigen elf; die krijgen een eigen blok,
    want daar kost een gemiste melding een ronde.
    """
    runs = sorted({r.get("opgehaald", "") for r in rijen} - {""})
    if not runs:
        return ["Geen afwezigen in het bestand."]
    nu_d, vorig_d = runs[-1], (runs[-2] if len(runs) > 1 else None)

    def run(d):
        return {(r["club"], norm(r["speler"])): r for r in rijen
                if r.get("opgehaald") == d and r.get("bron") != TEGENGESPROKEN}

    nu, vorig = run(nu_d), (run(vorig_d) if vorig_d else {})
    weg = [r for r in rijen if r.get("opgehaald") == nu_d and r.get("bron") == TEGENGESPROKEN]
    fmt = lambda r: (f"{r['speler']} ({r['club']}, {r.get('reden', '')}"
                     + (f", terug {r['verwacht_terug']}" if r.get("verwacht_terug") else "")
                     + ")")
    regels = [f"Blessureoverzicht {nu_d} (vorige run: {vorig_d or '-'}), "
              f"{len(nu)} afwezig"]

    def blok(kop, lijst):
        if lijst:
            regels.append(f"\n{kop} ({len(lijst)}):")
            regels.extend(f"  - {x}" for x in lijst)

    blok("Nieuw afwezig", [fmt(nu[k]) for k in sorted(set(nu) - set(vorig))])
    blok("Weer beschikbaar", [fmt(vorig[k]) for k in sorted(set(vorig) - set(nu))])
    blok("Terugkeerdatum gewijzigd",
         [f"{nu[k]['speler']} ({k[0]}): {vorig[k].get('verwacht_terug') or '?'} -> "
          f"{nu[k].get('verwacht_terug') or '?'}" for k in sorted(set(nu) & set(vorig))
          if (nu[k].get("verwacht_terug") or "") != (vorig[k].get("verwacht_terug") or "")])
    blok("Alleen in de tweede bron (pouletips mist ze)",
         [fmt(r) for r in nu.values() if r.get("bron") == "bs"])
    blok("Pouletips zegt afwezig, tweede bron zegt fit -> telt als beschikbaar",
         [fmt(r) for r in weg])
    if eigen:
        afw = {norm(r["speler"]): r for r in nu.values()}
        blok("Jouw elf", [f"{n}: " + (f"AFWEZIG, {fmt(afw[norm(n)])}" if norm(n) in afw
                                       else "geen melding") for n in eigen])
    return regels


def eigen_elf(pad="eigen_elf.csv"):
    p = Path(pad)
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8") as f:
        rijen = list(csv.DictReader(f))
    if not rijen:
        return []
    laatste = max(int(r["ronde"]) for r in rijen if r.get("ronde", "").isdigit())
    return [r["speler"] for r in rijen if r.get("ronde") == str(laatste)]


def main():
    pad = Path(sys.argv[1] if len(sys.argv) > 1 else "afwezigen.csv")
    with open(pad, newline="", encoding="utf-8") as f:
        rijen = list(csv.DictReader(f))
    print("\n".join(overzicht(rijen, eigen_elf())))


if __name__ == "__main__":
    main()
