"""Hand-checked score fixes, each with evidence (data/reference/score_corrections.csv). Matched by date + home + away club name;
the old score is kept in match_scores_by_source under the match's own source. Run after the league loaders (idempotent).
python -m processing.apply_score_corrections"""
import pathlib, sys
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
LIST = ROOT / "data/reference/score_corrections.csv"

def main(eng=None):
    if eng is None:
        from database.connection import engine as eng
    if not LIST.exists(): return
    fixed = same = missing = 0
    with eng.begin() as c:
        for r in pd.read_csv(LIST).itertuples():
            m = c.execute(text("""SELECT m.match_id, m.home_score, m.away_score, m.source_id FROM matches m JOIN clubs h ON h.club_id=m.home_team_id JOIN clubs a ON a.club_id=m.away_team_id
                WHERE m.match_date=:d AND h.canonical_name=:h AND a.canonical_name=:a"""), {"d": r.date, "h": r.home, "a": r.away}).fetchall()
            if len(m) != 1: missing += 1; print("  not found / ambiguous:", r.date, r.home, r.away, len(m)); continue
            m = m[0]
            if (m.home_score, m.away_score) == (r.home_score, r.away_score): same += 1; continue
            c.execute(text("""INSERT INTO match_scores_by_source(match_id, source_id, home_score, away_score) VALUES (:m,:s,:h,:a)
                ON CONFLICT (match_id, source_id) DO NOTHING"""), {"m": m.match_id, "s": m.source_id, "h": m.home_score, "a": m.away_score})
            c.execute(text("UPDATE matches SET home_score=:h, away_score=:a WHERE match_id=:m"), {"h": int(r.home_score), "a": int(r.away_score), "m": m.match_id})
            fixed += 1
    print(f"score corrections: fixed {fixed}, already right {same}, not found {missing}")

if __name__ == "__main__": main()
