"""Finds Wikidata IDs for clubs that have none, so badges (P154) can be linked. Strict by design: a club is matched only when exactly ONE search
candidate (a) is an association football club (P31 = Q476028), (b) has a label or alias equal to the club name after normalisation, and
(c) sits in the club's country (England/Scotland/Wales/Northern Ireland also accept United Kingdom). Ambiguous or unmatched clubs are left empty and listed
in data/processed/research/club_wikidata_unmatched.csv for review. Existing IDs are never changed; an ID already used by another club is never reused."""
import csv, pathlib, re, sys, unicodedata
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from ingestion.manager_profiles import _get, fetch_labels

FOOTBALL_CLUB = "Q476028"
UK = {"england", "scotland", "wales", "northern ireland"}
DROP = {"fc", "afc", "cf", "sc", "ac", "as", "ssc", "fk", "sk", "bk", "if", "cd", "ud", "rc", "rcd", "sv", "vfb", "vfl", "tsv", "fsv", "us", "ss", "the"}

def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9 ]+", " ", s.replace(".", "").replace("&", " and "))
    return " ".join(w for w in s.split() if w not in DROP)

def country_ok(club_country, labels) -> bool:
    cc = (club_country or "").strip().lower(); ls = {l.lower() for l in labels if l}
    if not cc: return False
    return cc in ls or (cc in UK and "united kingdom" in ls)

def _claim_ids(ent, prop):
    out = []
    for c in ent.get("claims", {}).get(prop, []):
        v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
        if isinstance(v, dict) and v.get("id"): out.append(v["id"])
    return out

def match_club(name, country, cands, ents, country_label):
    """-> (qid, reason). cands = candidate QIDs from the search; ents = their entities; country_label = {qid: label}."""
    ok = []
    for q in cands:
        e = ents.get(q);
        if not e: continue
        if FOOTBALL_CLUB not in _claim_ids(e, "P31"): continue
        names = [e.get("labels", {}).get("en", {}).get("value")] + [a.get("value") for a in e.get("aliases", {}).get("en", [])]
        if norm(name) not in {norm(n) for n in names if n}: continue
        if not country_ok(country, [country_label.get(c) for c in _claim_ids(e, "P17")]): continue
        ok.append(q)
    return (ok[0], "matched") if len(ok) == 1 else (None, "ambiguous" if ok else "no confident match")

def build(engine, get=_get, progress=None, limit=None, skip_ids=(), on_try=None) -> dict:
    with engine.begin() as c:
        rows = c.execute(text("""SELECT club_id, canonical_name, country FROM clubs WHERE wikidata_id IS NULL AND COALESCE(country, '') NOT IN ('', 'Unknown')
            AND club_id IN (SELECT x FROM (SELECT home_team_id x FROM matches UNION ALL SELECT away_team_id FROM matches) t GROUP BY x HAVING count(*) >= 6) ORDER BY club_id""")).fetchall()
        used = {r[0] for r in c.execute(text("SELECT wikidata_id FROM clubs WHERE wikidata_id IS NOT NULL"))}
    rows = [r for r in rows if r[0] not in set(skip_ids)]
    if limit: rows = rows[:limit]
    res = {"total": len(rows), "matched": 0, "ambiguous": 0, "none": 0, "stopped": None}; unmatched = []
    cache_country = {}
    for n, (cid, name, country) in enumerate(rows, 1):
        if progress: progress(n, len(rows), res)
        try:
            hits = get({"action": "wbsearchentities", "search": name, "language": "en", "type": "item", "limit": 8}).get("search", [])
            cands = [h["id"] for h in hits]
            ents = get({"action": "wbgetentities", "ids": "|".join(cands), "props": "claims|labels|aliases", "languages": "en"}).get("entities", {}) if cands else {}
            need = {c for e in ents.values() for c in _claim_ids(e, "P17")} - set(cache_country)
            if need: cache_country.update(fetch_labels(need, get=get))
        except Exception as e:
            res["stopped"] = str(e)[:120]; break
        q, why = match_club(name, country, cands, ents, cache_country)
        if on_try: on_try(cid)
        if q and q not in used:
            with engine.begin() as c: c.execute(text("UPDATE clubs SET wikidata_id=:q WHERE club_id=:i AND wikidata_id IS NULL"), {"q": q, "i": cid})
            used.add(q); res["matched"] += 1
        else:
            res["ambiguous" if why == "ambiguous" or q else "none"] += 1; unmatched.append((cid, name, country, why if not q else "id already used by another club"))
    out = ROOT / "data/processed/research/club_wikidata_unmatched.csv"; out.parent.mkdir(parents=True, exist_ok=True)
    new = not out.exists()
    with open(out, "a", newline="") as f:
        w = csv.writer(f)
        if new: w.writerow(["club_id", "name", "country", "reason"])
        w.writerows(unmatched)
    return res
