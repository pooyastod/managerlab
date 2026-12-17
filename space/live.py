"""Live hot-seat layer: rebuilds the current season from Wikipedia and applies the sacking model, with no database.

Sources (fetched politely from the Wikipedia API, CC BY-SA 4.0, revision ids kept):
  * each league's 2026-27 season article ("2026–27 Premier League"): the "Personnel" table names every club's manager;
  * the same article, or its "<season> <league> table" template, holds every played result as match_HOME_AWAY=score.
Neither has match dates, so the season is rebuilt from weekly revisions: a result's week is the first weekly revision it
appears in, and the manager in charge is the one named at the start of that week. Then, for every club: table, points
against expectation (pre-season strengths of both sides), last five, tenure, and the model's chance that the manager is gone
within the next five league games.

Frozen inputs, from the managerlab database and research (data/live_base.json): pre-season strengths, the clubs' managers
at the end of 2025-26 with their record and tenure, managers' earlier records, recent appointments per club, the model.
Run locally:  python live.py   (prints the hot seat per league)
"""
import datetime as dt, json, math, pathlib, re, time, unicodedata, urllib.parse, urllib.request

HERE = pathlib.Path(__file__).resolve().parent
DATA = HERE / "data" if (HERE / "data" / "live_base.json").exists() else HERE
CACHE = HERE / "cache"
API = "https://en.wikipedia.org/w/api.php"
UA = "managerlab-hot-seat/1.0 (https://github.com/pooyastod/managerlab; football research demo on Hugging Face)"
PAUSE = 1.0                                   # seconds between API requests
HORIZON = 5

LEAGUES = {"England:1": "Premier League", "England:2": "EFL Championship", "Spain:1": "La Liga",
           "Italy:1": "Serie A", "Germany:1": "Bundesliga", "France:1": "Ligue 1"}
LABEL, SEASON_START = "2026–27", dt.date(2026, 8, 3)       # first Monday of August


# ---------------------------------------------------------------- fetching
_last = [0.0]


def _api(params):
    params = dict(params, format="json", formatversion="2", maxlag="5")
    url = API + "?" + urllib.parse.urlencode(params)
    for i in range(6):
        wait = PAUSE - (time.time() - _last[0])
        if wait > 0: time.sleep(wait)
        _last[0] = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"})
            return json.loads(urllib.request.urlopen(req, timeout=60).read().decode("utf-8"))
        except Exception as e:                       # network hiccup, 429 or maxlag: back off and retry
            time.sleep(5 * (i + 1))
    raise RuntimeError("Wikipedia API not reachable")


def revision_at(title, when):
    """the page's latest revision at or before `when` (UTC datetime) -> (revid, timestamp, wikitext) or None"""
    key = CACHE / re.sub(r"[^\w.-]", "_", title) / (when.strftime("%Y%m%dT%H") + ".json")
    if key.exists():
        return tuple(json.loads(key.read_text())) or None
    j = _api(dict(action="query", prop="revisions", titles=title, rvprop="ids|timestamp|content", rvslots="main",
                  rvlimit=1, rvdir="older", rvstart=when.strftime("%Y-%m-%dT%H:%M:%SZ")))
    pages = j.get("query", {}).get("pages", [])
    out = None
    if pages and "revisions" in pages[0]:
        r = pages[0]["revisions"][0]
        out = (r["revid"], r["timestamp"], r["slots"]["main"]["content"])
    if when < dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=2):      # past weeks never change: keep them
        key.parent.mkdir(parents=True, exist_ok=True); key.write_text(json.dumps(out or []))
    return out


