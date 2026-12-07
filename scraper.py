"""HVNB Regionalliga mJB 2026/27 - Datenabruf fuer die Statistik-Website.

Schreibt nach site/data/:
  tabelle.json  Tabelle laut nuLiga
  spiele.json   alle Spiele mit Ergebnis und Spielbericht-ID
  spieler.json  jeder Spieler jeder Mannschaft, ausgezaehlt aus den offiziellen Spielberichten:
                Einsaetze, Tore, 7m (Tore/Versuche), Zeitstrafen, Gelb, Rot, Trikotnummer und
                weitere Mannschaften des Vereins, in denen er in dieser Saison auf dem Bogen stand
  stand.json    Zeitpunkt des Abrufs
Spielernamen werden gekuerzt ("F. Behrendt"). Aufruf: python3 scraper.py
"""
import re, os, json, datetime
from zoneinfo import ZoneInfo
import nuliga
from nuliga import fetch, clean, short, WA

Q = "championship=HVNB+26%2F27&group=489124"   # Regionalliga MJB, Saison 26/27
LEAGUE = "RL MJB"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "site", "data")

def rows(page):
    out = []
    for tb in re.findall(r"<table.*?</table>", page, re.S):
        for r in re.findall(r"<tr.*?</tr>", tb, re.S):
            out.append(([clean(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", r, re.S)], r))
    return out

def iso(d):
    m = re.match(r"(\d\d)\.(\d\d)\.(\d{4})", d or "")
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None

# ---------- Tabelle (eine Seite)
group_html = fetch(WA + "groupPage?" + Q)
table = []
for c, _ in rows(group_html):
    if len(c) >= 10 and c[1].isdigit() and not c[0].isdigit(): c = c[1:]
    if len(c) >= 9 and c[0].isdigit() and ":" in c[6]:
        gf, ga = c[6].split(":"); pp, pm = c[8].split(":")
        table.append(dict(rank=int(c[0]), team=c[1], games=int(c[2]), w=int(c[3]), d=int(c[4]), l=int(c[5]),
                          gf=int(gf), ga=int(ga), diff=int(c[7]), pts=int(pp), ptsMinus=int(pm)))
teams = [t["team"] for t in table]

# ---------- Spielplan mit Spielbericht-IDs (eine Seite)
games, date = [], None
for c, raw in rows(fetch(WA + "groupPage?displayTyp=gesamt&displayDetail=meetings&" + Q)):
    if len(c) < 7 or c[0] == "Tag": continue
    tm = next((i for i, x in enumerate(c) if x in teams), None)
    if tm is None or tm + 1 >= len(c) or c[tm + 1] not in teams: continue
    if iso(c[1]): date = iso(c[1])
    open_date = "offen" in " ".join(c[:2])
    time = c[2] if tm >= 5 else ""
    m = re.match(r"^(\d+):(\d+)$", c[tm + 2] if tm + 2 < len(c) else "")
    played = bool(m) and m.group(0) != "0:0"
    rep = re.search(r"meetingReportHB&(?:amp;)?meeting=(\d+)", raw)
    games.append(dict(no=int(c[tm - 1]) if c[tm - 1].isdigit() else 0, date=None if open_date else date,
                      time=time.replace(" v", ""), home=c[tm], away=c[tm + 1],
                      homeGoals=int(m.group(1)) if played else None, awayGoals=int(m.group(2)) if played else None,
                      played=played, report=rep.group(1) if rep and played else None))

# ---------- Spieler aus den Spielberichten der Liga
players = {}   # (Mannschaft, voller Name) -> Werte
league_meetings = set()
for g in games:
    if not g["report"]: continue
    league_meetings.add(g["report"])
    rep = nuliga.report(g["report"])
    if not rep: continue
    for side in ("Heim", "Gast"):
        sec = rep.get(side)
        if not sec or sec["team"] not in teams: continue
        for p in sec["players"]:
            q = players.setdefault((sec["team"], p["name"]), {"team": sec["team"], "name": short(p["name"]), "nrs": {},
                    "games": 0, "goals": 0, "sevenGoals": 0, "sevenAttempts": 0, "suspensions": 0, "yellow": 0, "red": 0})
            q["games"] += 1; q["nrs"][p["nr"]] = q["nrs"].get(p["nr"], 0) + 1
            for k in ("goals", "sevenGoals", "sevenAttempts", "suspensions", "yellow", "red"): q[k] += p[k]

# ---------- Weitere Mannschaften der Vereine (Herren, A-, B-, C-Jugend)
# Teuerster Teil (eine Seite je Verein): nur bei neuen Ligaergebnissen oder spaetestens alle 6 Stunden.
NOW = datetime.datetime.now(ZoneInfo("Europe/Berlin"))
META = os.path.join(nuliga.CACHE, "meta.json")
ALSO = os.path.join(nuliga.CACHE, "also.json")
meta = json.load(open(META, encoding="utf-8")) if os.path.exists(META) else {}
fingerprint = "|".join(f"{g['report']}:{g['homeGoals']}:{g['awayGoals']}" for g in games if g["played"])
last_scan = datetime.datetime.fromisoformat(meta["clubScan"]) if meta.get("clubScan") else None
scan = (not os.path.exists(ALSO) or meta.get("fingerprint") != fingerprint
        or last_scan is None or (NOW - last_scan).total_seconds() > 6 * 3600)
also = {}      # (Mannschaft, voller Name) -> {Label: {games, goals}}
if not scan:
    also = {tuple(k.split("\t", 1)): v for k, v in json.load(open(ALSO, encoding="utf-8")).items()}
today = datetime.date.today().strftime("%d.%m.%Y")
for team, cid in (nuliga.club_ids(group_html, teams).items() if scan else []):
    all_cg = nuliga.club_games(cid, today)
    side_of = nuliga.club_side(all_cg)
    cg = [g for g in all_cg if g["meeting"] not in league_meetings and nuliga.relevant_league(g["league"])]
    for g in cg:
        rep = nuliga.report(g["meeting"])
        if not rep: continue
        sec = rep.get("Heim" if side_of.get(g["meeting"]) == "home" else "Gast")
        if not sec: continue
        label = f"{nuliga.league_label(g['league'])} ({sec['team']})"
        for p in sec["players"]:
            if (team, p["name"]) not in players: continue
            o = also.setdefault((team, p["name"]), {}).setdefault(label, {"team": label, "games": 0, "goals": 0})
            o["games"] += 1; o["goals"] += p["goals"]

if scan:
    os.makedirs(nuliga.CACHE, exist_ok=True)
    json.dump({"\t".join(k): v for k, v in also.items()}, open(ALSO, "w", encoding="utf-8"), ensure_ascii=False)
    json.dump({"clubScan": NOW.isoformat(), "fingerprint": fingerprint}, open(META, "w", encoding="utf-8"))

spieler = []
for key, q in players.items():
    q["nr"] = max(q.pop("nrs").items(), key=lambda kv: kv[1])[0]
    q["sevenMissed"] = q["sevenAttempts"] - q["sevenGoals"]
    q["alsoPlays"] = sorted(also.get(key, {}).values(), key=lambda o: -o["games"])
    spieler.append(q)
spieler.sort(key=lambda q: (-q["goals"], q["team"], q["name"]))

# ---------- Schreiben (Stand: "checked" = letzte Pruefung, "updated" = letzte Datenaenderung)
os.makedirs(OUT, exist_ok=True)
for old in ("torschuetzen", "siebenmeter", "teamstatistik", "scouting"):
    p = os.path.join(OUT, old + ".json")
    if os.path.exists(p): os.remove(p)
changed = False
for name, data in [("tabelle", table), ("spiele", games), ("spieler", spieler)]:
    path = os.path.join(OUT, name + ".json")
    text = "[\n" + ",\n".join(json.dumps(r, ensure_ascii=False) for r in data) + "\n]\n"
    old = open(path, encoding="utf-8").read() if os.path.exists(path) else None
    if old != text:
        changed = True
        open(path, "w", encoding="utf-8").write(text)
stand_path = os.path.join(OUT, "stand.json")
prev = json.load(open(stand_path, encoding="utf-8")) if os.path.exists(stand_path) else {}
stamp = NOW.strftime("%d.%m.%Y, %H:%M Uhr")
json.dump({"updated": stamp if changed or not prev.get("updated") else prev["updated"], "checked": stamp},
          open(stand_path, "w", encoding="utf-8"))
print(stamp, "-", "neue Daten" if changed else "keine Aenderung", "-", len(table), "Teams,",
      sum(g["played"] for g in games), "/", len(games), "Spiele gespielt,", len(spieler), "Spieler,",
      "Vereine geprueft" if scan else "Vereinsdaten aus Zwischenspeicher")
