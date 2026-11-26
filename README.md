# Regionalliga mJB Statistik

Statistik-Website für die HVNB Regionalliga männliche B-Jugend 2026/27.

- **Daten:** öffentliche nuLiga-Seiten des HVNB (Tabelle, Spielplan, Torschützen, 7-Meter, Teamstatistik).
- **Aktualisierung:** automatisch jeden Sonntagabend und Montagvormittag (GitHub Actions, `.github/workflows/update.yml`). Manuell: Tab *Actions* → *Daten aktualisieren…* → *Run workflow*.
- **Website:** `site/` wird über GitHub Pages veröffentlicht.

## Aufbau

| Datei | Zweck |
| --- | --- |
| `scraper.py` | holt die Daten von nuLiga und schreibt `site/data/*.json` (Spielernamen gekürzt) |
| `dashboard/index.html` | Inhalt und Diagramme des Dashboards |
| `site_shell_*.html`, `build.py` | bauen daraus die eigenständige Seite `site/index.html` |

Lokal testen: `python3 scraper.py && python3 build.py && python3 -m http.server -d site`
