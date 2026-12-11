"""Cup and European-trophy winners 1990-91 onwards from Wikipedia finals lists (data/raw/wikipedia_finals/*.html, CC BY-SA 4.0, see MANIFEST.json for page + date).
Step 1 parse  -> data/processed/research/cup_winners_wikipedia.csv   (every winner row, auditable)
Step 2 load   -> trophies (source 'wikipedia_finals').  Seasons whose final is already in the match data (derived_cup_finals) are not duplicated.
Club: exact/normalised name inside the winner's country, then the reviewed MANUAL map; unresolved names that resemble an existing club are NOT created (listed in
data/processed/research/cup_winners_unmatched.csv); other unresolved clubs are created.  Manager: only when ONE head coach is attributed on both of two dates around the
(approximate) final date, at HIGH/MEDIUM/VERIFIED level; otherwise NULL. Finals have no exact dates in the lists: May 31 end of season (League Cup: end of March).
Run: python -m ingestion.cup_winners"""
import io, re, sys, csv, pathlib, collections
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from processing.normalize_clubs import norm
from processing.manager_match_mapping import attribute
from ingestion.cups_loader import build_index, resolve, MANUAL, COVERED, FUZZY_CUT

MANUAL.update({"Bayern Munich": "Bayern Munchen", "Zenit Saint Petersburg": "Zenit St Petersburg", "Inter Milan": "Inter", "Milan": "AC Milan", "Barcelona": "FC Barcelona", "Marseille": "Olympique Marseille",
               "Paris Saint-Germain": "Paris SG", "Atlético Madrid": "Atletico Madrid", "Borussia Dortmund": "Borussia Dortmund", "Sevilla": "FC Sevilla",
               "Monaco": "AS Monaco", "Nice": "OGC Nice", "Lyon": "Olympique Lyon", "Strasbourg": "RC Strasbourg", "Bordeaux": "Girondins Bordeaux", "Guingamp": "EA Guingamp",
               "Zaragoza": "Real Zaragoza", "Espanyol": "Espanyol Barcelona", "Mallorca": "RCD Mallorca", "Roma": "AS Roma", "Vicenza": "Vicenza Calcio"})
RAW = ROOT / "data/raw/wikipedia_finals"; OUT = ROOT / "data/processed/research"
PAGES = {  # slug -> (competition name, country or None, competition type, date of the final used for attribution (month, day, year offset))
    "ucl": ("UEFA Champions League", None, "continental", (5, 31)), "uel": ("UEFA Europa League", None, "continental", (5, 31)),
    "cwc": ("UEFA Cup Winners' Cup", None, "continental", (5, 15)), "uecl": ("UEFA Conference League", None, "continental", (5, 31)),
    "facup": ("FA Cup", "England", "domestic_cup", (5, 31)), "eflcup": ("EFL Cup", "England", "league_cup", (3, 31)),
    "dfb": ("DFB-Pokal", "Germany", "domestic_cup", (5, 31)), "coppa": ("Coppa Italia", "Italy", "domestic_cup", (5, 31)),
    "copa": ("Copa del Rey", "Spain", "domestic_cup", (5, 31)), "cdf": ("Coupe de France", "France", "domestic_cup", (5, 31))}
CTRY = {"West Germany": "Germany", "East Germany": "Germany", "Scotland": "Scotland", "Wales": "England", "Soviet Union": "Russia", "Yugoslavia": "Serbia", "Czechoslovakia": "Czech Republic",
        "Netherlands": "Netherlands", "Holland": "Netherlands", "Serbia and Montenegro": "Serbia", "FR Yugoslavia": "Serbia", "Russia": "Russia"}
STRIP = re.compile(r"\[[^\]]*\]|[*†‡§]|\(.*?\)")

def _flat(cols):
    out = []
    for c in cols:
        if isinstance(c, tuple): c = c[0]
        out.append(re.sub(r"\[[^\]]*\]", "", str(c)).strip())
    return out

def _season(v):
    s = str(v); m = re.search(r"(\d{4})\s*[–-]\s*(\d{2,4})", s)
    if m: return int(m.group(1))
    m = re.match(r"\s*(\d{4})\b", s) or re.match(r"\s*\d{1,2}\s+[A-Za-z]+\s+(\d{4})\b", s)
    return int(m.group(1)) - 1 if m else None          # a single calendar year = the season that ended in that year

