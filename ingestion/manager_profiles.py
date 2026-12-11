"""Fills manager date of birth and nationality from Wikidata, by Wikidata ID (never by name guessing).

Only managers that already have a wikidata_id AND miss a birth date or a nationality are queried (50 ids per API call, CC0 data).
Existing values are never overwritten. Birth-date precision is stored (day / month / year); a year-only date is stored as 1 January with precision 'year'.
Nationality = country-of-citizenship (P27) statements without an end date, joined with '/'. A manager Wikidata has nothing for stays empty.
Run: python -m ingestion.manager_profiles      (or the button on the Data Quality page)"""
import datetime, json, pathlib, sys, time, urllib.error, urllib.parse, urllib.request
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))

API = "https://www.wikidata.org/w/api.php"
UA = {"User-Agent": "football-manager-research/0.1 (personal research project)"}
PREC = {11: "day", 10: "month", 9: "year"}

_last = [0.0]
def _get(params: dict, retries: int = 6, pause: float = 1.2) -> dict:
    """One Wikidata API call: at most one request per `pause` seconds; HTTP 429/503 are retried after the server's Retry-After (or a growing wait)."""
    url = API + "?" + urllib.parse.urlencode({**params, "format": "json"})
    for i in range(retries):
        time.sleep(max(0.0, pause - (time.time() - _last[0])))
        try:
            _last[0] = time.time()
            return json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read())
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or i == retries - 1: raise
            try: wait = float(e.headers.get("Retry-After", ""))
            except ValueError: wait = 0
            time.sleep(min(max(wait, 15 * (i + 1)), 120))
        except Exception:
            if i == retries - 1: raise
            time.sleep(3 * (i + 1))

def fetch_entities(ids, get=_get) -> dict:
    return get({"action": "wbgetentities", "ids": "|".join(ids), "props": "claims", "languages": "en"}).get("entities", {})

def fetch_labels(ids, get=_get) -> dict:
    out = {}
    ids = sorted(set(ids))
    for i in range(0, len(ids), 50):
        ents = get({"action": "wbgetentities", "ids": "|".join(ids[i:i + 50]), "props": "labels", "languages": "en"}).get("entities", {})
        out.update({q: e.get("labels", {}).get("en", {}).get("value") for q, e in ents.items()})
    return out

def parse_dob(entity: dict):
    """-> (iso_date, precision) or (None, None). Uses the best-ranked P569 statement with a usable value; ignores 'unknown value' and anything coarser than a year."""
    claims = [c for c in entity.get("claims", {}).get("P569", []) if c.get("rank") != "deprecated"]
    claims.sort(key=lambda c: 0 if c.get("rank") == "preferred" else 1)
    for c in claims:
        v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
        if not v or v.get("precision") not in PREC: continue
        t = v["time"].lstrip("+")                          # '+1964-05-12T00:00:00Z'  (month/day may be 00 when imprecise)
        y, mo, d = t[:10].split("-")
        prec = PREC[v["precision"]]
        if y.startswith("-") or not y.isdigit(): continue
        return f"{int(y):04d}-{(mo if mo != '00' else '01')}-{(d if d != '00' else '01')}", prec
    return None, None

def parse_nationality_ids(entity: dict) -> list:
    """Country-of-citizenship (P27) QIDs that have no end-time qualifier (P582), in statement order, without duplicates."""
    out = []
    for c in entity.get("claims", {}).get("P27", []):
        if c.get("rank") == "deprecated" or "P582" in c.get("qualifiers", {}): continue
        v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
        if v and v.get("id") and v["id"] not in out: out.append(v["id"])
    return out

def build(engine, get=_get, limit=None, batch=50) -> dict:
    """Processes managers in batches and saves after every batch, so an interruption or a rate limit loses nothing; run it again to continue."""
    with engine.connect() as c:
        rows = c.execute(text("SELECT manager_id, wikidata_id, date_of_birth, nationality FROM managers WHERE wikidata_id IS NOT NULL AND (date_of_birth IS NULL OR nationality IS NULL) ORDER BY manager_id")).fetchall()
    if limit: rows = rows[:limit]
    out = dict(queried=0, birth_dates_added=0, nationalities_added=0, total=len(rows), stopped=None); labels = {}
    for i in range(0, len(rows), batch):
        chunk = rows[i:i + batch]
        try:
            ents = fetch_entities([r.wikidata_id for r in chunk], get)
            need = {q for e in ents.values() for q in parse_nationality_ids(e)} - set(labels)
            if need: labels.update(fetch_labels(need, get))
        except Exception as e:
            out["stopped"] = f"{type(e).__name__}: {e}"; break
        with engine.begin() as c:
            for r in chunk:
                e = ents.get(r.wikidata_id)
                if not e or "missing" in e: continue
                dob, prec = parse_dob(e) if r.date_of_birth is None else (None, None)
                nat = "/".join(labels[q] for q in parse_nationality_ids(e) if labels.get(q)) if r.nationality is None else None
                if dob: c.execute(text("UPDATE managers SET date_of_birth=:d, dob_precision=:p WHERE manager_id=:m AND date_of_birth IS NULL"), {"d": datetime.date.fromisoformat(dob), "p": prec, "m": r.manager_id}); out["birth_dates_added"] += 1
                if nat: c.execute(text("UPDATE managers SET nationality=:n WHERE manager_id=:m AND nationality IS NULL"), {"n": nat, "m": r.manager_id}); out["nationalities_added"] += 1
        out["queried"] += len(chunk)
    print(out); return out

def main():
    from database.connection import engine
    return build(engine)

if __name__ == "__main__": main()
