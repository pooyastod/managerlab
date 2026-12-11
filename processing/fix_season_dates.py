"""Repair league games stored one year early (engsoccerdata Turkey 2006-07: Feb-May 2007 games dated 2006, which also made
three of them look like duplicates of 2005-06 games). Moves them +1 year in place (date and source_key), re-runs the
engsoccerdata loader (now corrects this at load time, and re-adds anything deleted), then re-attributes the clubs involved.
Run: python -m processing.fix_season_dates"""
import pathlib, sys
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))

def main(eng=None):
    if eng is None:
        from database.connection import engine as eng
    with eng.begin() as c:
        bad = pd.read_sql(text("""SELECT m.match_id, m.match_date, m.source_key, m.season_id, m.home_team_id, m.away_team_id FROM matches m
            JOIN seasons s USING(season_id) JOIN competitions co USING(competition_id) JOIN data_sources ds USING(source_id)
            WHERE ds.source_name LIKE 'engsoccerdata%' AND co.competition_type='league'
              AND EXTRACT(YEAR FROM m.match_date)=s.start_year AND EXTRACT(MONTH FROM m.match_date)<=6"""), c, parse_dates=["match_date"])
        for r in bad.itertuples():
            nd = (r.match_date + pd.DateOffset(years=1)).date()
            nk = r.source_key.replace(f"|{r.match_date.date()}|", f"|{nd}|", 1)
            c.execute(text("UPDATE matches SET match_date=:d, source_key=:k WHERE match_id=:m"), {"d": nd, "k": nk, "m": r.match_id})
        clubs = sorted(set(bad.home_team_id.astype(int)) | set(bad.away_team_id.astype(int)))
    print(f"games moved +1 year: {len(bad)}")
    from ingestion import engsoccerdata_loader
    engsoccerdata_loader.main()                                   # re-adds games deleted earlier as 'duplicates'
    if clubs:
        from processing.decisions import reattribute
        with eng.begin() as c: reattribute(c, clubs)
        print(f"clubs re-attributed: {len(clubs)}")

if __name__ == "__main__": main()