def parse(slug):
    f = RAW / f"{slug}.html"
    if not f.exists(): return []
    rows = []
    for d in pd.read_html(io.StringIO(f.read_text(encoding="utf-8"))):
        d = d.copy(); d.columns = _flat(d.columns); cols = list(d.columns)
        sc = next((c for c in cols if c.lower().startswith(("season", "year", "date", "final"))), None)
        wc = next((c for c in cols if c.lower() in ("winners", "winner", "winning team", "winning club", "champions", "cup winners")), None)
        if not sc or not wc: continue
        cc = next((c for c in cols[: cols.index(wc) + 1] if c.lower().startswith(("country", "nation"))), None)
        seen = set()
        for r in d.itertuples(index=False):
            rec = dict(zip(cols, r)); y = _season(rec.get(sc))
            w = re.sub(r"[#^+\s]+$", "", re.sub(r"\s*\(\d+\)\s*$", "", STRIP.sub("", str(rec.get(wc, ""))))).strip()
            if y is None or not re.search(r"[A-Za-z]{3}", w) or w.lower() == "nan" or len(w) > 40 or y in seen or y < 1990: continue
            seen.add(y)
            c = STRIP.sub("", str(rec.get(cc, ""))).strip() if cc else ""
            rows.append(dict(slug=slug, season=y, winner=w, winner_country=CTRY.get(c, c) if c and c.lower() != "nan" else ""))
    return rows

