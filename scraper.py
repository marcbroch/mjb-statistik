"""HVNB Regionalliga mJB 2026/27 - Daten-Scraper fuer das Statistik-Dashboard.

Holt Tabelle, Spielplan, Torschuetzen, 7m-Schuetzen und Teamstatistik von nuLiga
(hvnb-handball.liga.nu) und schreibt sie als JSON-Dateien in den Ordner data/.
Aufruf:  python3 scraper.py
Spielernamen werden aus Datenschutzgruenden gekuerzt (Jugendliga): "F. Behrendt".
"""
import re, html, json, os, urllib.request, datetime

BASE = "https://hvnb-handball.liga.nu/cgi-bin/WebObjects/nuLigaHBDE.woa/wa/"
Q = "championship=HVNB+26%2F27&group=489124"   # Regionalliga MJB, Saison 26/27
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "site", "data")

def get(path):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "Mozilla/5.0 (privates Statistik-Dashboard)"})
    return urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "ignore")

def clean(x):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip()

def rows(page):
    out = []
    for tb in re.findall(r"<table.*?</table>", page, re.S):
        for r in re.findall(r"<tr.*?</tr>", tb, re.S):
            out.append([clean(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", r, re.S)])
    return out

def num(x):
    x = (x or "").replace(",", ".").replace("%", "").strip()
    try: return float(x) if "." in x else int(x)
    except ValueError: return 0

def short(n):
    if "," in n:
        last, first = [s.strip() for s in n.split(",", 1)]
        return f"{first[:1]}. {last}"
    return n

def iso(d):  # 05.09.2026 -> 2026-09-05
    m = re.match(r"(\d\d)\.(\d\d)\.(\d{4})", d or "")
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None

# ---------- Tabelle
table = []
for c in rows(get("groupPage?" + Q)):
    if len(c) >= 10 and c[1].isdigit() and not c[0].isdigit(): c = c[1:]
    if len(c) >= 9 and c[0].isdigit() and ":" in c[6]:
        gf, ga = c[6].split(":"); pp, pm = c[8].split(":")
        table.append(dict(rank=int(c[0]), team=c[1], games=int(c[2]), w=int(c[3]), d=int(c[4]), l=int(c[5]),
                          gf=int(gf), ga=int(ga), diff=int(c[7]), pts=int(pp), ptsMinus=int(pm)))
teams = [t["team"] for t in table]

def team_of(club):  # Vereinsname in Spielerlisten -> Mannschaftsname der Tabelle
    if club in teams: return club
    for t in teams:
        if t.startswith(club) or club.startswith(t): return t
    if "Haarentor" in club: return next((t for t in teams if "TvdH" in t), club)
    return club

# ---------- Spielplan (gesamt)
games, date = [], None
for c in rows(get("groupPage?displayTyp=gesamt&displayDetail=meetings&" + Q)):
    if len(c) < 7 or c[0] == "Tag": continue
    tm = next((i for i, x in enumerate(c) if x in teams), None)   # Index Heimmannschaft
    if tm is None or tm + 1 >= len(c) or c[tm + 1] not in teams: continue
    if iso(c[1]): date = iso(c[1])
    open_date = "offen" in " ".join(c[:2])
    time = c[2] if tm >= 5 else ""
    res = c[tm + 2] if tm + 2 < len(c) else ""
    m = re.match(r"^(\d+):(\d+)$", res)
    played = bool(m) and res != "0:0"
    games.append(dict(no=num(c[tm - 1]), date=None if open_date else date, time=time.replace(" v", ""),
                      moved="v" in time.split(), home=c[tm], away=c[tm + 1],
                      homeGoals=int(m.group(1)) if played else None, awayGoals=int(m.group(2)) if played else None,
                      played=played))

# ---------- Spielerranglisten
def players(kind, cols):
    out = []
    for c in rows(get(f"groupMeetingStatistics?displayType={kind}&" + Q)):
        if c and re.match(r"^\d+\.$", c[0]):
            p = {k: (v if k in ("name", "club") else num(v)) for k, v in zip(cols, c[1:])}
            p["name"] = short(p["name"]); p["team"] = team_of(p.pop("club"))
            out.append(p)
    return out

scorers = players("playerGoals", ["name", "club", "goals", "games", "perGame"])
sevens = players("playerSevenMeterGoals", ["name", "club", "goals", "attempts", "rate", "perGame"])

# ---------- Teamstatistik
teamstats, cur = [], None
for c in rows(get("groupMeetingStatistics?displayType=groupAndTeams&" + Q)):
    if len(c) == 1 and "Spiele)" in c[0]:
        name = re.sub(r"\s*\(\d+/\d+ Spiele\)", "", c[0])
        cur = None if name.startswith("Gruppenstatistik") else {"team": name}
        if cur: teamstats.append(cur)
    elif cur and len(c) == 3 and c[0]:
        key = {"7m-Versuche": "sevenAttempts", "7m-Tore": "sevenGoals", "7m-Trefferquote": "sevenRate",
               "Zeitstrafen gesamt": "suspensions", "Gelbe Karten": "yellow", "Rote Karten": "red"}.get(c[0])
        if key: cur[key] = num(c[1])

os.makedirs(OUT, exist_ok=True)
# ---------- Gegner-Scouting (naechste Gegner des Heimteams)
import scout
HOME_TEAM = "TV Georgsmarienhütte"
scouting = scout.scout(HOME_TEAM, games, get("groupPage?" + Q), n_opp=2)

for name, data in [("scouting", scouting), ("tabelle", table), ("spiele", games), ("torschuetzen", scorers),
                   ("siebenmeter", sevens), ("teamstatistik", teamstats)]:
    with open(os.path.join(OUT, name + ".json"), "w", encoding="utf-8") as f:
        f.write("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False) for r in data) + "\n]\n")
from zoneinfo import ZoneInfo
now = datetime.datetime.now(ZoneInfo("Europe/Berlin"))
with open(os.path.join(OUT, "stand.json"), "w", encoding="utf-8") as f:
    json.dump({"updated": now.strftime("%d.%m.%Y, %H:%M Uhr")}, f)
print(datetime.datetime.now().strftime("%d.%m.%Y %H:%M"), "-", len(table), "Teams,",
      sum(g["played"] for g in games), "/", len(games), "Spiele gespielt,", len(scorers), "Torschuetzen")
