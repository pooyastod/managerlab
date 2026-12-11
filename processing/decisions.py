"""Manual corrections: record, apply (also on every ingestion run), undo, and re-attribute matches of the affected clubs.
Portable SQL (PostgreSQL in production, SQLite in tests). Only lma/wikidata appointment records are modified; Transfermarkt-derived ones never are."""
import json
import pandas as pd
from sqlalchemy import text, bindparam
from processing.manager_match_mapping import attribute

SRC = ("lma_english_football_managers", "wikidata", "manual_review")   # manual_review: appointments added by hand with evidence (data/reference/manual_appointments.csv)
SRC_SQL = ",".join(f"'{x}'" for x in SRC)
ATTR_SQL = SRC_SQL + ",'wikipedia_manager_lists','wikipedia_season_articles'"   # read for attribution; manual decisions never edit Wikipedia-list spells
FAR = "2100-01-01"

def _d(x):
    return None if x is None or (not isinstance(x, str) and pd.isna(x)) else str(x)[:10]

def key_of(ext, manager_id):
    if isinstance(ext, str):
        try: ext = json.loads(ext)
        except Exception: ext = None
    return (ext or {}).get("pkey") or f"id:{manager_id}"

def key_to_id(conn):
    d = pd.read_sql(text("SELECT manager_id, external_ids FROM managers"), conn)
    return {key_of(r.external_ids, r.manager_id): int(r.manager_id) for r in d.itertuples()}

def _rows(conn, d, mid):
    return conn.execute(text(f"""SELECT appointment_id, role, start_date, start_precision, end_date, end_precision FROM manager_appointments
        WHERE manager_id=:m AND club_id=:c AND (start_date IS NULL OR start_date <= :se) AND (end_date IS NULL OR end_date >= :ss)
        AND source_id IN (SELECT source_id FROM data_sources WHERE source_name IN ({SRC_SQL}))"""),
        dict(m=mid, c=d["club_id"], se=_d(d["span_end"]) or FAR, ss=_d(d["span_start"]) or "1900-01-01")).fetchall()

def apply_one(conn, d, mid):
    """d: dict(club_id, span_start, span_end, action, action_date). Returns the 'before' snapshot (for undo)."""
    rows = _rows(conn, d, mid)
    before = [dict(id=r.appointment_id, role=r.role, sd=str(r.start_date) if r.start_date else None, sp=r.start_precision, ed=str(r.end_date) if r.end_date else None, ep=r.end_precision) for r in rows]
    for r in rows:
        a = d["action"]; p = dict(i=r.appointment_id)
        if a == "assistant": conn.execute(text("UPDATE manager_appointments SET role='assistant' WHERE appointment_id=:i"), p)
        elif a in ("head_coach", "keep_both"): conn.execute(text("UPDATE manager_appointments SET role='permanent' WHERE appointment_id=:i AND role IN ('coach_unverified','unknown')"), p)
        elif a == "start_on": conn.execute(text("UPDATE manager_appointments SET start_date=:d, start_precision='day' WHERE appointment_id=:i"), dict(p, d=_d(d["action_date"])))
        elif a == "end_on": conn.execute(text("UPDATE manager_appointments SET end_date=:d, end_precision='day' WHERE appointment_id=:i"), dict(p, d=_d(d["action_date"])))
    return before

def record(conn, decisions, pair_key, note=""):
    """decisions: list of dicts(club_id, manager_key, manager_id, span_start, span_end, action, action_date). Applies them and stores them."""
    clubs = set()
    for d in decisions:
        before = apply_one(conn, d, d["manager_id"])
        conn.execute(text("""INSERT INTO manual_decisions(club_id,manager_key,manager_id,span_start,span_end,action,action_date,pair_key,before_json,note,decided_at)
            VALUES (:c,:k,:m,:ss,:se,:a,:ad,:pk,:b,:n,:t)"""),
            dict(c=d["club_id"], k=d["manager_key"], m=d["manager_id"], ss=_d(d["span_start"]), se=_d(d["span_end"]),
                 a=d["action"], ad=_d(d.get("action_date")), pk=pair_key, b=json.dumps(before), n=note, t=str(pd.Timestamp.now())[:19]))
        clubs.add(d["club_id"])
    reattribute(conn, clubs)

