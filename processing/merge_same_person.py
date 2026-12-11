"""Merge manager records that are clearly one person: same name (after canonicalisation) AND the same full birth date.
These are careers split across sources (an LMA record, a Wikidata record, a Transfermarkt record for e.g. 'Alan Pardew').

Refused (listed for review instead) when:
  * the records carry two different Wikidata ids, or
  * merging would put the person in charge of two different clubs within 2 days (definite attributions), which would mean two people after all.
Same name with a missing birth date on one side is NOT merged (there really are two Gary Johnsons, two Rob Edwardses, ...): listed for review.
Merges are stored as manual decisions, so they are re-applied after every rebuild.     Run: python -m processing.merge_same_person [--dry]"""
import collections, pathlib, sys
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from analytics.names import person_key

OUT = ROOT / "data/processed/research/same_person_merges.csv"


def plan(mg: pd.DataFrame, busy: dict):
    """mg: manager_id, canonical_name, wikidata_id, date_of_birth, team_matches. busy: manager_id -> [(date, club)].
    Returns (merges [(keep, drop)], rows for the report)."""
    mg = mg.assign(k=mg.canonical_name.map(person_key))
    merges, rows = [], []
    for k, g in mg.groupby("k"):
        if len(g) < 2 or not k: continue
        dobs = g.date_of_birth.dropna().astype(str).str[:10].unique()
        qids = g.wikidata_id.dropna().unique()
        base = dict(name=g.canonical_name.iloc[0], records=len(g), ids=" ".join(map(str, g.manager_id)))
        if len(qids) > 1: rows.append({**base, "action": "review: different Wikidata ids"}); continue
        if len(dobs) != 1: rows.append({**base, "action": "review: birth dates differ" if len(dobs) > 1 else "review: no birth date"}); continue
        same = g[g.date_of_birth.astype(str).str[:10] == dobs[0]]
        if len(same) < len(g): rows.append({**base, "action": "review: birth date missing on some records"})
        if len(same) < 2: continue
        same = same.assign(hasq=same.wikidata_id.notna()).sort_values(["hasq", "team_matches"], ascending=False)
        keep = int(same.manager_id.iloc[0])
        for drop in same.manager_id.iloc[1:].astype(int):
            a, b = busy.get(keep, []), busy.get(drop, [])
            clash = next(((d1, c1, d2, c2) for d1, c1 in a for d2, c2 in b if c1 != c2 and abs((d1 - d2).days) <= 2), None)
            if clash:
                rows.append({**base, "keep": keep, "drop": drop, "action": f"review: two clubs within 2 days ({clash[0].date()} club {clash[1]} / {clash[2].date()} club {clash[3]})"})
                continue
            merges.append((keep, drop)); rows.append({**base, "keep": keep, "drop": drop, "action": "merge"})
            busy[keep] = a + b
    return merges, rows


def main(eng=None, dry=False):
    if eng is None:
        from database.connection import engine as eng
    with eng.begin() as c:
        mg = pd.read_sql(text("""SELECT g.manager_id, g.canonical_name, g.wikidata_id, g.date_of_birth, COUNT(mm.match_id) AS team_matches
            FROM managers g LEFT JOIN match_managers mm ON mm.manager_id=g.manager_id GROUP BY 1,2,3,4"""), c)
        busy = collections.defaultdict(list)
        for r in c.execute(text("""SELECT DISTINCT mm.manager_id, m.match_date, mm.club_id FROM match_managers mm JOIN matches m USING(match_id)
                                   WHERE mm.attribution_confidence IN ('VERIFIED','HIGH','MEDIUM')""")):
            busy[int(r.manager_id)].append((pd.Timestamp(r.match_date), int(r.club_id)))
        merges, rows = plan(mg, busy)
        done = 0
        if not dry and merges:
            from processing.merge import record_merge
            from processing.decisions import reattribute
            clubs = set()
            for keep, drop in merges:
                try: clubs |= record_merge(c, keep, drop, note="same person: identical name and birth date", reattr=False); done += 1
                except ValueError as e:
                    for r in rows:
                        if r.get("drop") == drop: r["action"] = f"merge refused: {e}"
            if clubs: reattribute(c, clubs)
    OUT.parent.mkdir(parents=True, exist_ok=True); pd.DataFrame(rows).to_csv(OUT, index=False)
    print(f"same-name groups looked at: {len({r['name'] for r in rows})}; merges planned: {len(merges)}; done: {done}; "
          f"for review: {sum(1 for r in rows if str(r['action']).startswith('review'))}  -> {OUT}")


if __name__ == "__main__": main(dry="--dry" in sys.argv)
