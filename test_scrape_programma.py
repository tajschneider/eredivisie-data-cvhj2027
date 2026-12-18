#!/usr/bin/env python3
"""
Regressietest voor scrape_programma.py's volgende_ronde(): welke ronde is de
eerstvolgende met een open deadline?

Het faalpatroon (december 2026): Twente-Sparta uit ronde 16 werd naar februari
verplaatst, de andere acht duels van ronde 16 waren gespeeld. volgende_ronde()
keek alleen naar de onspeelde duels, zag een aftrap in februari en gaf ronde 16
terug. Het weekadvies van 15 en 17 december rekende daardoor op dat ene duel in
plaats van op ronde 17.

    python test_scrape_programma.py

Vereist geen netwerk -- de pagina's zijn synthetisch.
"""
import sys
from datetime import datetime

from bs4 import BeautifulSoup

import scrape_programma as sp


def pagina(gespeeld, datum):
    kop = "Ajax - PSV uitslag: 2 - 1" if gespeeld else "Ajax - PSV voorbeschouwing"
    return BeautifulSoup(f"<h1>{kop}</h1><p>Speelronde 0 · {datum}</p>",
                         "html.parser")


def met_rondes(rondes):
    """rondes: {ronde: [(gespeeld, datum), ...]} -> nep match_urls/get."""
    pagina_bij = {}
    for ronde, duels in rondes.items():
        for i, (g, d) in enumerate(duels):
            pagina_bij[f"r{ronde}-{i}"] = pagina(g, d)
    sp.match_urls = lambda r: [f"r{r}-{i}" for i in range(len(rondes.get(r, [])))]
    sp.get = lambda url, *a, **k: pagina_bij[url]


def test_verplaatst_duel_houdt_ronde_niet_open():
    met_rondes({
        16: [(True, "zaterdag 12 december 2026, 18:45")] * 8
            + [(False, "zaterdag 6 februari 2027, 20:00")],
        17: [(False, "zaterdag 19 december 2026, 16:30")] * 9,
    })
    r = sp.volgende_ronde({}, 16, nu=datetime(2026, 12, 18, 12, 0))
    assert r == 17, f"verwacht ronde 17, kreeg {r}"


def test_ronde_die_nog_moet_beginnen():
    met_rondes({17: [(False, "zaterdag 19 december 2026, 16:30")] * 9})
    r = sp.volgende_ronde({}, 17, nu=datetime(2026, 12, 18, 12, 0))
    assert r == 17, f"verwacht ronde 17, kreeg {r}"


def test_lopende_ronde_zonder_uitslag_schuift_door():
    # Deadline verstreken, maar de bron heeft nog geen uitslag: bestaand gedrag.
    met_rondes({
        17: [(False, "vrijdag 18 december 2026, 20:00")] * 9,
        18: [(False, "zaterdag 9 januari 2027, 16:30")] * 9,
    })
    r = sp.volgende_ronde({}, 17, nu=datetime(2026, 12, 18, 21, 0))
    assert r == 18, f"verwacht ronde 18, kreeg {r}"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    fout = 0
    for t in tests:
        try:
            t()
            print(f"OK    {t.__name__}")
        except AssertionError as e:
            fout += 1
            print(f"FOUT  {t.__name__}: {e}")
    print(f"\n{len(tests) - fout}/{len(tests)} geslaagd")
    sys.exit(1 if fout else 0)
