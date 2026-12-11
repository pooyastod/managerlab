"""DB helper: add end_floor to appointments before attribution (see processing.manager_match_mapping.end_floors)."""
import pandas as pd
from sqlalchemy import text
from processing.manager_match_mapping import end_floors, source_snapshots, supersede

def with_floors(conn, ap: pd.DataFrame, review_path=None) -> pd.DataFrame:
    """ap must carry source_id. Evidence = every non-assistant appointment in the database (all sources, including Transfermarkt match runs)."""
    if ap.empty: return ap.assign(end_floor=pd.NaT)
    try:
        sids = dict(conn.execute(text("SELECT source_name, source_id FROM data_sources WHERE source_name IN ('wikipedia_manager_lists','wikipedia_season_articles','manual_review')")).fetchall())
    except Exception: sids = {}
    keep = [sids["manual_review"]] if "manual_review" in sids else []
    ap, _ = supersede(ap, sids.get("wikipedia_manager_lists"), keep)
    # season articles: where they name someone else for most of another source's spell, that spell goes; the same person's other records stay
    # (they may carry an exact appointment date where the season article only says 'in charge by the first match')
    ap, _ = supersede(ap, sids.get("wikipedia_season_articles"), keep + ([sids["wikipedia_manager_lists"]] if "wikipedia_manager_lists" in sids else []), same_person=False)
    if ap.empty: return ap.assign(end_floor=pd.NaT)
    ev = pd.read_sql(text("""SELECT appointment_id, manager_id, club_id, start_date AS start, end_date AS "end", role, source_id FROM manager_appointments WHERE role <> 'assistant'"""),
                     conn, parse_dates=["start", "end"])
    fl, review = end_floors(ap, ev)
    if review_path is not None and len(review): review.to_csv(review_path, index=False)
    # an end the loader inferred from the next coach's start (source_record '...|end_inferred_from_successor') is an upper bound only: the source itself
    # only vouches for the spell until its own snapshot date, so matches after that are 'possible', not 'definite'
    snap = source_snapshots(ev)
    try: inf = {r[0] for r in conn.execute(text("SELECT appointment_id FROM manager_appointments WHERE source_record LIKE '%end_inferred_from_successor%'"))}
    except Exception: inf = set()                                                    # schemas without source_record (test fixtures)
    lo = [max(s, snap[src]) if a in inf and src in snap and pd.notna(s) else pd.NaT for a, s, src in zip(ap.appointment_id, ap.start, ap.source_id)]
    return ap.assign(end_floor=fl, end_lo=pd.to_datetime(pd.Series(lo, index=ap.index)))
