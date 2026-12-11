"""Consolidate appointment records of the same manager at the same club that overlap (or touch) across sources into ONE spell for display.
Raw records stay untouched in the database (and are still used for attribution); this is a presentation/analysis view.
Rules: records merge when the next starts within `gap_days` of the running end (an open end counts as still running);
span = earliest start .. latest end (open if any merged record is open); precision = that of the record that supplies the date;
confidence = best of the merged records; role = first informative role (not 'unknown'/'coach_unverified'), else the first; sources and record count are listed."""
import pandas as pd

RANK = {"VERIFIED": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1, "UNKNOWN": 0}
UNINFORMATIVE = {"unknown", "coach_unverified"}

def consolidate(df: pd.DataFrame, gap_days: int = 31) -> pd.DataFrame:
    if df.empty: return df.assign(n_records=[], sources=[])
    out = []
    for (mid, cid), g in df.sort_values(["manager_id", "club_id", "start_date"]).groupby(["manager_id", "club_id"], sort=False):
        cur = None
        for r in g.itertuples(index=False):
            if cur is not None and (pd.isna(cur["end_date"]) or pd.isna(r.start_date) or r.start_date <= cur["end_date"] + pd.Timedelta(days=gap_days)):
                cur["recs"].append(r)
                if not pd.isna(r.start_date) and (pd.isna(cur["start_date"]) or r.start_date < cur["start_date"]): cur["start_date"], cur["start_precision"] = r.start_date, r.start_precision
                if pd.isna(r.end_date): cur["end_date"], cur["end_precision"] = pd.NaT, "unknown"
                elif not pd.isna(cur["end_date"]) and r.end_date > cur["end_date"]: cur["end_date"], cur["end_precision"] = r.end_date, r.end_precision
            else:
                if cur is not None: out.append(cur)
                cur = dict(manager_id=mid, club_id=cid, start_date=r.start_date, start_precision=r.start_precision, end_date=r.end_date, end_precision=r.end_precision, recs=[r])
        out.append(cur)
    rows = []
    for c in out:
        rs = c.pop("recs")
        role = next((x.role for x in rs if x.role not in UNINFORMATIVE), rs[0].role)
        c.update(role=role, confidence=max((x.confidence for x in rs), key=lambda k: RANK.get(k, 0)), n_records=len(rs),
                 source=", ".join(sorted({x.source for x in rs})), appointment_id=rs[0].appointment_id)
        for k in ("manager", "club", "key"):
            if hasattr(rs[0], k): c[k] = getattr(rs[0], k)
        rows.append(c)
    return pd.DataFrame(rows)
