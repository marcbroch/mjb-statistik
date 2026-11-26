"""Gegner-Scouting fuer den TV Georgsmarienhuette.

Ermittelt die naechsten Gegner des Heimteams, liest alle Spielberichte (PDF) dieser
Gegner aus nuLiga und zaehlt je Spieler: Einsaetze, Tore, 7m-Tore, 7m verworfen,
Zeitstrafen, Gelbe und Rote Karten. Zusaetzlich wird geprueft, in welchen anderen
Mannschaften des Vereins (Herren, A-, B-, C-Jugend) der Spieler in dieser Saison
ebenfalls auf dem Spielberichtsbogen stand.

Ergebnis: site/data/scouting.json. Spielernamen werden gekuerzt ("T. Schade").
Bereits ausgewertete Spielberichte werden in cache/ zwischengespeichert.
"""
import re, io, os, json, time, html, datetime, urllib.request, http.cookiejar
import pdfplumber

BASE = "https://hvnb-handball.liga.nu/cgi-bin/WebObjects/"
WA = BASE + "nuLigaHBDE.woa/wa/"
HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")
SEASON_START = "01.07.2026"

_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
_opener.addheaders = [("User-Agent", "Mozilla/5.0 (privates Statistik-Dashboard)")]

def fetch(url, binary=False):
    for attempt in range(3):
        try:
            data = _opener.open(url, timeout=40).read()
            time.sleep(0.4)  # nuLiga schonen
            return data if binary else data.decode("utf-8", "ignore")
        except Exception:
            if attempt == 2: raise
            time.sleep(3)

def clean(x):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip()

def short(n):
    if "," in n:
        last, first = [s.strip() for s in n.split(",", 1)]
        return f"{first[:1]}. {last}"
    return n

LEAGUE_NAMES = [  # Abkuerzung -> lesbarer Name
    (r"^BL M$", "Bundesliga Männer"), (r"^RL M$", "Regionalliga Männer"), (r"^OL M$", "Oberliga Männer"),
    (r"^VL M$", "Verbandsliga Männer"), (r"^LL M$", "Landesliga Männer"),
    (r"MJA", "A-Jugend"), (r"MJB", "B-Jugend"), (r"MJC", "C-Jugend"),
]
LIGA_LEVEL = {"BL": "Bundesliga", "RL": "Regionalliga", "OL": "Oberliga", "VL": "Verbandsliga", "LL": "Landesliga"}

def league_label(abbr):
    a = abbr.strip()
    for pat, name in LEAGUE_NAMES[:5]:
        if re.search(pat, a): return name
    for pat, name in LEAGUE_NAMES[5:]:
        if re.search(pat, a):
            lvl = LIGA_LEVEL.get(a.split()[0], a.split()[0])
            return f"{name} {lvl}"
    return a

def relevant_league(abbr):
    a = abbr.strip()
    if "Event" in a: return False          # Freundschaftsspiele / Turniere
    return bool(re.search(r"(^|\s)(M|MJA|MJB|MJC)$", a))

def base_name(team):
    return re.sub(r"\s+(II|III|IV|V)$", "", team).strip()

# ---------------------------------------------------------------- Spielbericht
def parse_report(pdf_bytes):
    """-> {'Heim': {'team': str, 'players': [...]}, 'Gast': {...}}"""
    out, cur = {}, None
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            words = page.extract_words(keep_blank_chars=False, use_text_flow=False)
            lines = {}
            for w in words:
                lines.setdefault(round(w["top"] / 3), []).append(w)
            ordered = [sorted(v, key=lambda w: w["x0"]) for _, v in sorted(lines.items())]
            expect_team, cols, last = None, None, None
            for ln in ordered:
                text = " ".join(w["text"] for w in ln)
                if text in ("Heimmannschaft", "Gastmannschaft"):
                    expect_team = "Heim" if text.startswith("Heim") else "Gast"; cols = None; continue
                if expect_team:
                    cur = out.setdefault(expect_team, {"team": text, "players": []}); expect_team = None; continue
                if cur is None: continue
                if ln[0]["text"] == "Trikot":
                    hx = {w["text"]: (w["x0"] + w["x1"]) / 2 for w in ln}
                    xs = {w["text"]: w for w in ln}
                    cols = {
                        "name_from": xs["Name,"]["x0"] - 2, "name_to": xs["Geburtsdatum"]["x0"] - 2,
                        "vals_from": xs["Pass-Nr"]["x1"] + 4,
                        "centers": [("goals", hx["Tore"]), ("seven", hx["7M"]), ("yellow", hx["g."] + 8),
                                    ("s1", hx["1."]), ("s2", hx["2."]), ("s3", hx["3."]),
                                    ("dq", hx.get("o.B.", 9e9)), ("dq", hx.get("m.B.", 9e9))],
                    }
                    continue
                if not cols: continue
                if text.startswith(("7-Meter", "Personen", "nu.Dokument")):
                    cols = None; cur = None if text.startswith("Personen") else cur; continue
                first = ln[0]
                if re.fullmatch(r"\d{1,3}", first["text"]) and first["x0"] < cols["name_from"]:
                    name = " ".join(w["text"] for w in ln if cols["name_from"] <= w["x0"] < cols["name_to"])
                    p = {"nr": first["text"], "name": name, "goals": 0, "sevenGoals": 0, "sevenAttempts": 0,
                         "suspensions": 0, "yellow": 0, "red": 0}
                    for w in ln:
                        if w["x0"] < cols["vals_from"]: continue
                        c = (w["x0"] + w["x1"]) / 2
                        key = min(cols["centers"], key=lambda kc: abs(kc[1] - c))[0]
                        t = w["text"]
                        if key == "goals" and t.isdigit(): p["goals"] = int(t)
                        elif key == "seven" and "/" in t:
                            g, a = t.split("/"); p["sevenGoals"], p["sevenAttempts"] = int(g), int(a)
                        elif key == "yellow" and ":" in t: p["yellow"] += 1
                        elif key in ("s1", "s2", "s3") and ":" in t: p["suspensions"] += 1
                        elif key == "dq" and ":" in t: p["red"] += 1
                    cur["players"].append(p); last = p
                elif last is not None and all(cols["name_from"] <= w["x0"] < cols["name_to"] for w in ln) \
                        and not re.fullmatch(r"[A-Z]", first["text"]):
                    last["name"] = (last["name"] + " " + text).replace("- ", "-")  # umgebrochener Name
                else:
                    last = None if re.fullmatch(r"[A-Z]", first["text"]) else last
    return out

