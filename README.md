# Regionalliga mJB Statistik

Statistik-Website für die HVNB Regionalliga männliche B-Jugend 2026/27, Basis: TV Georgsmarienhütte.
Live: https://marcbroch.github.io/mjb-statistik/

| Datei | Zweck |
| --- | --- |
| `scraper.py` | holt Tabelle und Spielplan von nuLiga, zählt alle Spielerwerte aus den Spielberichten (PDF) aus und schreibt `site/data/*.json` |
| `nuliga.py` | Hilfsfunktionen: Abruf, PDF-Auswertung, Vereinsspiele; Zwischenspeicher in `cache/` (nicht im Repository) |
| `site/index.html` | die komplette Website (Diagramme mit d3, Prognose nach Maher-Poisson + Elo) |
| `.github/workflows/update.yml` | stündliche Prüfung bei nuLiga (jeden Tag), Veröffentlichung über GitHub Pages; Speichern im Repository nur bei neuen Daten |

Lokal: `pip install pdfplumber && python3 scraper.py && python3 -m http.server -d site`
Spielernamen werden gekürzt; die Seite ist für Suchmaschinen gesperrt.
