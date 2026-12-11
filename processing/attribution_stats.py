"""Read-only: league team-matches by attribution confidence and method (writes data/processed/verification/attribution_by_method.csv).
python -m processing.attribution_stats"""
import pathlib, sys
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))

def main(eng=None):
    if eng is None:
        from database.connection import engine as eng
    with eng.begin() as c:
        d = pd.read_sql(text("""SELECT mm.attribution_confidence AS conf, mm.attribution_method AS method, COUNT(*) AS team_matches
            FROM match_managers mm JOIN matches m USING(match_id) JOIN competitions co USING(competition_id)
            WHERE co.competition_type='league' GROUP BY 1,2 ORDER BY 1,3 DESC"""), c)
    d.to_csv(ROOT / "data/processed/verification/attribution_by_method.csv", index=False)
    print(d.to_string(index=False))

if __name__ == "__main__": main()
