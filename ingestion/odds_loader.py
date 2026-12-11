"""Pre-match (and, where given, closing) 1X2 betting odds from football-data.co.uk -> table match_odds, one row per league match.
Input: data/raw/football_data_uk/<season>/<code>.csv (see fetch_odds.py). Results and odds as published by the site; research use only.

Matching (nothing guessed):
  * the site's team names are mapped to our clubs from games that are unambiguous in both sources (same country and division, same day, same score,
    one candidate), accepted when one club gets >= 3 votes and >= 90% of them; names that never qualify are reported, their games skipped;
    (a name can map to two of our club records when our data keeps one club under two names, e.g. a refounded club: both are tried);
  * each row is then matched to our match with the same home and away club within 3 days;
  * scores that disagree are stored side by side in match_scores_by_source and listed. Our score is only replaced when one division-season has 10 or more
    disagreements (a sign that our source file for that season is misaligned; checked by hand for England League One 2025-26); the old score is kept.
Odds kept: the market average if the file has it (Avg*, else BbAv*), else Pinnacle (PS*), else Bet365, else the mean over every bookmaker in the row.
Probabilities = 1/odds normalised to sum to 1 (removes the bookmaker margin). Closing odds (AvgC*, else PSC*, else B365C*) are stored when present.
Idempotent.  Run: python -m ingestion.odds_loader"""
import collections, csv, pathlib, re, sys
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from ingestion.fetch_odds import LEAGUES, OUT as RAW

SRC = ("football_data_uk", "https://www.football-data.co.uk/data.php",
       "Results and betting odds per match from football-data.co.uk (copyright of the site; free for research, not redistributed). Pre-match prices: market average "
       "where available, else Pinnacle, else Bet365, else the mean of the bookmakers in the file; closing prices when given.")
PRE = [("Avg", "market average"), ("BbAv", "market average (Betbrain)"), ("PS", "Pinnacle"), ("B365", "Bet365")]
CLOSE = [("AvgC", "market average closing"), ("PSC", "Pinnacle closing"), ("B365C", "Bet365 closing")]
SCHEMA = """CREATE TABLE IF NOT EXISTS match_odds (
  match_id BIGINT PRIMARY KEY REFERENCES matches, source_id INT REFERENCES data_sources, odds_from TEXT,
  home_odds REAL, draw_odds REAL, away_odds REAL, p_home REAL, p_draw REAL, p_away REAL,
  closing_from TEXT, close_home REAL, close_draw REAL, close_away REAL, pc_home REAL, pc_draw REAL, pc_away REAL)"""


def _f(v):
    try:
        x = float(v)
        return x if x > 1.0 else None
    except (TypeError, ValueError):
        return None

def _probs(h, d, a):
    s = 1 / h + 1 / d + 1 / a
    return (1 / h) / s, (1 / d) / s, (1 / a) / s

def pick(row, cols, sets, fallback=False):
    """-> (label, h, d, a) from the first bookmaker set present in the row; with fallback, the mean price over all bookmakers."""
    for p, lab in sets:
        t = (_f(row.get(p + "H")), _f(row.get(p + "D")), _f(row.get(p + "A")))
        if all(t): return (lab,) + t
    if not fallback: return None
    trip = []
    for c in cols:
        if c.endswith("H") and not c.startswith(("FT", "HT", "Home")) and not re.search(r"(C|>|<|AH|Max|Avg|BbMx|BbAv)", c[:-1]):
            p = c[:-1]; t = (_f(row.get(p + "H")), _f(row.get(p + "D")), _f(row.get(p + "A")))
            if all(t) and min(t) > 1: trip.append(t)
    if not trip: return None
    h, d, a = (sum(x[i] for x in trip) / len(trip) for i in range(3))     # mean of the raw prices, so the bookmaker margin stays visible
    return (f"mean of {len(trip)} bookmakers", h, d, a)

