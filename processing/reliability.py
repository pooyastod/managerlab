"""One row per (match, club): the manager to use for modelling and how far to trust it. Creates the view team_match_manager.
reliability:  verified  (per-match record, Transfermarkt)
              high      (exact spell dates)                       audit 100%, Transfermarkt calibration 94.5-100%
              medium    (well inside a spell with fuzzy bounds)   audit 94%, calibration 98.4%
              probable  (LOW, but well inside a spell whose role is unverified)   audit 95%
              unknown   (boundary of a year-only spell, or two candidates; audit 50-61%) -> manager_id is NULL
Joint managers (method 'joint', both credited in match_managers): manager_id is one of them, co_manager_ids the others.
Run: python -m processing.reliability   (also the last step of ingestion.run_all)"""
import pathlib, sys
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))

VIEW = """
CREATE OR REPLACE VIEW team_match_manager AS
WITH r AS (
  SELECT match_id, club_id, manager_id, attribution_confidence AS confidence, attribution_method AS method,
         CASE attribution_confidence WHEN 'VERIFIED' THEN 4 WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2 WHEN 'LOW' THEN 1 ELSE 0 END AS rk,
         COUNT(*) OVER (PARTITION BY match_id, club_id, attribution_confidence) AS n_candidates,
         array_agg(manager_id) OVER (PARTITION BY match_id, club_id, attribution_confidence, attribution_method) AS same_level
  FROM (SELECT DISTINCT match_id, club_id, manager_id, attribution_confidence, attribution_method FROM match_managers) mm),
b AS (SELECT DISTINCT ON (match_id, club_id) * FROM r ORDER BY match_id, club_id, rk DESC, manager_id)
SELECT match_id, club_id,
       CASE WHEN confidence = 'LOW' AND (method NOT IN ('date_window', 'date_window_open_end') OR n_candidates > 1) THEN NULL ELSE manager_id END AS manager_id,
       CASE WHEN method = 'joint' THEN array_remove(same_level, manager_id) END AS co_manager_ids,
       confidence, method, n_candidates,
       CASE WHEN confidence = 'VERIFIED' THEN 'verified' WHEN confidence = 'HIGH' THEN 'high' WHEN confidence = 'MEDIUM' THEN 'medium'
            WHEN confidence = 'LOW' AND method IN ('date_window', 'date_window_open_end') AND n_candidates = 1 THEN 'probable' ELSE 'unknown' END AS reliability
FROM b"""


def main(eng=None):
    if eng is None:
        from database.connection import engine as eng
    with eng.begin() as c:
        c.execute(text("DROP VIEW IF EXISTS team_match_manager CASCADE"))   # model_views depend on it; run_all rebuilds them next
        c.execute(text(VIEW))
        for r in c.execute(text("""SELECT reliability, COUNT(*) FROM team_match_manager t JOIN matches m USING(match_id) JOIN competitions k USING(competition_id)
                                   WHERE k.competition_type='league' GROUP BY 1 ORDER BY 2 DESC""")):
            print(f"{r[0]:10} {r[1]:>8}")


if __name__ == "__main__":
    main()
