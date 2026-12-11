"""Stores image LINKS (never copies of the files) for managers (Wikidata P18, portrait) and clubs (P154 logo, else P18) in external_ids.

Only rows that already have a wikidata_id are queried (50 per API call, one request per second). The link points at Wikimedia Commons
(Special:FilePath) and the file page (licence + author) is stored beside it so the UI can credit the source. Nothing is guessed or searched by name.
external_ids keys: image (display URL), image_page (Commons file page), image_prop (P18/P154). Rows without an image stay empty."""
import json, pathlib, sys, urllib.parse
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from ingestion.manager_profiles import _get

def _first_image(entity: dict, props):
    for p in props:
        cl = [c for c in entity.get("claims", {}).get(p, []) if c.get("rank") != "deprecated"]
        cl.sort(key=lambda c: 0 if c.get("rank") == "preferred" else 1)
        for c in cl:
            v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
            if isinstance(v, str) and v: return p, v
    return None, None

def links(fname: str):
    q = urllib.parse.quote(fname.replace(" ", "_"))
    return f"https://commons.wikimedia.org/wiki/Special:FilePath/{q}?width=240", f"https://commons.wikimedia.org/wiki/File:{q}"

def build(engine, kinds=("managers", "clubs"), get=_get, limit=None) -> dict:
    res = {"queried": 0, "found": 0, "stopped": None}
    for table, key, props in (("managers", "manager_id", ("P18",)), ("clubs", "club_id", ("P154", "P18"))):
        if table not in kinds: continue
        with engine.begin() as c:
            rows = c.execute(text(f"SELECT {key}, wikidata_id FROM {table} WHERE wikidata_id IS NOT NULL AND NOT (COALESCE(external_ids,'{{}}'::jsonb) ? 'image_checked')")).fetchall()
        if limit: rows = rows[:limit]
        for i in range(0, len(rows), 50):
            chunk = rows[i:i + 50]
            try: ents = get({"action": "wbgetentities", "ids": "|".join(r[1] for r in chunk), "props": "claims", "languages": "en"}).get("entities", {})
            except Exception as e: res["stopped"] = str(e)[:120]; return res
            with engine.begin() as c:
                for rid, qid in chunk:
                    prop, f = _first_image(ents.get(qid, {}), props)
                    patch = {"image_checked": True}
                    if f:
                        url, page = links(f); patch.update(image=url, image_page=page, image_prop=prop); res["found"] += 1
                    c.execute(text(f"UPDATE {table} SET external_ids = COALESCE(external_ids,'{{}}'::jsonb) || CAST(:p AS jsonb) WHERE {key}=:i"), {"p": json.dumps(patch), "i": rid})
            res["queried"] += len(chunk)
    return res


def main():
    """Photo links for managers (club badges are not used by the app)."""
    from database.connection import engine
    print(build(engine, kinds=("managers",)))


if __name__ == "__main__":
    main()