def read(path):
    """Rows as dicts with date, home, away, hg, ag plus the raw columns."""
    raw = path.read_bytes().decode("latin-1").replace("\x00", "")
    lines = [l for l in raw.splitlines() if l.strip(", \t")]
    if not lines: return [], []
    rd = csv.reader(lines); hdr = [h.strip().lstrip("﻿").lstrip("ï»¿") for h in next(rd)]
    out = []
    for vals in rd:
        r = dict(zip(hdr, vals))
        home, away = r.get("HomeTeam") or r.get("Home") or r.get("HT"), r.get("AwayTeam") or r.get("Away") or r.get("AT")
        hg, ag = r.get("FTHG", r.get("HG")), r.get("FTAG", r.get("AG"))
        d = pd.to_datetime(r.get("Date", ""), dayfirst=True, errors="coerce")
        try: hg, ag = int(float(hg)), int(float(ag))
        except (TypeError, ValueError): hg = ag = None
        if not home or not away or pd.isna(d): continue
        r.update(_date=d.normalize(), _home=home.strip(), _away=away.strip(), _hg=hg, _ag=ag); out.append(r)
    return out, hdr


def main(eng=None):
    if eng is None:
        from database.connection import engine as eng
    files = sorted(RAW.glob("*/*.csv"))
    if not files: print("no files in data/raw/football_data_uk - run python -m ingestion.fetch_odds first"); return
    stats = collections.Counter(); bad_names = collections.Counter(); score_diff = []
    with eng.begin() as c:
        c.execute(text(SCHEMA))
        c.execute(text("INSERT INTO data_sources(source_name,source_url,license,collection_date,reliability_notes) SELECT :n,:u,'(c) football-data.co.uk, research use',CURRENT_DATE,:r WHERE NOT EXISTS (SELECT 1 FROM data_sources WHERE source_name=:n)"),
                  {"n": SRC[0], "u": SRC[1], "r": SRC[2]})
        sid = c.execute(text("SELECT source_id FROM data_sources WHERE source_name=:n"), {"n": SRC[0]}).scalar_one()
        c.execute(text("DELETE FROM match_odds WHERE source_id=:s"), {"s": sid})
        m = pd.read_sql(text("""SELECT m.match_id, m.match_date d, k.country, k.historical_division_level tier, s.start_year season, m.home_team_id h, m.away_team_id a,
                                m.home_score hs, m.away_score aws FROM matches m JOIN competitions k USING(competition_id) JOIN seasons s USING(season_id)
                                WHERE k.competition_type='league'"""), c, parse_dates=["d"])
        by_day = collections.defaultdict(list); by_pair = collections.defaultdict(list)
        for r in m.itertuples():
            by_day[(r.country, r.tier, r.d, r.hs, r.aws)].append(r); by_pair[(r.country, r.h, r.a)].append(r)
        # 1) read everything, 2) learn names per country from unambiguous games
        allrows = []
        for f in files:
            code = f.stem
            if code not in LEAGUES: continue
            country, tier = LEAGUES[code]
            rows, hdr = read(f); stats["rows read"] += len(rows)
            allrows += [(country, tier, hdr, r) for r in rows]
        votes = collections.defaultdict(collections.Counter)
        for country, tier, _, r in allrows:
            cand = by_day.get((country, tier, r["_date"], r["_hg"], r["_ag"]), [])
            if len(cand) == 1: votes[(country, r["_home"])][cand[0].h] += 1; votes[(country, r["_away"])][cand[0].a] += 1
        name = {}
        for k, cnt in votes.items():
            good = [cid for cid, n in cnt.most_common(3) if n >= 3]
            if good and sum(cnt[g] for g in good) / sum(cnt.values()) >= 0.9: name[k] = good
        stats["team names mapped"] = len(name)
        # 3) match rows and store odds
        out = []; seen = set(); diffs = []
        for country, tier, hdr, r in allrows:
            h, a = name.get((country, r["_home"])), name.get((country, r["_away"]))
            if h is None or a is None:
                for k in ((country, r["_home"]), (country, r["_away"])):
                    if k not in name: bad_names[k] += 1
                stats["rows with an unmapped team name"] += 1; continue
            hit = [x for hh in h for aa in a for x in by_pair.get((country, hh, aa), []) if abs((x.d - r["_date"]).days) <= 3]
            if len(hit) != 1: stats["rows with no unique match"] += 1; continue
            x = hit[0]
            if x.match_id in seen: stats["duplicate rows"] += 1; continue
            seen.add(x.match_id)
            if r["_hg"] is not None and (r["_hg"], r["_ag"]) != (x.hs, x.aws):
                stats["score disagrees with ours"] += 1; score_diff.append((country, str(x.d)[:10], r["_home"], r["_away"], f"{r['_hg']}-{r['_ag']}", f"{x.hs}-{x.aws}"))
                diffs.append(dict(m=int(x.match_id), s=sid, hs=r["_hg"], as_=r["_ag"], key=(country, tier, int(x.season)), ohs=int(x.hs), oas=int(x.aws)))
            pre = pick(r, hdr, PRE, fallback=True)
            if pre is None: stats["matched, no odds in the file"] += 1; continue
            ph, pd_, pa = _probs(*pre[1:])
            cl = pick(r, hdr, CLOSE)
            rec = dict(m=int(x.match_id), s=sid, f=pre[0], h=pre[1], d=pre[2], a=pre[3], ph=ph, pd=pd_, pa=pa, cf=None, ch=None, cd=None, ca=None, pch=None, pcd=None, pca=None)
            if cl:
                q = _probs(*cl[1:]); rec.update(cf=cl[0], ch=cl[1], cd=cl[2], ca=cl[3], pch=q[0], pcd=q[1], pca=q[2])
            out.append(rec)
        for i in range(0, len(out), 5000):
            c.execute(text("""INSERT INTO match_odds(match_id,source_id,odds_from,home_odds,draw_odds,away_odds,p_home,p_draw,p_away,closing_from,close_home,close_draw,close_away,pc_home,pc_draw,pc_away)
                VALUES (:m,:s,:f,:h,:d,:a,:ph,:pd,:pa,:cf,:ch,:cd,:ca,:pch,:pcd,:pca)"""), out[i:i + 5000])
        # disagreeing scores: keep both; replace ours only where a whole division-season is off (>= 10 disagreements)
        if diffs:
            c.execute(text("INSERT INTO match_scores_by_source(match_id,source_id,home_score,away_score) VALUES (:m,:s,:hs,:as_) ON CONFLICT (match_id,source_id) DO UPDATE SET home_score=EXCLUDED.home_score, away_score=EXCLUDED.away_score"), diffs)
            per = collections.Counter(d["key"] for d in diffs); bad = {k for k, n in per.items() if n >= 10}
            ours = c.execute(text("SELECT match_id, source_id, home_score, away_score FROM matches WHERE match_id = ANY(:ids)"), {"ids": [d["m"] for d in diffs if d["key"] in bad]}).fetchall()
            if ours:
                c.execute(text("INSERT INTO match_scores_by_source(match_id,source_id,home_score,away_score) VALUES (:m,:s,:h,:a) ON CONFLICT (match_id,source_id) DO NOTHING"),
                          [dict(m=r.match_id, s=r.source_id, h=r.home_score, a=r.away_score) for r in ours])
                c.execute(text("UPDATE matches SET home_score=:hs, away_score=:as_ WHERE match_id=:m"), [dict(m=d["m"], hs=d["hs"], as_=d["as_"]) for d in diffs if d["key"] in bad])
            stats["scores replaced (division-seasons with >= 10 disagreements: " + ", ".join(f"{k[0]} tier {k[1]} {k[2]}" for k in sorted(bad)) + ")"] = sum(1 for d in diffs if d["key"] in bad)
        stats["matches with odds"] = len(out); stats["of which with closing odds"] = sum(1 for o in out if o["cf"])
        cover = pd.read_sql(text("""SELECT k.country, k.historical_division_level tier, s.start_year season, count(*) n, count(o.match_id) with_odds
            FROM matches m JOIN competitions k USING(competition_id) JOIN seasons s USING(season_id) LEFT JOIN match_odds o USING(match_id)
            WHERE k.competition_type='league' AND s.start_year >= 1993 GROUP BY 1,2,3"""), c)
    res = ROOT / "data/processed/research"; res.mkdir(parents=True, exist_ok=True)
    cover.to_csv(res / "odds_coverage.csv", index=False)
    with open(res / "odds_unmapped_team_names.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["country", "name_in_football_data", "rows"]); [w.writerow([k[0], k[1], n]) for k, n in bad_names.most_common()]
    with open(res / "odds_score_disagreements.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["country", "date", "home", "away", "football_data_score", "our_score"]); w.writerows(score_diff)
    g = cover.assign(era=(cover.season // 5) * 5).groupby(["country", "era"])[["n", "with_odds"]].sum()
    print((100 * g.with_odds / g.n).round(0).unstack().fillna(0).astype(int).to_string())
    print(dict(stats))

if __name__ == "__main__": main()
