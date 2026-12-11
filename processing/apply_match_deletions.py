"""Delete league matches listed in data/reference/match_deletions.csv (by source_key, so it survives rebuilds): duplicates in a source with a wrong score.
Each line carries the evidence. Run after the league loaders:  python -m processing.apply_match_deletions"""
import pathlib, sys
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
LIST = ROOT / "data/reference/match_deletions.csv"

def main(eng=None):
    if eng is None:
        from database.connection import engine as eng
    keys = pd.read_csv(LIST).source_key.tolist() if LIST.exists() else []
    n = 0
    with eng.begin() as c:
        for k in keys:
            ids = [r[0] for r in c.execute(text("SELECT match_id FROM matches WHERE source_key=:k"), {"k": k})]
            for mid in ids:
                c.execute(text("UPDATE matches SET canonical_match_id=NULL WHERE canonical_match_id=:m"), {"m": mid})
                for t in ("match_managers", "match_odds", "match_scores_by_source"):
                    c.execute(text(f"DELETE FROM {t} WHERE match_id=:m"), {"m": mid})
                c.execute(text("DELETE FROM matches WHERE match_id=:m"), {"m": mid}); n += 1
    print(f"listed: {len(keys)}; deleted now: {n}")

if __name__ == "__main__": main()