def apply_all(conn):
    """Re-apply every stored decision (called by the manager loader after it rebuilds appointments)."""
    from processing.merge import apply_merges, merge_map
    apply_merges(conn); redirect = merge_map(conn); k2i = key_to_id(conn); n = 0
    for r in conn.execute(text("SELECT decision_id, club_id, manager_key, span_start, span_end, action, action_date FROM manual_decisions WHERE action <> 'merge' ORDER BY decision_id")).fetchall():
        mid = k2i.get(redirect.get(r.manager_key, r.manager_key))
        if mid is None: continue
        apply_one(conn, dict(club_id=r.club_id, span_start=r.span_start, span_end=r.span_end, action=r.action, action_date=r.action_date), mid); n += 1
    return n

def undo_last(conn):
    """Remove the latest decision group and restore its records if they still exist. Returns (n_decisions_removed, n_records_restored, clubs)."""
    last = conn.execute(text("SELECT pair_key FROM manual_decisions WHERE action <> 'merge' ORDER BY decision_id DESC LIMIT 1")).scalar()
    if last is None: return 0, 0, set()
    rows = conn.execute(text("SELECT decision_id, club_id, before_json FROM manual_decisions WHERE pair_key=:p"), dict(p=last)).fetchall()
    restored, clubs = 0, set()
    for r in rows:
        clubs.add(r.club_id)
        for b in json.loads(r.before_json or "[]"):
            restored += conn.execute(text("UPDATE manager_appointments SET role=:r, start_date=:sd, start_precision=:sp, end_date=:ed, end_precision=:ep WHERE appointment_id=:i"),
                                     dict(r=b["role"], sd=b["sd"], sp=b["sp"], ed=b["ed"], ep=b["ep"], i=b["id"])).rowcount
        conn.execute(text("DELETE FROM manual_decisions WHERE decision_id=:d"), dict(d=r.decision_id))
    reattribute(conn, clubs)
    return len(rows), restored, clubs

def reattribute(conn, club_ids):
    """Recompute date-window attribution for these clubs (appointments minus 'assistant'). VERIFIED rows are never touched."""
    ids = [int(c) for c in club_ids]
    if not ids: return
    sel = lambda q: text(q).bindparams(bindparam("ids", expanding=True))
    ap = pd.read_sql(sel(f"""SELECT appointment_id, manager_id, club_id, start_date AS start, end_date AS "end", start_precision AS start_prec, end_precision AS end_prec, role, confidence_level AS conf, source_id
        FROM manager_appointments WHERE club_id IN :ids AND role <> 'assistant' AND source_id IN (SELECT source_id FROM data_sources WHERE source_name IN ({ATTR_SQL}))"""),
        conn, params={"ids": ids}, parse_dates=["start", "end"])
    m = pd.read_sql(sel("SELECT match_id, match_date AS date, home_team_id h, away_team_id a FROM matches WHERE home_team_id IN :ids OR away_team_id IN :ids"), conn, params={"ids": ids}, parse_dates=["date"])
    rows = pd.concat([m.rename(columns={"h": "club_id"})[["match_id", "date", "club_id"]], m.rename(columns={"a": "club_id"})[["match_id", "date", "club_id"]]])
    rows = rows[rows.club_id.isin(ids)]
    ver = set(map(tuple, pd.read_sql(sel("SELECT match_id, club_id FROM match_managers WHERE club_id IN :ids AND attribution_confidence = 'VERIFIED'"), conn, params={"ids": ids}).values.tolist()))
    conn.execute(sel("DELETE FROM match_managers WHERE club_id IN :ids AND attribution_confidence <> 'VERIFIED'"), {"ids": ids})
    if ap.empty or rows.empty: return
    from processing.open_end import with_floors
    ap = with_floors(conn, ap)
    res = attribute(rows, ap.drop(columns="source_id"))
    res = res[res.confidence != "UNKNOWN"].merge(ap[["appointment_id", "source_id"]], on="appointment_id", how="left").drop_duplicates(["match_id", "club_id", "manager_id"])
    out = [dict(m=int(r.match_id), c=int(r.club_id), g=int(r.manager_id), a=int(r.appointment_id), conf=r.confidence, s=int(r.source_id), meth=r.method)
           for r in res.itertuples() if (int(r.match_id), int(r.club_id)) not in ver]
    for i in range(0, len(out), 5000):
        conn.execute(text("INSERT INTO match_managers(match_id,club_id,manager_id,appointment_id,attribution_confidence,attribution_source,attribution_method) VALUES (:m,:c,:g,:a,:conf,:s,:meth)"), out[i:i + 5000])


