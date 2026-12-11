"""One-off (re-runnable): apply the open-end rule (processing.manager_match_mapping.end_floors) to the current database without a full rebuild.
Re-attributes every club that has an open-ended spell with a floor (league + cup matches; VERIFIED rows untouched), then refreshes the trophy credits.
Writes data/processed/research/open_end_review.csv (every open-ended spell, its floor or why none was given).   python -m processing.upgrade_open_ends"""
import pathlib, sys
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from database.connection import engine
from processing.open_end import with_floors
from processing.decisions import reattribute

Q = """SELECT coalesce(attribution_confidence,'NONE') c, count(*) n FROM (SELECT DISTINCT ON (match_id, club_id) match_id, club_id, attribution_confidence FROM match_managers
       ORDER BY match_id, club_id, CASE attribution_confidence WHEN 'VERIFIED' THEN 4 WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2 WHEN 'LOW' THEN 1 ELSE 0 END DESC) x GROUP BY 1 ORDER BY 1"""

def main():
    with engine.begin() as c:
        before = dict(c.execute(text(Q)).fetchall())
        ap = pd.read_sql(text("""SELECT appointment_id, manager_id, club_id, start_date AS start, end_date AS "end", start_precision AS start_prec, end_precision AS end_prec, role, confidence_level AS conf, source_id
            FROM manager_appointments WHERE role <> 'assistant' AND source_id IN (SELECT source_id FROM data_sources WHERE source_name IN ('lma_english_football_managers','wikidata','manual_review','wikipedia_manager_lists','wikipedia_season_articles'))"""), c, parse_dates=["start", "end"])
        rv = ROOT / "data/processed/research/open_end_review.csv"
        ap = with_floors(c, ap, rv)
        clubs = sorted(set(ap[ap.end_floor.notna() | ap.end_lo.notna()].club_id.astype(int)))      # open ends and ends inferred from a successor
        print(f"open-ended spells: {int(ap.end.isna().sum())}, given a floor: {int(ap.end_floor.notna().sum())}, clubs re-attributed: {len(clubs)}")
        reattribute(c, clubs)
        after = dict(c.execute(text(Q)).fetchall())
        print("best attribution per (match, club), before -> after:")
        for k in ("VERIFIED", "HIGH", "MEDIUM", "LOW"): print(f"  {k:9}{before.get(k, 0):>9}{after.get(k, 0):>9}")
        # review file: add names
        r = pd.read_csv(rv)
        names = pd.read_sql(text("SELECT manager_id, canonical_name AS manager FROM managers"), c); cl = pd.read_sql(text("SELECT club_id, canonical_name AS club, country FROM clubs"), c)
        r.merge(names, on="manager_id", how="left").merge(cl, on="club_id", how="left").sort_values(["skipped", "years"]).to_csv(rv, index=False)
    # Transfermarkt spellings of managers we already had (Xavi / Xavi Hernandez ...): merge, then refresh trophy credits (they depend on attribution)
    from processing import merge_tm_duplicates
    merge_tm_duplicates.main()
    from ingestion import derive_standings, cups_loader, cup_winners
    derive_standings.main()
    with engine.begin() as c: cups_loader.derive_finals(c)
    cup_winners.main()

if __name__ == "__main__": main()
