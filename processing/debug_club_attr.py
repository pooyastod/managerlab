"""Debug: inside a rolled-back transaction, load the season articles without the LMA and show one club's appointments after the floors/supersede
step and the attribution of its matches in one season.  python -m processing.debug_club_attr CLUB_ID SEASON"""
import sys, pathlib
import pandas as pd
from sqlalchemy import text, bindparam
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))


def main(cid, season):
    from database.connection import engine
    from processing import load_wiki_seasons as LW
    from processing.decisions import ATTR_SQL
    from processing.open_end import with_floors
    from processing.manager_match_mapping import attribute, supersede
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 20)
    with engine.connect() as c:
        tr = c.begin()
        LW.load(c, write=False)
        c.execute(text("DELETE FROM match_managers WHERE appointment_id IN (SELECT appointment_id FROM manager_appointments WHERE source_id=(SELECT source_id FROM data_sources WHERE source_name='lma_english_football_managers'))"))
        c.execute(text("DELETE FROM manager_appointments WHERE source_id=(SELECT source_id FROM data_sources WHERE source_name='lma_english_football_managers')"))
        ap = pd.read_sql(text(f"""SELECT appointment_id, manager_id, club_id, start_date AS start, end_date AS "end", start_precision AS start_prec, end_precision AS end_prec, role, confidence_level AS conf, source_id
            FROM manager_appointments WHERE club_id = :c AND role <> 'assistant' AND source_id IN (SELECT source_id FROM data_sources WHERE source_name IN ({ATTR_SQL}))"""), c, params={"c": cid}, parse_dates=["start", "end"])
        src = dict(c.execute(text("SELECT source_id, source_name FROM data_sources")).fetchall())
        y0 = pd.Timestamp(season, 7, 1); y1 = pd.Timestamp(season + 1, 6, 30)
        near = lambda d: d[(d.start <= y1) & (d.end.fillna(pd.Timestamp.max) >= y0)].assign(src=lambda x: x.source_id.map(src))
        print("== appointments overlapping the season, before floors/supersede"); print(near(ap).to_string())
        sids = {v: k for k, v in src.items()}
        a1, d1 = supersede(ap, sids.get("wikipedia_manager_lists"), [sids.get("manual_review")])
        print("== dropped by the lists supersede"); print(near(d1).to_string() if len(d1) else "none")
        apf = with_floors(c, ap)
        print("== after with_floors"); print(near(apf).to_string())
        m = pd.read_sql(text("SELECT match_id, match_date AS date, :c AS club_id FROM matches WHERE (home_team_id=:c OR away_team_id=:c) AND match_date BETWEEN :a AND :b"), c,
                        params={"c": cid, "a": y0.date(), "b": y1.date()}, parse_dates=["date"])
        res = attribute(m, apf.drop(columns="source_id"))
        print("== attribution"); print(res.merge(m, on=["match_id", "club_id"]).sort_values("date").head(60).to_string())
        tr.rollback()


if __name__ == "__main__":
    main(int(sys.argv[1]), int(sys.argv[2]))