# ---------------------------------------------------------------- parsing
def strip_refs(t):
    t = re.sub(r"<ref[^>]*/>", "", t)
    t = re.sub(r"<ref[^>]*>.*?</ref>", "", t, flags=re.S)
    t = re.sub(r"<!--.*?-->", "", t, flags=re.S)
    t = re.sub(r"\{\{\s*sortname\s*\|([^|}]*)\|([^|}]*)[^}]*\}\}", lambda m: f"[[{m.group(1).strip()} {m.group(2).strip()}]]", t, flags=re.I)
    for _ in range(3):                                 # unwrap {{nobreak|x}} / {{nowrap|x}}, innermost first
        t = re.sub(r"\{\{\s*(?:nobreak|nowrap|nobr)\s*\|((?:[^{}]|\{\{[^{}]*\}\})*)\}\}", r"\1", t, flags=re.I)
    return t


def fold(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\(.*?\)", " ", s)
    return re.sub(r"[^a-z]+", " ", s).strip()


SCORE = re.compile(r"^\s*(?:\[\[[^\]|]*\|)?\s*(\d+)\s*[–\-−]\s*(\d+)")


def parse_results(text):
    """-> names {abbr: wiki link}, results {(home_abbr, away_abbr): (home_goals, away_goals)}"""
    t = strip_refs(text)
    names = {m.group(1): m.group(2).strip() for m in re.finditer(r"\|\s*name_([^\s=|]+)\s*=\s*\[\[([^\]|]+)(?:\|[^\]]*)?\]\]", t)}
    res = {}
    for m in re.finditer(r"\|\s*match_([^\s=|_]+)_([^\s=|]+)\s*=\s*([^\n|]*(?:\|[^\n|=]*\]\])?)", t):
        s = SCORE.match(m.group(3))
        if s and m.group(1) in names and m.group(2) in names:
            res[(m.group(1), m.group(2))] = (int(s.group(1)), int(s.group(2)))
    return names, res


def _section(t, word):
    m = re.search(r"^(=+)\s*" + word + r"[^\n]*?=+\s*$", t, flags=re.M | re.I)
    if not m: return ""
    rest = t[m.end():]
    nxt = re.search(r"^={2,%d}[^=]" % len(m.group(1)), rest, flags=re.M)
    return rest[: nxt.start()] if nxt else rest


def _cells(row):
    """split one wikitable row into cell texts (attributes before a single | removed)"""
    cells = []
    for line in row.split("\n"):
        if line.startswith(("|", "!")) and not line.startswith(("|-", "|}", "|+")):
            parts = re.split(r"\|\||!!", line[1:])
            cells.extend(parts)
        elif cells:
            cells[-1] += "\n" + line
    out = []
    for c in cells:
        depth, cut = 0, None
        for i, ch in enumerate(c):                     # attribute separator: a single | outside [[ ]] and {{ }}
            if c[i:i + 2] in ("[[", "{{"): depth += 1
            elif c[i:i + 2] in ("]]", "}}"): depth -= 1
            elif ch == "|" and depth == 0 and c[i:i + 2] != "||":
                cut = i; break
        out.append((c[cut + 1:] if cut is not None and "=" in c[:cut] else c).strip())
    return out


def _span(cell_raw, what):
    m = re.search(what + r'\s*=\s*"?(\d+)', cell_raw)
    return int(m.group(1)) if m else 1


def _is_header(row):
    lines = [l for l in row.split("\n") if l.strip() and not l.startswith(("{|", "|+"))]
    return bool(lines) and all(l.startswith("!") for l in lines)


def parse_personnel(text):
    """-> list of (team, manager name, interim?) from the season article's Personnel table"""
    sec = strip_refs(_section(text, "Personnel"))
    m = re.search(r"\{\|.*?\n\|\}", sec, flags=re.S)
    if not m: return []
    rows = re.split(r"\n\|-[^\n]*", m.group(0)[:-2])
    col = None
    for r in rows:                                   # first header row: the manager column, counting colspans before it
        if not _is_header(r): continue
        pos = 0
        for line in (l for l in r.split("\n") if l.startswith("!")):
            for raw in line[1:].split("!!"):
                if re.search(r"manager|head coach|\bcoach", raw.split("|")[-1], flags=re.I):
                    col = pos; break
                pos += _span(raw, "colspan")
            if col is not None: break
        break
    if col is None: return []
    out = []
    for r in rows:
        if _is_header(r) or not re.search(r"^\|", r, flags=re.M): continue
        c = _cells("\n".join(l for l in r.split("\n") if not l.startswith("{|")))
        if len(c) <= col: continue
        team, mgr = c[0], c[col]
        links = re.findall(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", mgr)
        first = (links[0][1] or links[0][0]) if links else re.sub(r"\{\{[^}]*\}\}", "", mgr).split("&")[0].split("<br")[0]
        interim = bool(re.search(r"interim|caretaker", mgr, flags=re.I))
        tl = re.findall(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", team)
        team_txt = tl[0][0] if tl else re.sub(r"\{\{[^}]*\}\}|'{2,3}", "", team).strip()
        out.append((team_txt, re.sub(r"\s*\(.*?\)\s*$", "", first).strip(), interim))
    return out


# ---------------------------------------------------------------- base and model
def load_base():
    return json.loads((DATA / "live_base.json").read_text())


def xpts(own, opp, home, h, ol):
    mu_home = h + own - opp if home else h + opp - own
    sig = lambda x: 1 / (1 + math.exp(-x))
    pa, pad = sig(ol["c1"] - ol["b"] * mu_home), sig(ol["c2"] - ol["b"] * mu_home)
    p_win = 1 - pad if home else pa
    return 3 * p_win + (pad - pa)


def hazard(f, M):
    z = M["coef"]["const"] + sum(M["coef"][k] * (f[k] - M["mean"][k]) / M["sd"][k] for k in M["features"])
    return 1 / (1 + math.exp(-z))


# ---------------------------------------------------------------- season rebuild
def mondays(until):
    d = SEASON_START
    while d <= until:
        yield dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc)
        d += dt.timedelta(days=7)


def snapshots(lg, base, now=None, fetch=None):
    """weekly (Monday 00:00 UTC) revisions of the league's pages since the season started, plus the latest, parsed"""
    fetch = fetch or revision_at
    now = now or dt.datetime.now(dt.timezone.utc)
    clubs = {c["club_id"]: c for c in base["clubs"] if c["league"] == lg}
    by_link = {fold(c["wiki_link"]): c["club_id"] for c in clubs.values()}
    by_link.update({fold(c["wiki_name"]): c["club_id"] for c in clubs.values()})
    by_link.update({fold(c["name"]): c["club_id"] for c in clubs.values()})
    art = f"{LABEL} {LEAGUES[lg]}"
    times = list(mondays(now.date())) + [now]
    snaps = []
    res_title = None
    for w in times:
        a = fetch(art, w)
        if a is None: continue
        if res_title is None:
            res_title = art if re.search(r"\|\s*name_[^\s=|]+\s*=", a[2]) else f"Template:{art} table"
        r = a if res_title == art else fetch(res_title, w)
        if r is None: continue
        names, results = parse_results(r[2])
        pers = parse_personnel(a[2])
        def cid(x):
            k = fold(x)
            if k in by_link: return by_link[k]
            hits = [v for kk, v in by_link.items() if kk and (kk in k or k in kk)]
            return hits[0] if len(set(hits)) == 1 else None
        ab = {a_: cid(l) for a_, l in names.items()}
        res = {(ab[h], ab[a_]): s for (h, a_), s in results.items() if ab.get(h) and ab.get(a_)}
        mg = {}
        for team, name, interim in pers:
            c = cid(team)
            if c: mg[c] = (name, interim)
        snaps.append(dict(t=w, revs=(a[0], r[0]), res=res, mgr=mg, unmapped=[l for a_, l in names.items() if not ab.get(a_)]))
    return snaps, art, res_title


def build_league(lg, base, now=None, fetch=None, log=print):
    snaps, art, res_title = snapshots(lg, base, now, fetch)
    if not snaps:
        return None
    M, B = base["model"], base
    country, tier = lg.split(":"); tier = int(tier)
    clubs = {c["club_id"]: c for c in B["clubs"] if c["league"] == lg}
    mgr_by_name = {}
    for m in B["managers"]:
        mgr_by_name.setdefault(fold(m["name"]), m)
    # matches: week first seen and manager at the start of that week
    first, prev_mgr = {}, {}
    hist = []
    for i, s in enumerate(snaps):
        for k in s["res"]:
            if k not in first: first[k] = i
    latest = snaps[-1]
    matches = []
    for (h, a_), i in first.items():
        sc = latest["res"].get((h, a_)) or snaps[i]["res"][(h, a_)]
        before = snaps[i - 1]["mgr"] if i > 0 else snaps[i]["mgr"]
        for club, opp, home, gf, ga in ((h, a_, True, sc[0], sc[1]), (a_, h, False, sc[1], sc[0])):
            m = before.get(club) or snaps[i]["mgr"].get(club)
            matches.append(dict(week=i, club=club, opp=opp, home=home, gf=gf, ga=ga, mgr=m))
    nteams = len(clubs)
    h_adv = B["home_adv"].get(country, 0.38); ol = B["ologit"]
    for m in matches:
        m["pts"] = 3 if m["gf"] > m["ga"] else 1 if m["gf"] == m["ga"] else 0
        m["xp"] = xpts(clubs[m["club"]]["s_exp"], clubs[m["opp"]]["s_exp"], m["home"], h_adv, ol) + B.get("league_offset_xp", {}).get(lg, 0.0)
    exp_rank = {c: r + 1 for r, c in enumerate(sorted(clubs, key=lambda c: -clubs[c]["s_exp"]))}
    gd_a, gd_b = M["gd_to_points"]["a"], M["gd_to_points"]["b"]
    sh = M["shrink"]

    def state_at(i):
        """table and features for every club after the matches of weeks <= i"""
        upto = [m for m in matches if m["week"] <= i]
        tab = {c: dict(p=0, gd=0, gf=0) for c in clubs}
        for m in upto:
            t = tab[m["club"]]; t["p"] += m["pts"]; t["gd"] += m["gf"] - m["ga"]; t["gf"] += m["gf"]
        order = sorted(clubs, key=lambda c: (-tab[c]["p"], -tab[c]["gd"], -tab[c]["gf"]))
        pos = {c: r + 1 for r, c in enumerate(order)}
        out = {}
        for c, info in clubs.items():
            ms = sorted([m for m in upto if m["club"] == c], key=lambda m: m["week"])
            k = len(ms)
            cur = snaps[i]["mgr"].get(c)
            row = dict(club_id=c, club=info["name"], pos=pos[c], played=k, pts=sum(m["pts"] for m in ms), manager=(cur[0] if cur else None),
                       interim=bool(cur and cur[1]), exp_pos=exp_rank[c])
            if k == 0 or not cur:
                out[c] = row; continue
            xp = sum(m["xp"] for m in ms); l5 = ms[-5:]
            name = fold(cur[0])
            same_as_base = info.get("base_manager") and fold(info["base_manager"]) == name
            mine = [m for m in ms if m["mgr"] and fold(m["mgr"][0]) == name]
            # games in charge: this season's games under him, plus his earlier games at the club if he carried on from 2025-26
            run = 0
            for m in reversed(ms):
                if m["mgr"] and fold(m["mgr"][0]) == name: run += 1
                else: break
            spell_k = (info["base_spell_games"] + len(mine)) if same_as_base else run
            spell_op = ((info["base_spell_op"] if same_as_base else 0.0) + sum(m["pts"] - m["xp"] for m in (mine if same_as_base else ms[len(ms) - run:])))
            if same_as_base:
                prior, prior_n = info["base_prior"], info["base_prior_n"]
            else:
                mm = mgr_by_name.get(name)
                prior, prior_n = ((mm["op_sum"] / (mm["n"] + sh["prior"])), mm["n"]) if mm else (0.0, 0)
            new_now = 0 if same_as_base else 1
            turnover = info["starts_3y"] + len({fold(s["mgr"][c][0]) for s in snaps[: i + 1] if c in s["mgr"] and not s["mgr"][c][1]} - ({fold(info["base_manager"])} if info.get("base_manager") else set()))
            gd = sum(m["gf"] - m["ga"] for m in ms)
            f = dict(season_op=(row["pts"] - xp) / (k + sh["season"]), l5_op=sum(m["pts"] - m["xp"] for m in l5) / len(l5),
                     pos_pct=(nteams - pos[c]) / (nteams - 1), pos_gap=(nteams - pos[c]) / (nteams - 1) - (nteams - exp_rank[c]) / (nteams - 1),
                     bottom3=int(pos[c] > nteams - 3), stage=k / (2 * (nteams - 1)), early=int(k <= 5), log_tenure=math.log1p(max(spell_k, 1)),
                     new_this_season=new_now, spell_rec=spell_op / (max(spell_k, 1) + sh["spell"]), prior=prior, first_job=int(prior_n == 0),
                     turnover3=min(turnover, 5), top_flight=int(tier == 1), exp_strength=info["s_exp"])
            p = hazard(f, M)
            row.update(xpts=round(xp, 1), vs_exp=round((row["pts"] - xp) / k, 2), last5=round(f["l5_op"], 2), gd=gd, in_charge=spell_k,
                       risk5=(None if row["interim"] else round(1 - (1 - p) ** HORIZON, 4)), new_this_season=bool(new_now))
            out[c] = row
        return out

    now_state = state_at(len(snaps) - 1)
    # departures this season: the manager named changes between two weekly revisions
    departures = []
    for i in range(1, len(snaps)):
        for c in clubs:
            a0, a1 = snaps[i - 1]["mgr"].get(c), snaps[i]["mgr"].get(c)
            if a0 and a1 and fold(a0[0]) != fold(a1[0]) and not a0[1] and any(m["club"] == c and m["mgr"] and fold(m["mgr"][0]) == fold(a0[0]) for m in matches):
                st = state_at(i - 1)
                ranked = sorted([v for v in st.values() if v.get("risk5") is not None], key=lambda v: -v["risk5"])
                me = st.get(c, {})
                departures.append(dict(club=clubs[c]["name"], manager=a0[0], replaced_by=a1[0] + (" (interim)" if a1[1] else ""),
                                       week_of=snaps[i]["t"].date().isoformat(), risk5_before=me.get("risk5"),
                                       rank_before=(next((n + 1 for n, v in enumerate(ranked) if v["club_id"] == c), None)), of=len(ranked)))
    return dict(league=lg, name=LEAGUES[lg], article=art, results_page=res_title, revs=snaps[-1]["revs"], as_of=snaps[-1]["t"].isoformat(),
                weeks=len(snaps), matches=len(matches) // 2, table=sorted(now_state.values(), key=lambda r: r["pos"]),
                departures=departures, unmapped=snaps[-1]["unmapped"])


def build_all(log=print, fetch=None, now=None):
    base = load_base(); out = {}
    for lg in LEAGUES:
        try:
            out[lg] = build_league(lg, base, now=now, fetch=fetch, log=log)
            log(f"{lg}: {out[lg]['matches'] if out[lg] else 0} matches")
        except Exception as e:
            out[lg] = dict(error=repr(e)[:300]); log(f"{lg}: {e!r}")
    out["_built"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
    return out


if __name__ == "__main__":
    S = build_all()
    for lg, d in S.items():
        if lg.startswith("_") or not d or "table" not in d: print(lg, d); continue
        print(f"\n== {d['name']}  ({d['matches']} matches, as of {d['as_of'][:10]})")
        for r in sorted(d["table"], key=lambda r: -(r.get("risk5") or 0))[:6]:
            print(f"  {r['pos']:>2} {r['club']:<26} {str(r['manager']):<24} risk5 {r.get('risk5')}  vs_exp {r.get('vs_exp')}  in_charge {r.get('in_charge')}")
        for d_ in d["departures"]:
            print("  left:", d_)
