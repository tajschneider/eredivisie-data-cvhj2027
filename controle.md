# Controle scrape — MET WAARSCHUWINGEN

Uitgevoerd 2026-12-31. 0 fout(en), 5 waarschuwing(en), 36 controles.

## Waarschuwingen

- **clubs.csv** — ronde 15: 16/18 clubs met uitslag  
  uitgesteld duel of een gemiste wedstrijd
- **clubs.csv** — ronde 16: 16/18 clubs met uitslag  
  uitgesteld duel of een gemiste wedstrijd
- **spelers_seizoen.csv** — 1 speler(s) met minder minuten dan op 2026-12-21  
  younes-taha.minuten: 1115 -> 1114 — hooguit 15 minuten verschil en geen andere teller zakt mee, dus de bron heeft zijn speelminuten herrekend. Blokkeert niet; het model gebruikt minuten als speelfractie en een handvol op honderden verschuift die niet merkbaar
- **opstellingen.csv** — geen basiskansen (0 van 198 rijen gevuld)  
  de bron publiceert ze met tussenpozen, dus dit kan volgende run weer goed zijn. Blokkeert niet, maar het model rekent dan zonder speeltijdkans: draai scrape_eredivisie.py --debug op een opstellingspagina als het blijft staan
- **versheid** — spelers_seizoen.csv loopt achter (2026-12-28 tegen 2026-12-31)  
  normaal bij een lichte run, verdacht na een volledige

## Metingen

| Meting | Waarde |
|---|---|
| afwezigen_clubs | 18 |
| afwezigen_laatste | 66 |
| clubs_eerstvolgende_met_xg | 2 van 2 |
| clubs_eerstvolgende_ronde | 15 |
| clubs_gespeeld_met_xg | 140 van 302 |
| clubs_komend_met_xg | 40 van 40 |
| clubs_met_kansen | 342 |
| clubs_met_xg | 180 |
| clubs_rijen_met_uitslag | 302 |
| clubs_verder_vooruit_met_xg | 38 van 38 |
| clubs_verschillend | 18 |
| clubs_volledige_ronden | 15 |
| dagen_oud | 0 |
| minuten_onzichtbaar_voor_model | 0 |
| nieuwste_ophaaldatum | 2026-12-31 |
| opstellingen_clubs | 18 |
| opstellingen_kansen_gevuld | 0 |
| opstellingen_kansen_verschillend | 0 |
| prijzen_clubs | 18 |
| prijzen_goedkoopste15 | 15.0 |
| prijzen_koppelgraad | 506 van 544 (93%) |
| prijzen_spelers | 544 |
| rijen_afwezigen.csv | 1604 |
| rijen_clubs.csv | 612 |
| rijen_opstellingen.csv | 5148 |
| rijen_prijzen.csv | 544 |
| rijen_spelers.csv | 6172 |
| rijen_spelers_seizoen.csv | 8135 |
| ronderijen_ronden | 17 |
| seizoen_dalende_tellers | 0 |
| seizoen_feitcorrecties | 0 |
| seizoen_minuten_revisies | 1 |
| seizoen_momentopnamen | 16 |
| seizoen_spelers_laatste | 509 |
| spelers_met_twee_slugs | 18 |

## Alle controles

| Uitkomst | Groep | Controle |
|---|---|---|
| OK | clubs.csv | geen dubbele ronde/club |
| OK | clubs.csv | 18 verschillende clubs in het bestand |
| OK | clubs.csv | elke ronde ongeveer 18 rijen (34 ronden) |
| WAARSCHUWING | clubs.csv | ronde 15: 16/18 clubs met uitslag |
| WAARSCHUWING | clubs.csv | ronde 16: 16/18 clubs met uitslag |
| OK | clubs.csv | thuis- en uitrij spiegelen |
| OK | clubs.csv | kansen tellen op tot 100 |
| OK | clubs.csv | verwachte goals plausibel |
| OK | clubs.csv | uitslag, resultaat, ploegpunten en clean sheet rijmen |
| OK | clubs.csv | geen uitslag bij een wedstrijd in de toekomst |
| OK | clubs.csv | verwachte goals bij 2 van de 2 rijen van ronde 15, de eerstvolgende |
| OK | spelers_seizoen.csv | 509 spelers in de stand van 2026-12-28 |
| OK | spelers_seizoen.csv | 18 clubs |
| OK | spelers_seizoen.csv | tellers intern consistent |
| OK | spelers_seizoen.csv | geen dalende seizoenstotalen tussen 2026-12-21 en 2026-12-28 |
| WAARSCHUWING | spelers_seizoen.csv | 1 speler(s) met minder minuten dan op 2026-12-21 |
| OK | spelers.csv | geen dubbele ronde/speler/club |
| OK | spelers.csv | geen speeltijd onder een onbekende slug |
| OK | spelers.csv | elke rij heeft een ronde |
| OK | spelers.csv | minuten en productie per ronde plausibel |
| OK | afwezigen.csv | alle redenen bekend |
| OK | afwezigen.csv | terugkeerdatums in ISO-vorm |
| OK | opstellingen.csv | 18 clubs |
| OK | opstellingen.csv | elke club 11 basisspelers |
| OK | opstellingen.csv | basiskansen tussen 0 en 100 |
| WAARSCHUWING | opstellingen.csv | geen basiskansen (0 van 198 rijen gevuld) |
| OK | opstellingen.csv | basiskansen varieren: niet gemeten bij 0 gevulde kans(en), deze toets heeft er 50 nodig |
| OK | prijzen.csv | 544 spelers in de lijst |
| OK | prijzen.csv | 18 clubs |
| OK | prijzen.csv | vier posities in het Engels |
| OK | prijzen.csv | prijzen in een plausibel bereik |
| OK | prijzen.csv | geen dubbele speler_id |
| OK | prijzen.csv | vijftien goedkoopste spelers kosten 15.00 |
| OK | prijzen.csv | 506 van de 544 prijsrijen koppelt aan een gescrapete speler (93%) |
| OK | versheid | nieuwste gegevens zijn 0 dag(en) oud |
| WAARSCHUWING | versheid | spelers_seizoen.csv loopt achter (2026-12-28 tegen 2026-12-31) |