def report(meeting):
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, f"{meeting}.json")
    if os.path.exists(path):
        return json.load(open(path, encoding="utf-8"))
    pdf = fetch(BASE + f"nuLigaDokumentHBDE.woa/wa/nuDokument?dokument=meetingReportHB&meeting={meeting}", binary=True)
    if not pdf.startswith(b"%PDF"):
        return None
    data = parse_report(pdf)
    json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False)
    return data

# ---------------------------------------------------------------- Vereinsspiele
def club_games(club_id, until):
    s = fetch(WA + f"clubMeetings?club={club_id}&searchType=1&searchTimeRangeFrom={SEASON_START}"
                   f"&searchTimeRangeTo={until}&onlyHomeMeetings=false&searchMeetings=Suchen")
    games, date = [], None
    for r in re.findall(r"<tr.*?</tr>", s, re.S):
        c = [clean(x) for x in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", r, re.S)]
        if len(c) < 8 or c[0] == "Tag": continue
        if re.match(r"\d\d\.\d\d\.\d{4}", c[1]): date = c[1]
        m = re.search(r"meetingReportHB&(?:amp;)?meeting=(\d+)", r)
        if not m: continue
        games.append({"date": date, "league": c[5], "home": c[6], "away": c[7], "meeting": m.group(1)})
    return games

def club_id_of(team_portrait_url):
    s = fetch(team_portrait_url)
    m = re.search(r"clubInfoDisplay\?club=(\d+)", s)
    return m.group(1) if m else None

# ---------------------------------------------------------------- Hauptfunktion
def scout(home_team, games, group_html, league_abbr="RL MJB", n_opp=2):
    today = datetime.date.today()
    upcoming = sorted([g for g in games if not g["played"] and g["date"] and home_team in (g["home"], g["away"])
                       and g["date"] >= today.isoformat()], key=lambda g: (g["date"], g["time"]))
    portraits = {clean(t): html.unescape(h) for h, t in
                 re.findall(r'<a [^>]*href="([^"]*teamPortrait[^"]*)"[^>]*>(.*?)</a>', group_html, re.S)}
    result, seen = [], set()
    for g in upcoming:
        opp = g["away"] if g["home"] == home_team else g["home"]
        if opp in seen: continue
        seen.add(opp)
        if len(result) >= n_opp: break
        club = club_id_of("https://hvnb-handball.liga.nu" + portraits[opp]) if opp in portraits else None
        if not club: continue
        cg = club_games(club, today.strftime("%d.%m.%Y"))
        base = base_name(opp)
        players, other, n_main = {}, {}, 0
        for game in cg:
            if not relevant_league(game["league"]): continue
            rep = report(game["meeting"])
            if not rep: continue
            for side in ("Heim", "Gast"):
                sec = rep.get(side)
                if not sec: continue
                team_name = sec["team"]
                is_main = team_name == opp and game["league"] == league_abbr
                if not is_main and base_name(team_name) != base: continue
                if is_main:
                    n_main += 1
                    for p in sec["players"]:
                        q = players.setdefault(p["name"], {"name": short(p["name"]), "nrs": {}, "games": 0, "goals": 0,
                                                           "sevenGoals": 0, "sevenAttempts": 0, "suspensions": 0, "yellow": 0, "red": 0})
                        q["games"] += 1; q["nrs"][p["nr"]] = q["nrs"].get(p["nr"], 0) + 1
                        for k in ("goals", "sevenGoals", "sevenAttempts", "suspensions", "yellow", "red"): q[k] += p[k]
                else:
                    label = f"{league_label(game['league'])} ({team_name})"
                    for p in sec["players"]:
                        o = other.setdefault(p["name"], {}).setdefault(label, {"team": label, "games": 0, "goals": 0})
                        o["games"] += 1; o["goals"] += p["goals"]
        rows = []
        for full, q in players.items():
            q["nr"] = max(q.pop("nrs").items(), key=lambda kv: kv[1])[0]
            q["sevenMissed"] = q["sevenAttempts"] - q["sevenGoals"]
            q["perGame"] = round(q["goals"] / q["games"], 1) if q["games"] else 0
            q["alsoPlays"] = sorted(other.get(full, {}).values(), key=lambda o: -o["games"])
            rows.append(q)
        rows.sort(key=lambda q: (-q["goals"], -q["games"], q["name"]))
        result.append({"team": opp, "date": g["date"], "time": g["time"], "homeGame": g["home"] == home_team,
                       "gamesAnalysed": n_main, "playersUsed": len(rows), "players": rows})
    return result