def assistant_counts(conn):
    """(appointment records marked 'assistant', managers that would be left with nothing and removed)."""
    ids = [r[0] for r in conn.execute(text("SELECT appointment_id FROM manager_appointments WHERE role='assistant'"))]
    return len(ids), len(_orphans(conn))

def _orphans(conn):
    tables = set(__import__("sqlalchemy").inspect(conn).get_table_names())
    extra = "".join(f" AND NOT EXISTS (SELECT 1 FROM {t} x WHERE x.manager_id=m.manager_id)" for t in ("trophies", "manager_season_claims") if t in tables)
    return [r[0] for r in conn.execute(text(f"""SELECT m.manager_id FROM managers m
        WHERE EXISTS (SELECT 1 FROM manager_appointments a WHERE a.manager_id=m.manager_id AND a.role='assistant')
        AND NOT EXISTS (SELECT 1 FROM manager_appointments a WHERE a.manager_id=m.manager_id AND a.role<>'assistant')
        AND NOT EXISTS (SELECT 1 FROM match_managers mm WHERE mm.manager_id=m.manager_id){extra}"""))]

def purge_assistants(conn):
    """Permanently delete appointment records marked 'assistant' and managers left with no other record. The decisions stay, so a re-ingestion
    (which re-creates these records from the sources) removes them again. Returns (appointments_deleted, managers_deleted)."""
    orphans = _orphans(conn)
    keep = [int(i) for i in suspect_assistants(conn).appointment_id] or [-1]        # never delete suspected real head coaches
    P = {"keep": keep}
    conn.execute(text("DELETE FROM match_managers WHERE appointment_id IN (SELECT appointment_id FROM manager_appointments WHERE role='assistant' AND appointment_id NOT IN :keep)").bindparams(bindparam("keep", expanding=True)), P)
    n = conn.execute(text("DELETE FROM manager_appointments WHERE role='assistant' AND appointment_id NOT IN :keep").bindparams(bindparam("keep", expanding=True)), P).rowcount
    tables = set(__import__("sqlalchemy").inspect(conn).get_table_names())
    for m in orphans:
        if "manager_aliases" in tables: conn.execute(text("DELETE FROM manager_aliases WHERE manager_id=:m"), {"m": m})
        conn.execute(text("DELETE FROM managers WHERE manager_id=:m"), {"m": m})
    return n, len(orphans)


def suspect_assistants(conn):
    """Records marked 'assistant' whose manager is named by Transfermarkt (VERIFIED) as head coach for matches of that same club: almost certainly a real
    head coach demoted because of a date overlap. Returns a DataFrame."""
    return pd.read_sql(text("""SELECT a.appointment_id, a.manager_id, a.club_id, g.canonical_name AS manager, c.canonical_name AS club, count(DISTINCT mm.match_id) AS verified_matches
        FROM manager_appointments a JOIN managers g ON g.manager_id=a.manager_id JOIN clubs c ON c.club_id=a.club_id
        JOIN match_managers mm ON mm.manager_id=a.manager_id AND mm.club_id=a.club_id AND mm.attribution_confidence='VERIFIED'
        WHERE a.role='assistant' GROUP BY a.appointment_id, a.manager_id, a.club_id, g.canonical_name, c.canonical_name ORDER BY verified_matches DESC"""), conn)

def restore_suspects(conn):
    """Undo those demotions: role back to 'unknown', drop the matching 'assistant' decisions (so re-ingestion does not re-apply them), re-attribute."""
    sus = suspect_assistants(conn)
    for r in sus.itertuples():
        conn.execute(text("UPDATE manager_appointments SET role='unknown' WHERE appointment_id=:i"), {"i": int(r.appointment_id)})
        conn.execute(text("DELETE FROM manual_decisions WHERE action='assistant' AND manager_id=:m AND club_id=:c"), {"m": int(r.manager_id), "c": int(r.club_id)})
    reattribute(conn, set(int(c) for c in sus.club_id))
    return len(sus)
