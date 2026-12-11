"""Soccerverse cache (CC0, github.com/footballcsv/<country>-derived copy) -> (1) fills France 1994-95 (missing from engsoccerdata),
(2) cross-validates league scores 1990-91..2018-19 against engsoccerdata via match_scores_by_source (disagreements are kept, never overwritten).
Only exact/normalized club names are used. Idempotent.  Run:  python -m ingestion.soccerverse_loader"""
import pathlib, sys
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from database.connection import engine
from rapidfuzz import fuzz
from processing.normalize_clubs import norm as _norm

def norm(n):          # transliteration-tolerant (Müller/Mueller); used on BOTH sides
    return _norm(n).replace("ue", "u").replace("oe", "o").replace("ae", "a")

def lookup(name, by, cache, allow_fuzzy):
    k = norm(name)
    if k in by: return by[k]
    if not allow_fuzzy: return None
    if k not in cache:    # comparison-only fallback: must be a clear, unique best match (the pair is also keyed on date + both teams)
        sc = sorted(((fuzz.token_set_ratio(k, b), b) for b in by), reverse=True)[:2]
        cache[k] = by[sc[0][1]] if sc and sc[0][0] >= 90 and (len(sc) < 2 or sc[0][0] - sc[1][0] >= 10) else None
    return cache[k]

RAW = ROOT / "data/raw/soccerverse"
COUNTRY = {"england": "England", "france": "France", "germany": "Germany", "italy": "Italy", "spain": "Spain"}
FILL = {("france", "1994-95")}      # seasons absent from engsoccerdata that this source fills

def read(f):
    d = pd.read_csv(f)
    d["date"] = pd.to_datetime(d.Date, format="%a %b %d %Y", errors="coerce")
    sc = d.FT.astype(str).str.extract(r"^\s*(\d+)\s*-\s*(\d+)\s*$").astype(float)
    d["hs"], d["as_"] = sc[0], sc[1]
    return d.dropna(subset=["date", "hs", "as_"]).rename(columns={"Team 1": "h", "Team 2": "a"})

def main():
    with engine.begin() as c:
        c.execute(text("""INSERT INTO data_sources(source_name,source_url,license,collection_date,reliability_notes)
            SELECT 'soccerverse_cache','https://github.com/footballcsv','CC0 1.0',CURRENT_DATE,'Top-flight results only, 1990-91..2018-19 + France 1994-95; used to fill one gap and cross-check scores.'
            WHERE NOT EXISTS (SELECT 1 FROM data_sources WHERE source_name='soccerverse_cache')"""))
        sv = c.execute(text("SELECT source_id FROM data_sources WHERE source_name='soccerverse_cache'")).scalar_one()
        eng = c.execute(text("SELECT source_id FROM data_sources WHERE source_name='engsoccerdata'")).scalar_one()
        tot = dict(compared=0, agree=0, disagree=0, unmatched=0, filled=0)
        for key, country in COUNTRY.items():
            clubs = {r.n: r.i for r in c.execute(text("SELECT club_id i, canonical_name n FROM clubs WHERE country=:c"), {"c": country})}
            by = {norm(n): i for n, i in clubs.items()}; cache = {}
            comp = c.execute(text("SELECT competition_id FROM competitions WHERE country=:c AND historical_division_level=1 AND competition_type='league'"), {"c": country}).scalar_one()
            for sdir in sorted((RAW / key).glob("*-*")):
                if not any(sdir.glob("*.csv")): continue
                y = int(sdir.name[:4]); d = read(next(sdir.glob("*.csv")))
                sea = c.execute(text("INSERT INTO seasons(season_name,start_year,end_year) VALUES (:n,:a,:b) ON CONFLICT (season_name) DO UPDATE SET season_name=EXCLUDED.season_name RETURNING season_id"),
                                {"n": sdir.name, "a": y, "b": y + 1}).scalar_one()
                fill = (key, sdir.name) in FILL
                for r in d.itertuples():
                    fz = (key, sdir.name) not in FILL
                    h, a = lookup(r.h, by, cache, fz), lookup(r.a, by, cache, fz)
                    if h is None or a is None:
                        tot["unmatched"] += 1
                        c.execute(text("INSERT INTO ingestion_log(source_id,level,message,record_ref) VALUES (:s,'WARN','soccerverse club not resolved',:r)"), {"s": sv, "r": f"{country}:{r.h if h is None else r.a}"}); continue
                    if fill:
                        tot["filled"] += c.execute(text("""INSERT INTO matches(match_date,competition_id,season_id,home_team_id,away_team_id,home_score,away_score,match_status,source_id,source_key)
                            VALUES (:d,:c,:s,:h,:a,:hs,:as_,'FT',:sv,:k) ON CONFLICT (source_id,source_key) DO NOTHING"""),
                            {"d": r.date.date(), "c": comp, "s": sea, "h": h, "a": a, "hs": int(r.hs), "as_": int(r.as_), "sv": sv, "k": f"{key}|{r.date.date()}|{r.h}|{r.a}"}).rowcount
                        continue
                    row = c.execute(text("SELECT match_id,home_score,away_score FROM matches WHERE source_id=:e AND match_date=:d AND home_team_id=:h AND away_team_id=:a AND competition_id=:c LIMIT 1"),
                                    {"e": eng, "d": r.date.date(), "h": h, "a": a, "c": comp}).first()
                    if row is None: tot["unmatched"] += 1; continue
                    for s_id, hs, as_ in ((eng, row.home_score, row.away_score), (sv, int(r.hs), int(r.as_))):
                        c.execute(text("INSERT INTO match_scores_by_source(match_id,source_id,home_score,away_score) VALUES (:m,:s,:h,:a) ON CONFLICT DO NOTHING"), {"m": row.match_id, "s": s_id, "h": hs, "a": as_})
                    tot["compared"] += 1; tot["agree" if (row.home_score, row.away_score) == (int(r.hs), int(r.as_)) else "disagree"] += 1
        print(tot)

if __name__ == "__main__": main()
