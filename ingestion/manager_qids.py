"""Find the Wikidata id of managers that have none (LMA-only and Transfermarkt-only records), so their birth date, nationality and photo can be filled.

Evidence (Wikidata, CC0) - no free-text name search:
  1. the coaching spells already downloaded (data/raw/wikidata/spells_*.json), and
  2. every person Wikidata links to one of our clubs that has a Wikidata id: head coach (club P286), coach of (person P6087) or player (P54), with or without
     dates; fetched once per batch of clubs into data/raw/wikidata/club_people/*.json (re-runs reuse the saved files).
  A Wikidata person is the same manager only when
    * the names are identical after canonicalisation (accents, punctuation, common nicknames: analytics.names.person_key), and
    * Wikidata links that person to a club this manager has a spell or a named match at (any date), and
    * exactly one Wikidata person fits.
  If that Wikidata id already belongs to another manager record, the two records are the same person: they are merged (stored as a manual decision, so it is
  re-applied after every rebuild; the merge refuses if birth dates differ).
Everything decided is written to data/processed/research/manager_qid_matches.csv.   Run: python -m ingestion.manager_qids   (then manager_profiles, wikidata_images)"""
import collections, pathlib, sys
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from analytics.names import person_key
from processing.normalize_clubs import norm
from processing.build_appointments import load_wikidata


def candidates(W: pd.DataFrame):
    """(person_key, club_id) -> set of Wikidata ids, from the spells (head-coach and staff side alike: only used to identify the person)."""
    idx = collections.defaultdict(set)
    for r in W.itertuples():
        if isinstance(r.name, str) and r.qid: idx[(person_key(r.name), int(r.club))].add(r.qid)
    return idx


CLUB_PEOPLE = ROOT / "data/raw/wikidata/club_people"

def q_club_people(qids):
    vals = " ".join(f"wd:{q}" for q in qids)
    return f"""SELECT DISTINCT ?p ?pLabel ?club WHERE {{ VALUES ?club {{ {vals} }}
  {{ ?club wdt:P286 ?p }} UNION {{ ?p wdt:P6087 ?club }} UNION {{ ?p wdt:P54 ?club }}
  ?p wdt:P31 wd:Q5 .
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en,fr,de,es,it,nl,pt,el,tr". }} }}"""

def fetch_club_people(club_qids, batch=25, offline=False):
    """-> list of (person qid, label, club qid). One SPARQL query per batch of clubs, saved to disk; saved batches are never fetched again."""
    import hashlib, json, time
    CLUB_PEOPLE.mkdir(parents=True, exist_ok=True); out = []; qs = sorted(set(club_qids))
    for i in range(0, len(qs), batch):
        part = qs[i:i + batch]; f = CLUB_PEOPLE / (hashlib.sha1(" ".join(part).encode()).hexdigest()[:16] + ".json")
        if not f.exists():
            if offline: continue
            from ingestion.wikidata_loader import run
            try: rows = run(q_club_people(part))
            except Exception as e:                                                   # Wikidata throttles hard (1 query/min): keep what is saved, finish later
                print(f"  stopped at clubs {i}/{len(qs)} ({str(e)[:60]}); run again later to fetch the rest", flush=True); offline = True; continue
            f.write_text(json.dumps(rows)); print(f"  clubs {i + len(part)}/{len(qs)}: {len(rows)} people", flush=True); time.sleep(65)
        for r in json.loads(f.read_text()):
            g = lambda k: r.get(k, {}).get("value")
            if g("p") and g("club"): out.append((g("p").split("/")[-1], g("pLabel"), g("club").split("/")[-1]))
    return out


