"""Merge duplicate manager records (same person under two spellings/sources). Moves every reference to the kept manager, keeps the old name as an alias,
and is stored as a manual decision so it is re-applied after every re-ingestion. Refuses when two different Wikidata ids or birth dates are involved."""
import json
from sqlalchemy import text, bindparam, inspect
from processing.decisions import key_of, key_to_id, reattribute

def _info(conn, mid):
    return conn.execute(text("SELECT manager_id, canonical_name, wikidata_id, date_of_birth, nationality, external_ids FROM managers WHERE manager_id=:i"), {"i": mid}).fetchone()

def merge(conn, keep, drop):
    """Returns the set of club ids whose attribution must be recomputed (empty if nothing to do)."""
    if keep == drop: return set()
    k, d = _info(conn, keep), _info(conn, drop)
    if k is None or d is None: return set()
    if k.wikidata_id and d.wikidata_id and k.wikidata_id != d.wikidata_id: raise ValueError(f"{k.canonical_name} and {d.canonical_name} have different Wikidata ids")
    if k.date_of_birth and d.date_of_birth and str(k.date_of_birth)[:10] != str(d.date_of_birth)[:10]: raise ValueError(f"{k.canonical_name} and {d.canonical_name} have different birth dates")
    P = {"k": keep, "d": drop}; tables = set(inspect(conn).get_table_names())
    clubs = {int(r[0]) for r in conn.execute(text("SELECT DISTINCT club_id FROM manager_appointments WHERE manager_id=:d"), P)}
    # appointments: a record identical in (club, start, source) to one the kept manager has is dropped; its match rows are repointed first
    coll = conn.execute(text("""SELECT d.appointment_id AS did, k.appointment_id AS kid FROM manager_appointments d JOIN manager_appointments k
        ON k.manager_id=:k AND k.club_id=d.club_id AND k.start_date=d.start_date AND k.source_id=d.source_id WHERE d.manager_id=:d"""), P).fetchall()
    for r in coll:
        conn.execute(text("UPDATE match_managers SET appointment_id=:kid WHERE appointment_id=:did"), {"kid": r.kid, "did": r.did})
        conn.execute(text("DELETE FROM manager_appointments WHERE appointment_id=:did"), {"did": r.did})
    conn.execute(text("UPDATE manager_appointments SET manager_id=:k WHERE manager_id=:d"), P)
    conn.execute(text("""DELETE FROM match_managers WHERE manager_id=:d AND EXISTS (SELECT 1 FROM match_managers x
        WHERE x.manager_id=:k AND x.match_id=match_managers.match_id AND x.club_id=match_managers.club_id)"""), P)
    conn.execute(text("UPDATE match_managers SET manager_id=:k WHERE manager_id=:d"), P)
    for t in ("trophies", "manager_season_claims", "manager_aliases"):
        if t in tables: conn.execute(text(f"UPDATE {t} SET manager_id=:k WHERE manager_id=:d"), P)
    if d.wikidata_id and not k.wikidata_id:
        conn.execute(text("UPDATE managers SET wikidata_id=NULL WHERE manager_id=:d"), P); conn.execute(text("UPDATE managers SET wikidata_id=:q WHERE manager_id=:k"), {"q": d.wikidata_id, "k": keep})
    conn.execute(text("UPDATE managers SET date_of_birth=COALESCE(date_of_birth,:b), nationality=COALESCE(nationality,:n) WHERE manager_id=:k"), {"b": d.date_of_birth, "n": d.nationality, "k": keep})
    if "manager_aliases" in tables and d.canonical_name != k.canonical_name and not conn.execute(text("SELECT 1 FROM manager_aliases WHERE manager_id=:k AND alias=:a"), {"k": keep, "a": d.canonical_name}).fetchone():
        conn.execute(text("INSERT INTO manager_aliases(manager_id, alias, match_method, review_status) VALUES (:k,:a,'manual_merge','confirmed')"), {"k": keep, "a": d.canonical_name})
    conn.execute(text("DELETE FROM managers WHERE manager_id=:d"), P)
    return clubs

def _strip_identity(conn, mid):
    """the duplicate carries someone else's Wikidata id / birth date (a namesake): drop them before merging"""
    conn.execute(text("UPDATE managers SET wikidata_id=NULL, date_of_birth=NULL, nationality=NULL WHERE manager_id=:d"), {"d": mid})

def record_merge(conn, keep, drop, note="", reattr=True, wrong_identity=False):
    k, d = _info(conn, keep), _info(conn, drop)
    keep_key, drop_key = key_of(k.external_ids, keep), key_of(d.external_ids, drop)
    if wrong_identity: _strip_identity(conn, drop)
    clubs = merge(conn, keep, drop)
    conn.execute(text("INSERT INTO manual_decisions(club_id,manager_key,manager_id,action,pair_key,before_json,note,decided_at) VALUES (NULL,:dk,:d,'merge',:pk,:b,:n,:t)"),
                 {"dk": drop_key, "d": drop, "pk": f"merge|{drop_key}", "b": json.dumps({"keep_key": keep_key, "keep_name": k.canonical_name, "drop_name": d.canonical_name, "wrong_identity": wrong_identity}), "n": note,
                  "t": str(__import__("pandas").Timestamp.now())[:19]})
    if reattr: reattribute(conn, clubs)
    return clubs

def wrong_identity_keys(conn):
    return {r.manager_key for r in conn.execute(text("SELECT manager_key, before_json FROM manual_decisions WHERE action='merge'")).fetchall()
            if json.loads(r.before_json).get("wrong_identity")}

def merge_map(conn):
    """{drop_key: keep_key} from stored merge decisions (followed transitively)."""
    m = {}
    for r in conn.execute(text("SELECT manager_key, before_json FROM manual_decisions WHERE action='merge' ORDER BY decision_id")).fetchall():
        m[r.manager_key] = json.loads(r.before_json)["keep_key"]
    for dk in list(m):
        seen = {dk}
        while m[dk] in m and m[dk] not in seen: seen.add(m[dk]); m[dk] = m[m[dk]]
    return m

def apply_merges(conn):
    """Re-apply stored merges (loaders recreate the duplicate records). Returns number applied."""
    k2i = key_to_id(conn); n = 0; clubs = set(); wrong = wrong_identity_keys(conn)
    for dk, kk in merge_map(conn).items():
        d, k = k2i.get(dk), k2i.get(kk)
        if d and k and d != k:
            if dk in wrong: _strip_identity(conn, d)
            try: clubs |= merge(conn, k, d); n += 1
            except ValueError: pass
    return n
