"""Apply hand-reviewed corrections, each with its evidence, so they survive every rebuild.

data/reference/review_decisions.csv   action, manager_key, keep_key, club, span_start, span_end, action_date, evidence
    merge            manager_key (the duplicate) -> keep_key
    merge_namesake   same, but the duplicate carries a namesake's Wikidata id / birth date, which is dropped
    end_on/start_on  move the end/start of manager_key's LMA/Wikidata spell(s) at club that overlap span_start..span_end to action_date
    assistant        those spell(s) were as assistant, not manager
data/reference/manual_appointments.csv   manager_key, manager_name, club, start, end, evidence
    a spell missing from every source (e.g. a second spell); stored with source 'manual_review', exact dates.

Run: python -m processing.apply_review   (idempotent; re-attributes the clubs it touches)"""
import json, pathlib, sys
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
REF = ROOT / "data/reference"


def _source(conn):
    sid = conn.execute(text("SELECT source_id FROM data_sources WHERE source_name='manual_review'")).scalar()
    if sid is None:
        sid = conn.execute(text("""INSERT INTO data_sources(source_name, source_url, license, collection_date, reliability_notes)
            VALUES ('manual_review', NULL, 'own work', CURRENT_DATE, 'hand-checked appointments; evidence in data/reference/manual_appointments.csv') RETURNING source_id""")).scalar_one()
    return sid


def _club(conn, name):
    ids = [r[0] for r in conn.execute(text("SELECT club_id FROM clubs WHERE canonical_name=:n"), {"n": name})]
    if len(ids) != 1: raise ValueError(f"club '{name}': {len(ids)} matches")
    return ids[0]


def _manager(conn, key):
    """a manager key, or 'name:<exact canonical name>' (must be unique)"""
    from processing.decisions import key_to_id
    from processing.merge import merge_map
    if key.startswith("name:"):
        ids = [r[0] for r in conn.execute(text("SELECT manager_id FROM managers WHERE canonical_name=:n"), {"n": key[5:]})]
        if len(ids) != 1: print(f"  name not unique/unknown ({len(ids)}): {key}"); return None
        return ids[0]
    k = merge_map(conn).get(key, key)
    return key_to_id(conn).get(k)


def _manager_or_create(conn, key, name):
    """by key; else a unique manager with exactly this name; else a new record keyed `key` (use 'manual:<name>')."""
    mid = _manager(conn, key)
    if mid: return mid
    ids = [r[0] for r in conn.execute(text("SELECT manager_id FROM managers WHERE canonical_name=:n"), {"n": name})]
    if len(ids) == 1: return ids[0]
    if len(ids) > 1: print("  ambiguous manager name, skipped:", name); return None
    return conn.execute(text("INSERT INTO managers(canonical_name, external_ids) VALUES (:n, CAST(:e AS jsonb)) RETURNING manager_id"),
                        {"n": name, "e": json.dumps({"pkey": key})}).scalar_one()


def load_manual_appointments(conn):
    """(re)insert data/reference/manual_appointments.csv. Returns the clubs touched."""
    f = REF / "manual_appointments.csv"
    sid = _source(conn)
    old = {int(r[0]) for r in conn.execute(text("SELECT DISTINCT club_id FROM manager_appointments WHERE source_id=:s"), {"s": sid})}
    conn.execute(text("UPDATE match_managers SET appointment_id=NULL WHERE appointment_id IN (SELECT appointment_id FROM manager_appointments WHERE source_id=:s)"), {"s": sid})
    conn.execute(text("DELETE FROM manager_appointments WHERE source_id=:s"), {"s": sid})
    if not f.exists(): return old
    clubs = set(old)
    for r in pd.read_csv(f).itertuples():
        mid = _manager_or_create(conn, r.manager_key, r.manager_name)
        if mid is None: print("  manual appointment skipped:", r.manager_key); continue
        cid = _club(conn, r.club); clubs.add(cid)
        conn.execute(text("""INSERT INTO manager_appointments(manager_id,club_id,start_date,start_precision,end_date,end_precision,role,source_id,source_record,confidence_level)
            VALUES (:m,:c,:sd,'day',:ed,'day','permanent',:s,:rec,'HIGH') ON CONFLICT (manager_id,club_id,start_date,source_id) DO NOTHING"""),
            {"m": mid, "c": cid, "sd": r.start, "ed": None if pd.isna(r.end) else r.end, "s": sid, "rec": json.dumps({"evidence": r.evidence})})
    return clubs


def apply_decisions(conn):
    from processing.decisions import record, reattribute
    from processing.merge import record_merge
    f = REF / "review_decisions.csv"
    if not f.exists(): return set(), 0
    done = {r[0] for r in conn.execute(text("SELECT DISTINCT pair_key FROM manual_decisions"))}
    clubs, n = set(), 0
    for r in pd.read_csv(f, dtype=str).itertuples():
        if r.action in ("merge", "merge_namesake"):
            k, d = _manager(conn, r.keep_key), _manager(conn, r.manager_key)
            if r.manager_key.startswith("name:"):
                if d is None: continue                                   # merged earlier (the name is now only an alias)
                from processing.decisions import key_of
                pk = "merge|" + key_of(conn.execute(text("SELECT external_ids FROM managers WHERE manager_id=:i"), {"i": d}).scalar(), d)
            else: pk = f"merge|{r.manager_key}"
            if pk in done: continue
            if not k or not d or k == d: print("  merge skipped:", r.manager_key, "->", r.keep_key); continue
            try:
                with conn.begin_nested():
                    clubs |= record_merge(conn, k, d, note=r.evidence, reattr=False, wrong_identity=r.action == "merge_namesake"); n += 1
            except ValueError as e: print("  merge refused:", r.manager_key, "->", r.keep_key, ":", e)
        else:
            pk = f"review|{r.manager_key}|{r.club}|{r.action}|{r.span_start}"
            if pk in done: continue
            mid = _manager(conn, r.manager_key)
            if not mid: print("  decision skipped, unknown manager:", r.manager_key); continue
            cid = _club(conn, r.club)
            record(conn, [dict(club_id=cid, manager_key=r.manager_key, manager_id=mid, span_start=r.span_start, span_end=r.span_end,
                               action=r.action, action_date=None if pd.isna(r.action_date) else r.action_date)], pk, note=r.evidence)
            clubs.add(cid); n += 1
    return clubs, n


def main(eng=None):
    if eng is None:
        from database.connection import engine as eng
    from processing.decisions import reattribute
    with eng.begin() as c:
        clubs, n = apply_decisions(c)
        clubs |= load_manual_appointments(c)
        if clubs: reattribute(c, clubs)
    print(f"review decisions applied now: {n}; clubs re-attributed: {len(clubs)}")


if __name__ == "__main__": main()