def main(eng=None, offline=False):
    if eng is None:
        from database.connection import engine as eng
    out = []; stats = collections.Counter()
    with eng.begin() as c:
        clubs = pd.read_sql(text("SELECT club_id, canonical_name, country FROM clubs"), c)
        countries = {k: {norm(n): int(i) for i, n in zip(g.club_id, g.canonical_name)} for k, g in clubs.groupby("country")}
        cid = {(r.country, r.canonical_name): int(r.club_id) for r in clubs.itertuples()}
        aliases = {}
        f = ROOT / "data/reference/club_alias_decisions.csv"
        if f.exists():
            for r in pd.read_csv(f).itertuples():
                if (r.country, r.canonical_name) in cid: aliases[r.wikidata_qid] = cid[(r.country, r.canonical_name)]
        for r in c.execute(text("SELECT club_id, wikidata_id FROM clubs WHERE wikidata_id IS NOT NULL")): aliases.setdefault(r.wikidata_id, int(r.club_id))
        W = load_wikidata(str(ROOT / "data/raw"), None, countries, aliases)
        idx = candidates(W)
        cq = {r.wikidata_id: int(r.club_id) for r in c.execute(text("SELECT club_id, wikidata_id FROM clubs WHERE wikidata_id IS NOT NULL"))}
        for pq, label, club in fetch_club_people(list(cq), offline=offline):
            if label and not label.startswith("Q") and club in cq: idx[(person_key(label), cq[club])].add(pq)
        mg = pd.read_sql(text("SELECT manager_id, canonical_name, wikidata_id, date_of_birth FROM managers"), c)
        owner = {q: int(m) for q, m in zip(mg.wikidata_id, mg.manager_id) if isinstance(q, str)}
        names = collections.defaultdict(set)
        for r in mg.itertuples(): names[int(r.manager_id)].add(r.canonical_name)
        for r in c.execute(text("SELECT manager_id, alias FROM manager_aliases")): names[int(r.manager_id)].add(r.alias)
        where = collections.defaultdict(set)
        for r in c.execute(text("SELECT DISTINCT manager_id, club_id FROM manager_appointments UNION SELECT DISTINCT manager_id, club_id FROM match_managers WHERE attribution_confidence='VERIFIED'")):
            where[int(r.manager_id)].add(int(r.club_id))
        todo = mg[mg.wikidata_id.isna()]
        merges = []
        for r in todo.itertuples():
            m = int(r.manager_id); keys = {person_key(n) for n in names[m] if isinstance(n, str)}
            hits = set().union(*[idx.get((k, cl), set()) for k in keys for cl in where[m]]) if keys and where[m] else set()
            if len(hits) != 1: stats["no match" if not hits else "several Wikidata people fit"] += 1; continue
            q = next(iter(hits)); o = owner.get(q)
            if o is None:
                c.execute(text("UPDATE managers SET wikidata_id=:q WHERE manager_id=:m AND wikidata_id IS NULL"), {"q": q, "m": m})
                owner[q] = m; stats["Wikidata id added"] += 1
                out.append(dict(manager_id=m, manager=r.canonical_name, wikidata_id=q, action="id added", other_manager_id=None))
            elif o != m:
                merges.append((o, m, r.canonical_name, q))
        from processing.merge import record_merge
        clubs_touched = set()
        for keep, drop, nm, q in merges:
            try:
                clubs_touched |= record_merge(c, keep, drop, note=f"same Wikidata person {q} (name + club in Wikidata coaching spells)", reattr=False)
                stats["merged into the record that has this Wikidata id"] += 1
                out.append(dict(manager_id=drop, manager=nm, wikidata_id=q, action="merged", other_manager_id=keep))
            except ValueError as e:
                stats["merge refused"] += 1; out.append(dict(manager_id=drop, manager=nm, wikidata_id=q, action=f"merge refused: {e}", other_manager_id=keep))
        if clubs_touched:
            from processing.decisions import reattribute
            reattribute(c, clubs_touched)
    p = ROOT / "data/processed/research"; p.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(out).to_csv(p / "manager_qid_matches.csv", index=False)
    print(dict(stats))

if __name__ == "__main__": main(offline="--offline" in sys.argv)
