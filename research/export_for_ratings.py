"""Export what the rating / carry-over analysis needs to data/processed/export/*.csv.gz (run on the machine with the database)."""
import pathlib, sys
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from database.connection import engine
OUT = ROOT / "data/processed/export"; OUT.mkdir(parents=True, exist_ok=True)
Q = {
"matches": """SELECT m.match_id, m.match_date, s.start_year AS season, m.competition_id, k.competition_name, k.competition_type, k.country,
                k.historical_division_level AS tier, m.home_team_id AS home_id, m.away_team_id AS away_id, m.home_score AS hs, m.away_score AS as_,
                m.round, m.match_status, m.canonical_match_id
         FROM matches m JOIN competitions k USING(competition_id) JOIN seasons s USING(season_id)
         WHERE m.home_score IS NOT NULL AND m.away_score IS NOT NULL""",
"team_seasons": """SELECT ts.club_id, s.start_year AS season, k.country, ts.division_level AS tier, ts.competition_id
         FROM team_seasons ts JOIN seasons s USING(season_id) JOIN competitions k USING(competition_id) WHERE k.competition_type='league'""",
"clubs": "SELECT club_id, canonical_name, country FROM clubs",
"managers": "SELECT manager_id, canonical_name, date_of_birth, nationality FROM managers",
"tmr": """SELECT match_id, match_date, club_id, opponent_id, home, goals_for, goals_against, points, division_level, manager_id, co_manager_ids, reliability
          FROM team_match_results""",
"spells": "SELECT * FROM manager_spells",
"odds": """SELECT match_id, p_home, p_draw, p_away, pc_home, pc_draw, pc_away FROM match_odds""",
}
for name, sql in Q.items():
    try:
        d = pd.read_sql(text(sql), engine)
        d.to_csv(OUT / f"{name}.csv.gz", index=False); print(f"{name}: {len(d):,}")
    except Exception as e: print(f"{name}: ERROR {str(e)[:200]}")
