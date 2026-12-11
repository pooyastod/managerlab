"""Replace the LMA table (private/research use only) with Wikipedia season articles and lists.
  python -m processing.replace_lma            dry run: does everything inside one transaction, reports, then rolls back
  python -m processing.replace_lma --apply    the same, committed; then rebuilds the reliability and modelling views
Steps: load 'wikipedia_season_articles' (processing.load_wiki_seasons), delete the LMA appointments, re-attribute every English club,
compare every English team-match before and after. Report: data/processed/research/replace_lma_report.json and replace_lma_changes.csv.
Take a backup first (python -m processing.backup_db); the pipeline leaves the LMA out from now on unless FMAP_USE_LMA=1."""
import json, pathlib, sys
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
OUT = ROOT / "data/processed/research"

SNAP = """SELECT mm.match_id, mm.club_id, mm.manager_id, mm.attribution_confidence AS conf, ds.source_name AS src,
        m.match_date, s.start_year AS season, k.historical_division_level AS tier, k.competition_type AS ctype
    FROM match_managers mm JOIN matches m USING(match_id) JOIN competitions k USING(competition_id) JOIN seasons s USING(season_id)
    LEFT JOIN data_sources ds ON ds.source_id = mm.attribution_source
    WHERE mm.club_id IN (SELECT club_id FROM clubs WHERE country = 'England') AND mm.manager_id IS NOT NULL"""
RANK = {"VERIFIED": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1}


def snapshot(c):
    d = pd.read_sql(text(SNAP), c, parse_dates=["match_date"])
    d["r"] = d.conf.map(RANK).fillna(0)
    # one row per team-match: the best attribution (a LOW conflict keeps several; mark them)
    n = d.groupby(["match_id", "club_id"]).manager_id.transform("nunique")
    d = d.sort_values("r", ascending=False).drop_duplicates(["match_id", "club_id"])
    d.loc[n.reindex(d.index) > 1, "conf"] = "LOW"
    return d.set_index(["match_id", "club_id"])


def team_matches(c):
    return pd.read_sql(text("""SELECT m.match_id, cl AS club_id, s.start_year AS season, k.historical_division_level AS tier, k.competition_type AS ctype
        FROM (SELECT match_id, competition_id, season_id, home_team_id AS cl FROM matches UNION ALL SELECT match_id, competition_id, season_id, away_team_id FROM matches) m
        JOIN matches USING(match_id) JOIN competitions k ON k.competition_id = m.competition_id JOIN seasons s ON s.season_id = m.season_id
        WHERE cl IN (SELECT club_id FROM clubs WHERE country = 'England')"""), c).drop_duplicates(["match_id", "club_id"]).set_index(["match_id", "club_id"])


def compare(tm, b, a):
    x = tm.join(b[["manager_id", "conf", "src"]], how="left").join(a[["manager_id", "conf", "src"]], how="left", rsuffix="_new")
    x["had"] = x.conf.isin(["VERIFIED", "HIGH", "MEDIUM"]); x["has"] = x.conf_new.isin(["VERIFIED", "HIGH", "MEDIUM"])
    x["any_had"] = x.manager_id.notna(); x["any_has"] = x.manager_id_new.notna()
    x["same"] = x.manager_id == x.manager_id_new
    x["period"] = (x.season // 5 * 5).astype("Int64")
    lg = x[x.ctype == "league"]
    def tab(g):
        return pd.Series(dict(team_matches=len(g), before_med_plus=round(g.had.mean(), 4), after_med_plus=round(g.has.mean(), 4),
                              before_any=round(g.any_had.mean(), 4), after_any=round(g.any_has.mean(), 4),
                              same_manager_where_both=round(g[g.any_had & g.any_has].same.mean(), 4),
                              lma_rows_before=int((g.src == "lma_english_football_managers").sum())))
    by_tier = lg.groupby("tier").apply(tab).reset_index()
    by_period = lg.groupby("period").apply(tab).reset_index()
    lost = x[x.had & ~x.has]
    changed = x[x.any_had & x.any_has & ~x.same]
    return x, dict(all=tab(x).to_dict(), league_by_tier=by_tier.to_dict("records"), league_by_period=by_period.to_dict("records"),
                   lost_med_plus=int(len(lost)), gained_med_plus=int((~x.had & x.has).sum()), changed_manager=int(len(changed)))


def main(apply=False):
    from database.connection import engine
    from processing import load_wiki_seasons as LW
    from processing.decisions import reattribute
    OUT.mkdir(parents=True, exist_ok=True)
    backups = sorted((ROOT / "data/backups").glob("fm_*.dump"))
    if apply and not backups: raise SystemExit("no backup in data/backups: run python -m processing.backup_db first")
    with engine.connect() as c:
        tr = c.begin()
        try:
            tm = team_matches(c)
            before = snapshot(c)
            print(f"English team-matches: {len(tm):,}; attributed before: {len(before):,}", flush=True)
            clubs = LW.load(c)
            lma = c.execute(text("SELECT source_id FROM data_sources WHERE source_name='lma_english_football_managers'")).scalar()
            lma_clubs = {int(r[0]) for r in c.execute(text("SELECT DISTINCT club_id FROM manager_appointments WHERE source_id=:s"), {"s": lma})} if lma else set()
            if lma:
                c.execute(text("UPDATE match_managers SET appointment_id=NULL WHERE appointment_id IN (SELECT appointment_id FROM manager_appointments WHERE source_id=:s)"), {"s": lma})
                n = c.execute(text("DELETE FROM manager_appointments WHERE source_id=:s"), {"s": lma}).rowcount
                print(f"LMA appointments deleted: {n} at {len(lma_clubs)} clubs", flush=True)
            todo = sorted(clubs | lma_clubs)
            print(f"re-attributing {len(todo)} clubs", flush=True)
            reattribute(c, todo)
            left = c.execute(text("SELECT count(*) FROM match_managers WHERE attribution_source=:s"), {"s": lma}).scalar() if lma else 0
            after = snapshot(c)
            x, rep = compare(tm, before, after)
            rep.update(applied=apply, clubs_reattributed=len(todo), lma_attributions_left=int(left))
            json.dump(rep, open(OUT / "replace_lma_report.json", "w"), indent=1, default=str)
            cols = ["season", "tier", "ctype", "manager_id", "conf", "src", "manager_id_new", "conf_new", "src_new"]
            x[(x.any_had & x.any_has & ~x.same) | (x.had & ~x.has)][cols].reset_index().to_csv(OUT / "replace_lma_changes.csv", index=False)
            print(json.dumps({k: v for k, v in rep.items() if k != "league_by_period"}, indent=1, default=str), flush=True)
            print(pd.DataFrame(rep["league_by_period"]).to_string(index=False), flush=True)
            if apply: tr.commit(); print("== committed", flush=True)
            else: tr.rollback(); print("== dry run: rolled back", flush=True)
        except Exception:
            tr.rollback(); raise
    if apply:
        from processing import reliability, model_views
        print("== rebuilding views", flush=True)
        reliability.main(engine); model_views.main(engine)
    print("== finished", flush=True)


if __name__ == "__main__":
    main(apply="--apply" in sys.argv)
