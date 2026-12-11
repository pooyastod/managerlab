"""DERIVED data (not a source): final league tables, team_seasons and league-champion records computed from stored match results.
Only seasons that are a complete double round robin are derived (every club played 2*(n-1), n clubs, no extra matches) - this automatically skips
split/play-off formats (Scotland, Belgium, Greece...) and unfinished seasons, so no table is guessed. Points system per analytics.stats.THREE_POINT_FROM
(ASSUMPTION, unverified). Tie-break: points, goal difference, goals for (head-to-head not applied) -> positions can differ from official tables.
Rebuilt each run.  Run:  python -m ingestion.derive_standings"""
import pathlib, sys
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from database.connection import engine
from analytics.stats import win_points

def build(eng=None):
    """Rebuild standings / team_seasons / derived champions. Returns a summary dict (also usable from the dashboard)."""
    eng = eng or engine; ts_rows = []; skip = {"too few clubs": 0, "incomplete or split format": 0}
    with eng.begin() as c:
        c.execute(text("""INSERT INTO data_sources(source_name,source_url,license,collection_date,reliability_notes)
            SELECT 'derived_standings','(computed in this project)','n/a',CURRENT_DATE,'Computed from match results; approximate tie-breaks; points system assumed per country/year.'
            WHERE NOT EXISTS (SELECT 1 FROM data_sources WHERE source_name='derived_standings')"""))
        sid = c.execute(text("SELECT source_id FROM data_sources WHERE source_name='derived_standings'")).scalar_one()
        for t in ("standings", "trophies"): c.execute(text(f"DELETE FROM {t} WHERE source_id=:s"), {"s": sid})
        c.execute(text("DELETE FROM team_seasons"))
        m = pd.read_sql(text("""SELECT m.match_id, m.competition_id comp, m.season_id sea, s.start_year yr, k.country, k.historical_division_level tier, m.home_team_id h, m.away_team_id a, m.home_score hs, m.away_score aws, m.match_date d
                                FROM matches m JOIN competitions k USING(competition_id) JOIN seasons s USING(season_id) WHERE k.competition_type='league' AND m.canonical_match_id IS NULL"""), c)
        done = skipped = champs = 0
        for (comp, sea), x in m.groupby(["comp", "sea"]):
            country, yr = x.country.iat[0], int(x.yr.iat[0])
            t = pd.concat([x.assign(club=x.h, gf=x.hs, ga=x.aws), x.assign(club=x.a, gf=x.aws, ga=x.hs)])
            t["w"] = (t.gf > t.ga).astype(int); t["dr"] = (t.gf == t.ga).astype(int); t["l"] = (t.gf < t.ga).astype(int)
            g = t.groupby("club").agg(played=("gf", "size"), wins=("w", "sum"), draws=("dr", "sum"), losses=("l", "sum"), gf=("gf", "sum"), ga=("ga", "sum")).reset_index()
            n = len(g)
            if n < 8: skipped += 1; skip["too few clubs"] += 1; continue
            if not (g.played == 2 * (n - 1)).all() or len(x) != n * (n - 1): skipped += 1; skip["incomplete or split format"] += 1; continue
            g["points"] = g.wins * win_points(country, yr) + g.draws; g["gd"] = g.gf - g.ga
            g = g.sort_values(["points", "gd", "gf"], ascending=False).reset_index(drop=True); g["position"] = g.index + 1
            c.execute(text("INSERT INTO standings(competition_id,season_id,club_id,position,played,wins,draws,losses,goals_for,goals_against,points,source_id) VALUES (:c,:s,:k,:p,:pl,:w,:d,:l,:gf,:ga,:pt,:sid)"),
                      [dict(c=int(comp), s=int(sea), k=int(r.club), p=int(r.position), pl=int(r.played), w=int(r.wins), d=int(r.draws), l=int(r.losses), gf=int(r.gf), ga=int(r.ga), pt=int(r.points), sid=sid) for r in g.itertuples()])
            c.execute(text("INSERT INTO team_seasons(club_id,competition_id,season_id,division_level,final_position) VALUES (:k,:c,:s,:t,:p) ON CONFLICT DO NOTHING"),
                      [dict(k=int(r.club), c=int(comp), s=int(sea), t=int(x.tier.iat[0]), p=int(r.position)) for r in g.itertuples()])
            done += 1
            ts_rows += [(int(r.club), int(comp), int(sea), country, yr, int(x.tier.iat[0])) for r in g.itertuples()]
            if int(x.tier.iat[0]) == 1:
                champ = int(g.club.iat[0]); last = x[(x.h == champ) | (x.a == champ)].sort_values("d").match_id.iat[-1]
                mg = c.execute(text("SELECT manager_id FROM match_managers WHERE match_id=:m AND club_id=:k AND attribution_confidence IN ('VERIFIED','HIGH','MEDIUM') LIMIT 2"), {"m": int(last), "k": champ}).fetchall()
                c.execute(text("INSERT INTO trophies(manager_id,club_id,competition_id,season_id,achievement,source_id) VALUES (:g,:k,:c,:s,'League champion (derived from results)',:sid)"),
                          {"g": mg[0][0] if len(mg) == 1 else None, "k": champ, "c": int(comp), "s": int(sea), "sid": sid}); champs += 1
        # promoted / relegated: only when the same club has a derived table the very next season (otherwise left NULL = unknown, never guessed)
        ts = pd.DataFrame(ts_rows, columns=["club", "comp", "sea", "country", "yr", "tier"]); flagged = 0
        if len(ts):
            nxt = ts.assign(yr=ts.yr - 1)[["club", "country", "yr", "tier"]].rename(columns={"tier": "next_tier"})
            ts = ts.merge(nxt, on=["club", "country", "yr"], how="left")
            for r in ts.dropna(subset=["next_tier"]).itertuples():
                c.execute(text("UPDATE team_seasons SET promoted=:p, relegated=:r WHERE club_id=:k AND competition_id=:c AND season_id=:s"),
                          {"p": bool(r.next_tier < r.tier), "r": bool(r.next_tier > r.tier), "k": r.club, "c": r.comp, "s": r.sea}); flagged += 1
        out = dict(tables=done, skipped=skipped, skipped_reasons=skip, champions=champs, club_seasons=len(ts_rows), with_movement_flag=flagged)
        print(f"derived tables: {done}; skipped (incomplete/split formats): {skipped} {skip}; champions: {champs}; club-seasons: {len(ts_rows)}")
        return out

def main(): return build(engine)

if __name__ == "__main__": main()
