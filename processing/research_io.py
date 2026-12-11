"""Hand-off between the app and the web-research agents.
export: writes data/processed/research/open_conflicts.csv (+ assistant_marked.csv) for the agents to research.
import: reads data/processed/research/verdicts.csv (written by the agents) and applies the reviewed ones through the normal decision mechanism.
verdicts.csv columns: pair_key, verdict (a_head | b_head | both | same_person | handover | unknown), confidence (high | medium | low), evidence_url, note, handover_date
(handover = A's tenure ends and B's begins on handover_date, YYYY-MM-DD)
assistant_verdicts.csv columns: appointment_id, verdict (assistant | head_coach | unknown), confidence, evidence_url, note"""
import pathlib
import pandas as pd
from sqlalchemy.exc import IntegrityError
from sqlalchemy import text
from processing import decisions as DEC
from processing import merge as MG

DIR = pathlib.Path(__file__).resolve().parent.parent / "data" / "processed" / "research"
KEEP = ["pair_key", "club", "overlap_start", "overlap_end", "n_matches", "a_manager", "a_start_date", "a_end_date", "a_role", "a_source", "b_manager", "b_start_date", "b_end_date", "b_role", "b_source"]

def export_conflicts(conf: pd.DataFrame) -> int:
    DIR.mkdir(parents=True, exist_ok=True)
    c = conf.sort_values("n_matches", ascending=False)[KEEP]
    for k in ("overlap_start", "overlap_end", "a_start_date", "a_end_date", "b_start_date", "b_end_date"): c[k] = pd.to_datetime(c[k]).dt.strftime("%Y-%m-%d")
    c.to_csv(DIR / "open_conflicts.csv", index=False); return len(c)

def export_assistants(conn) -> int:
    d = pd.read_sql(text("""SELECT a.appointment_id, g.canonical_name AS manager, c.canonical_name AS club, a.start_date, a.end_date, ds.source_name AS source,
        (SELECT count(DISTINCT mm.match_id) FROM match_managers mm WHERE mm.manager_id=a.manager_id AND mm.club_id=a.club_id AND mm.attribution_confidence='VERIFIED') AS verified_matches
        FROM manager_appointments a JOIN managers g ON g.manager_id=a.manager_id JOIN clubs c ON c.club_id=a.club_id JOIN data_sources ds ON ds.source_id=a.source_id
        WHERE a.role='assistant' ORDER BY verified_matches DESC, club"""), conn)
    DIR.mkdir(parents=True, exist_ok=True); d.to_csv(DIR / "assistant_marked.csv", index=False); return len(d)

def load(name):
    p = DIR / name
    return pd.read_csv(p) if p.exists() else None

def apply_conflict_verdicts(conn, conf: pd.DataFrame, verdicts: pd.DataFrame) -> dict:
    """Apply reviewed verdicts to currently open conflicts. Returns counts."""
    by = {r.pair_key: r for r in conf.itertuples()}; n = {"applied": 0, "missing": 0, "refused": 0}; clubs = set()
    for v in verdicts.itertuples():
        r = by.get(v.pair_key)
        if r is None: n["missing"] += 1; continue
        note = f"web research ({v.confidence}): {v.evidence_url} {v.note if isinstance(v.note, str) else ''}"[:480]
        def dec(side, action): return dict(club_id=int(r.club_id), manager_key=getattr(r, f"{side}_key"), manager_id=int(getattr(r, f"{side}_manager_id")),
                                         span_start=getattr(r, f"{side}_start_date"), span_end=getattr(r, f"{side}_end_date"), action=action, action_date=None)
        try:
            with conn.begin_nested():
                if v.verdict == "a_head": DEC.record(conn, [dec("a", "head_coach"), dec("b", "assistant")], r.pair_key, note)
                elif v.verdict == "b_head": DEC.record(conn, [dec("b", "head_coach"), dec("a", "assistant")], r.pair_key, note)
                elif v.verdict == "both": DEC.record(conn, [dec("a", "keep_both"), dec("b", "keep_both")], r.pair_key, note)
                elif v.verdict == "handover":
                    hd = pd.to_datetime(getattr(v, "handover_date", None), errors="coerce")
                    if pd.isna(hd): continue
                    DEC.record(conn, [dec("a", "end_on") | {"action_date": hd}, dec("b", "start_on") | {"action_date": hd}], r.pair_key, note)
                elif v.verdict == "same_person": clubs |= MG.record_merge(conn, int(r.a_manager_id), int(r.b_manager_id), note, reattr=False)
                else: continue
                n["applied"] += 1
        except (ValueError, IntegrityError): n["refused"] += 1
    if clubs: DEC.reattribute(conn, clubs)
    return n

def apply_assistant_verdicts(conn, verdicts: pd.DataFrame) -> int:
    """Records the research says are really head coaches: role back to 'unknown' and the 'assistant' decision dropped (so re-ingestion keeps them)."""
    clubs, k = set(), 0
    for v in verdicts[verdicts.verdict == "head_coach"].itertuples():
        row = conn.execute(text("SELECT manager_id, club_id FROM manager_appointments WHERE appointment_id=:i AND role='assistant'"), {"i": int(v.appointment_id)}).fetchone()
        if not row: continue
        conn.execute(text("UPDATE manager_appointments SET role='unknown' WHERE appointment_id=:i"), {"i": int(v.appointment_id)})
        conn.execute(text("DELETE FROM manual_decisions WHERE action='assistant' AND manager_id=:m AND club_id=:c"), {"m": int(row.manager_id), "c": int(row.club_id)})
        clubs.add(int(row.club_id)); k += 1
    if clubs: DEC.reattribute(conn, clubs)
    return k
