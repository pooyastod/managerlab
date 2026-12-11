"""Load engsoccerdata league matches (1990+) into PostgreSQL. Idempotent: re-running adds nothing new.
Run:  python -m ingestion.engsoccerdata_loader"""
import hashlib, pathlib, sys
import pandas as pd
from sqlalchemy import text
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from database.connection import engine

RAW = pathlib.Path(__file__).resolve().parent.parent / "data/raw/engsoccerdata"
COUNTRIES = {"england": "England", "italy": "Italy", "spain": "Spain", "france": "France", "germany": "Germany",
             "scotland": "Scotland", "holland": "Netherlands", "belgium": "Belgium", "portugal": "Portugal", "turkey": "Turkey", "greece": "Greece"}
SRC = "engsoccerdata"

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    with engine.begin() as c:
        c.execute(text("""INSERT INTO data_sources(source_name, source_url, license, collection_date, reliability_notes)
            SELECT :n,'https://github.com/jalapic/engsoccerdata','GPL (>=2) per package DESCRIPTION; provenance of underlying data mixed', CURRENT_DATE,
                   'League results only; no managers. Competition identity per country+tier; points system not yet encoded.'
            WHERE NOT EXISTS (SELECT 1 FROM data_sources WHERE source_name=:n)"""), {"n": SRC})
        sid = c.execute(text("SELECT source_id FROM data_sources WHERE source_name=:n"), {"n": SRC}).scalar_one()
        clubs = {(r.country, r.canonical_name): r.club_id for r in c.execute(text("SELECT club_id,country,canonical_name FROM clubs"))}
        comps = {(r.country, r.competition_name): r.competition_id for r in c.execute(text("SELECT competition_id,country,competition_name FROM competitions"))}
        seasons = {r.start_year: r.season_id for r in c.execute(text("SELECT season_id,start_year FROM seasons"))}
        total_new = 0
        for key, country in COUNTRIES.items():
            f = RAW / f"{key}.csv"
            d = pd.read_csv(f, low_memory=False, parse_dates=["Date"])
            d = d[d.Season >= 1990].copy()
            bad = d[d.hgoal.isna() | d.vgoal.isna() | d.Date.isna()]
            for r in bad.itertuples():
                c.execute(text("INSERT INTO ingestion_log(source_id,level,message,record_ref) VALUES (:s,'WARN','skipped: missing date/score',:r)"), {"s": sid, "r": f"{key}:{r.Index}"})
            d = d.drop(bad.index)
            c.execute(text("INSERT INTO raw_files(source_id,path,sha256,fetched_at) VALUES (:s,:p,:h,now()) ON CONFLICT (sha256) DO NOTHING"),
                      {"s": sid, "p": str(f.relative_to(RAW.parent.parent.parent)), "h": sha(f)})
            for n in sorted(set(d.home) | set(d.visitor)):
                if (country, n) not in clubs:
                    clubs[(country, n)] = c.execute(text("INSERT INTO clubs(canonical_name,country) VALUES (:n,:c) RETURNING club_id"), {"n": n, "c": country}).scalar_one()
                c.execute(text("INSERT INTO club_aliases(club_id,alias,source_id,match_method,review_status) VALUES (:i,:a,:s,'exact','auto') ON CONFLICT DO NOTHING"),
                          {"i": clubs[(country, n)], "a": n, "s": sid})
            for y in sorted(d.Season.unique()):
                y = int(y)
                if y not in seasons:
                    seasons[y] = c.execute(text("INSERT INTO seasons(season_name,start_year,end_year) VALUES (:n,:a,:b) ON CONFLICT (season_name) DO UPDATE SET season_name=EXCLUDED.season_name RETURNING season_id"),
                                           {"n": f"{y}-{str(y + 1)[2:]}", "a": y, "b": y + 1}).scalar_one()
            tier_col = d["tier"] if "tier" in d else pd.Series(0, index=d.index)
            d["tier_n"] = tier_col.fillna(0).astype(int)
            for t in sorted(d.tier_n.unique()):
                nm = f"{country} league, tier {t}"
                if (country, nm) not in comps:
                    comps[(country, nm)] = c.execute(text("INSERT INTO competitions(competition_name,country,competition_type,historical_division_level) VALUES (:n,:c,'league',:t) RETURNING competition_id"),
                                                     {"n": nm, "c": country, "t": int(t)}).scalar_one()
            # a game dated January-June of the season's START year is a year-off typo (Turkey 2006-07: Feb-May 2007 games stored as 2006)
            off = (d.Date.dt.year == d.Season) & (d.Date.dt.month <= 6)
            if off.any():
                d.loc[off, "Date"] = d.loc[off, "Date"] + pd.DateOffset(years=1)
                c.execute(text("INSERT INTO ingestion_log(source_id,level,message,record_ref) VALUES (:s,'WARN',:m,:r)"),
                          {"s": sid, "m": f"date one year early, moved +1 year: {int(off.sum())} games", "r": key})
            d["occ_n"] = d.groupby(["Date", "home", "visitor", "tier_n"]).cumcount()
            rows = [{"dt": r.Date.date(), "comp": comps[(country, f"{country} league, tier {r.tier_n}")], "sea": seasons[int(r.Season)],
                     "h": clubs[(country, r.home)], "a": clubs[(country, r.visitor)], "hs": int(r.hgoal), "as_": int(r.vgoal), "s": sid,
                     "k": f"{key}|{r.Date.date()}|{r.home}|{r.visitor}|{r.tier_n}|{r.occ_n}"} for r in d.itertuples()]
            before = c.execute(text("SELECT count(*) FROM matches WHERE source_id=:s"), {"s": sid}).scalar_one()
            for i in range(0, len(rows), 5000):
                c.execute(text("""INSERT INTO matches(match_date,competition_id,season_id,home_team_id,away_team_id,home_score,away_score,match_status,source_id,source_key)
                                  VALUES (:dt,:comp,:sea,:h,:a,:hs,:as_,'FT',:s,:k) ON CONFLICT (source_id,source_key) DO NOTHING"""), rows[i:i + 5000])
            after = c.execute(text("SELECT count(*) FROM matches WHERE source_id=:s"), {"s": sid}).scalar_one()
            print(f"{country}: file rows {len(d)}, skipped {len(bad)}, new matches {after - before}")
            total_new += after - before
        print("total new matches:", total_new)

if __name__ == "__main__": main()
