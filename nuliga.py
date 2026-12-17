"""Hilfsfunktionen fuer nuLiga (HVNB): Seiten abrufen, Spielberichte (PDF) auslesen,
Vereinsspiele finden. Ausgewertete Spielberichte werden in cache/ zwischengespeichert,
damit jeder Bericht nur einmal geladen wird.
"""
import re, io, os, json, time, html, datetime, urllib.request, http.cookiejar
import pdfplumber

BASE = "https://hvnb-handball.liga.nu/cgi-bin/WebObjects/"
WA = BASE + "nuLigaHBDE.woa/wa/"
HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "cache")
SEASON_START = "01.07.2026"

_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
# Ehrliche Kennung als Skript. nuLiga sperrt Abrufe, die sich als Browser ausgeben ("Mozilla/5.0 ..."),
# und laesst klar erkennbare, nicht-kommerzielle Skripte durch. Nicht wieder auf eine Browser-Kennung aendern.
_opener.addheaders = [("User-Agent", "mjb-statistik/1.0 (privates, nicht-kommerzielles Vereinsprojekt)"), ("Accept", "*/*")]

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

# ---------------------------------------------------------------- Vereinszuordnung
def norm_team(name):
    """Vereinskern eines Mannschaftsnamens: 'mJSG Buxtehude/ Beckdorf II' -> 'jsgbuxtehude/beckdorf'."""
    n = re.sub(r"\s+(II|III|IV|V|VI)$", "", name.strip())
    n = re.sub(r"^[mwg](?=JSG|SG|HSG)", "", n)
    return re.sub(r"\s+", "", n).lower()

def club_side(games):
    """Je Vereinsspiel die Seite (home/away), die zum Verein gehoert: der Vereinskern, der am haeufigsten vorkommt."""
    from collections import Counter
    cnt = Counter()
    for g in games:
        cnt[norm_team(g["home"])] += 1; cnt[norm_team(g["away"])] += 1
    return {g["meeting"]: ("home" if cnt[norm_team(g["home"])] >= cnt[norm_team(g["away"])] else "away") for g in games}

def club_ids(group_html, teams):
    """Vereins-ID je Mannschaft (zwischengespeichert in cache/clubs.json)."""
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, "clubs.json")
    known = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    links = {clean(t): html.unescape(h) for h, t in re.findall(r'<a [^>]*href="([^"]*teamPortrait[^"]*)"[^>]*>(.*?)</a>', group_html, re.S)}
    for t in teams:
        if t not in known and t in links:
            cid = club_id_of("https://hvnb-handball.liga.nu" + links[t])
            if cid: known[t] = cid
    json.dump(known, open(path, "w", encoding="utf-8"), ensure_ascii=False)
    return known
