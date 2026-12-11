"""Hand-off for managers that Wikidata cannot fill: export a worklist, then apply researched birth dates / nationalities.
profile_verdicts.csv columns: manager_id,date_of_birth,dob_precision,nationality,confidence,evidence_url,note
Only high (or high+medium) confidence rows with an evidence_url are applied; existing values are never overwritten."""
import datetime, pathlib, sys
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
DIR = ROOT / "data" / "processed" / "research"

def export(engine) -> int:
    q = """SELECT g.manager_id, g.canonical_name AS manager, g.date_of_birth IS NOT NULL AS has_dob, g.nationality IS NOT NULL AS has_nat,
                  string_agg(DISTINCT c.canonical_name || ' (' || c.country || ')', '; ') AS clubs,
                  min(m.match_date)::date AS first_match, max(m.match_date)::date AS last_match, count(DISTINCT mm.match_id) AS matches
           FROM managers g JOIN match_managers mm USING(manager_id) JOIN clubs c ON c.club_id = mm.club_id JOIN matches m ON m.match_id = mm.match_id
           WHERE mm.attribution_confidence IN ('VERIFIED','HIGH','MEDIUM') AND (g.date_of_birth IS NULL OR g.nationality IS NULL)
           GROUP BY g.manager_id, g.canonical_name, g.date_of_birth, g.nationality ORDER BY matches DESC"""
    with engine.connect() as c: df = pd.read_sql(text(q), c)
    DIR.mkdir(parents=True, exist_ok=True); df.to_csv(DIR / "profile_todo.csv", index=False); return len(df)

def apply(engine, levels=("high",)) -> dict:
    p = DIR / "profile_verdicts.csv"
    if not p.exists(): return dict(rows=0, dob=0, nat=0, skipped=0, missing=True)
    df = pd.read_csv(p, dtype=str).fillna(""); out = dict(rows=len(df), dob=0, nat=0, skipped=0, missing=False)
    with engine.begin() as c:
        for r in df.itertuples():
            if r.confidence.lower() not in levels or not r.evidence_url.startswith("http"): out["skipped"] += 1; continue
            if r.date_of_birth:
                try: d = datetime.date.fromisoformat(r.date_of_birth)
                except ValueError: d = None
                if d and c.execute(text("UPDATE managers SET date_of_birth=:d, dob_precision=:p WHERE manager_id=:m AND date_of_birth IS NULL"), {"d": d, "p": r.dob_precision or "day", "m": int(r.manager_id)}).rowcount: out["dob"] += 1
            if r.nationality and c.execute(text("UPDATE managers SET nationality=:n WHERE manager_id=:m AND nationality IS NULL"), {"n": r.nationality, "m": int(r.manager_id)}).rowcount: out["nat"] += 1
    return out