def main(eng=None):
    from rapidfuzz import fuzz, process
    if eng is None:
        from database.connection import engine as eng
    OUT.mkdir(parents=True, exist_ok=True); allrows = [r for s in PAGES for r in parse(s)]
    pd.DataFrame(allrows).to_csv(OUT / "cup_winners_wikipedia.csv", index=False)
    print(f"parsed {len(allrows)} winner rows from {len({r['slug'] for r in allrows})} pages -> cup_winners_wikipedia.csv")
    unmatched = collections.Counter(); stats = collections.Counter()
    with eng.begin() as c:
        c.execute(text("""INSERT INTO data_sources(source_name,source_url,license,collection_date,reliability_notes)
            SELECT 'wikipedia_finals','https://en.wikipedia.org (finals lists, see data/raw/wikipedia_finals/MANIFEST.json)','CC BY-SA 4.0',CURRENT_DATE,'Winner per season only; no exact final date, manager matched by appointment window around the end of the season.'
            WHERE NOT EXISTS (SELECT 1 FROM data_sources WHERE source_name='wikipedia_finals')"""))
        sid = c.execute(text("SELECT source_id FROM data_sources WHERE source_name='wikipedia_finals'")).scalar_one()
        c.execute(text("DELETE FROM trophies WHERE source_id=:s"), {"s": sid})
        al = collections.defaultdict(list)
        for r in c.execute(text("SELECT club_id, alias FROM club_aliases")): al[r.club_id].append(r.alias)
        clubs = list(c.execute(text("SELECT club_id, canonical_name, country FROM clubs")))
        idx = build_index([(r.club_id, r.canonical_name, r.country, al.get(r.club_id, [])) for r in clubs]); names = collections.defaultdict(dict)
        for r in clubs: names[r.country][r.club_id] = norm(r.canonical_name)
        have = {(r.competition_id, r.season_id) for r in c.execute(text("SELECT t.competition_id, t.season_id FROM trophies t JOIN data_sources d USING(source_id) WHERE d.source_name='derived_cup_finals'"))}
        ap = pd.read_sql(text("""SELECT appointment_id, manager_id, club_id, start_date AS start, end_date AS "end", start_precision AS start_prec, end_precision AS end_prec, role, confidence_level AS conf, source_id
            FROM manager_appointments WHERE role <> 'assistant' AND source_id IN (SELECT source_id FROM data_sources WHERE source_name IN ('lma_english_football_managers','wikidata','manual_review','wikipedia_manager_lists','wikipedia_season_articles'))"""), c, parse_dates=["start", "end"])
        from processing.open_end import with_floors
        ap = with_floors(c, ap)
        comp = {}
        for slug, (nm, ctry, typ, _) in PAGES.items():
            r = c.execute(text("SELECT competition_id FROM competitions WHERE competition_name=:n"), {"n": nm}).first()
            comp[slug] = r[0] if r else c.execute(text("INSERT INTO competitions(competition_name,country,competition_type) VALUES (:n,:c,:t) RETURNING competition_id"), {"n": nm, "c": ctry, "t": typ}).scalar_one()
        for r in allrows:
            slug = r["slug"]; nm, dom, typ, (mo, dy) = PAGES[slug]; ctry = dom or r["winner_country"] or "Unknown"
            sea = c.execute(text("INSERT INTO seasons(season_name,start_year,end_year) VALUES (:n,:a,:b) ON CONFLICT (season_name) DO UPDATE SET season_name=EXCLUDED.season_name RETURNING season_id"),
                            {"n": f"{r['season']}-{str(r['season'] + 1)[2:]}", "a": r["season"], "b": r["season"] + 1}).scalar_one()
            if (comp[slug], sea) in have: stats["already from match data"] += 1; continue
            order = [ctry] + [k for k in (COVERED | set(names)) if k != ctry]            # the list's country column is unreliable (merged cells): try every country
            cid = None
            for k in ([dom] if dom else order):
                cid, how = resolve(r["winner"], k, idx, None)
                if cid: ctry = k; break
            if cid is None:
                pool = {i: n for k in ([dom] if dom else names) for i, n in names[k].items()}
                best = process.extractOne(norm(r["winner"]), pool, scorer=fuzz.token_sort_ratio) if pool else None
                if best and best[1] >= FUZZY_CUT: unmatched[(slug, r["season"], r["winner"], ctry, pool[best[2]])] += 1; stats["needs review"] += 1; continue
                if dom: unmatched[(slug, r["season"], r["winner"], ctry, "")] += 1; stats["domestic winner not found"] += 1; continue
                cid = c.execute(text("INSERT INTO clubs(canonical_name,country) VALUES (:n,:c) RETURNING club_id"), {"n": r["winner"], "c": ctry}).scalar_one()
                idx[(ctry, norm(r["winner"]))] = cid; names[ctry][cid] = norm(r["winner"])
                c.execute(text("INSERT INTO club_aliases(club_id,alias,source_id,match_method,review_status) VALUES (:i,:a,:s,'created','auto') ON CONFLICT DO NOTHING"), {"i": cid, "a": r["winner"], "s": sid})
            end_year = r["season"] + 1; mgr = None
            fm = [x[0] for x in c.execute(text("""SELECT DISTINCT mm.manager_id FROM matches m JOIN match_managers mm ON mm.match_id=m.match_id AND mm.club_id=:k
                WHERE m.competition_id=:c AND m.season_id=:s AND m.round IN ('Final','Finals, Final') AND mm.attribution_confidence='VERIFIED'"""), {"k": int(cid), "c": comp[slug], "s": sea})]
            if len(fm) == 1: mgr = fm[0]                                             # the manager named for the final itself (Transfermarkt match record)
            g = ap[ap.club_id == cid] if mgr is None else ap.iloc[0:0]
            if len(g):
                d1 = pd.Timestamp(end_year, mo, dy); d0 = d1 - pd.Timedelta(days=45)
                rows = pd.DataFrame({"match_id": [0, 1], "date": [d0, d1], "club_id": [cid, cid]})
                res = attribute(rows, g.drop(columns="source_id")); res = res[res.confidence.isin(["HIGH", "MEDIUM"])]
                sets = [set(res[res.match_id == k].manager_id.dropna().astype(int)) for k in (0, 1)]
                if len(sets[0]) == 1 and sets[0] == sets[1]: mgr = next(iter(sets[0]))
            c.execute(text("INSERT INTO trophies(manager_id,club_id,competition_id,season_id,achievement,source_id) VALUES (:g,:k,:c,:s,'Winner (Wikipedia finals list)',:sid)"),
                      {"g": mgr, "k": int(cid), "c": comp[slug], "s": sea, "sid": sid}); stats["trophies"] += 1; stats["with manager"] += mgr is not None
    with open(OUT / "cup_winners_unmatched.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["page", "season_start", "winner_in_list", "country", "closest_existing_club"])
        for k in sorted(unmatched): w.writerow(k)
    print(dict(stats))

if __name__ == "__main__": main()
