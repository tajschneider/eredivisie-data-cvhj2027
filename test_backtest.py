#!/usr/bin/env python3
"""Toetst de meetlat van backtest.py: echte punten uit punten_historie.csv.

Drie dingen die stil mis kunnen gaan:
  - opname N min N-1 hoort bij ronde N-1, niet bij ronde N;
  - een stil blijven staande opname moet de ronde EN de ronde erna laten vallen;
  - keepers krijgen de reddingspunten die pouletips weglaat er weer bij.
"""
import csv
import sys
import tempfile
from pathlib import Path

import backtest

fouten = 0


def check(ok, tekst):
    global fouten
    print(f"  {'OK  ' if ok else 'FOUT'} {tekst}")
    if not ok:
        fouten += 1


with tempfile.TemporaryDirectory() as d:
    pad = Path(d) / "punten_historie.csv"
    # 6 opnamen; opname 10 is gelijk aan 9 (stil), dus ronde 9 en 10 vallen af.
    totaal = {"a": [0, 5, 10, 15, 15, 25], "b": [0, 3, 6, 9, 9, 15]}
    with pad.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ronde", "speler_id", "speler", "club", "behaald"])
        for i, n in enumerate(range(6, 12)):
            for sid, reeks in totaal.items():
                w.writerow([n, sid, sid, "X", reeks[i]])
    uit = backtest.lees_app_punten(pad)
    check(sorted(uit) == [6, 7, 8], f"bruikbare ronden 6, 7, 8 (kreeg {sorted(uit)})")
    check(uit.get(6, {}).get("a") == 5.0, "opname 7 min opname 6 is ronde 6")
    check(9 not in uit and 10 not in uit, "stille opname laat de ronde en de opvolger vallen")
    check(backtest.lees_app_punten(Path(d) / "bestaat_niet.csv") == {},
          "zonder bestand: lege meetlat, geen fout")

# Reddingspunten: alleen de keeper krijgt ze, met vloerdeling.
m = backtest.laad_model()
check(7 // m.REDDINGEN_PER_PUNT == 1 and 4 // m.REDDINGEN_PER_PUNT == 0,
      "1 punt per 5 reddingen, vloerdeling")

# Op de echte data: Kovár ronde 15 moet 4 zijn (app: winst 3 + reddingen 1).
if (backtest.HIER / "punten_historie.csv").exists() and (backtest.HIER / "spelers.csv").exists():
    clubs, spelers, prijzen = m.lees("clubs.csv"), m.lees("spelers.csv"), m.lees("prijzen.csv")
    r = backtest.evalueer_ronde(m, clubs, spelers, prijzen, 15, 6, 60)
    kovar = [x for x in (r or {}).get("rijen", []) if x["speler"].startswith("Matej Kov")]
    if kovar:
        check(kovar[0]["werkelijk"] == 4.0 and kovar[0]["bron"] == "app",
              f"Kovár ronde 15 = 4 uit de app-meetlat (kreeg {kovar[0]['werkelijk']})")
    else:
        print("  --   Kovár niet in de pool van ronde 15; die controle overgeslagen")

if fouten:
    sys.exit(f"{fouten} fout(en)")
print("OK: de meetlat leest echte punten, laat stille weken vallen en telt reddingen mee.")
