"""Merge manager records that Transfermarkt created for a person we already had under another spelling ('Xavi' / 'Xavi Hernandez', 'Gus Poyet' / 'Gustavo Poyet',
'Sir Alex Ferguson' / 'Alex Ferguson'). Such duplicates split a career in two.

Evidence for each Transfermarkt-created record T (pkey 'tm:...'), all required:
  * on T's named matches, the date-window attribution from our appointment sources (LMA / Wikidata) points to ONE other manager W on >= 80% of the matches where they give
    one definite answer, over at least 5 matches (definite attributions only: HIGH or MEDIUM), and
  * the names are compatible: identical after canonicalisation, or one name's words are contained in the other's, or same surname and first initial,
    or nearly identical spelling (transliteration, e.g. Slutskiy / Slutsky).
Merges are stored as manual decisions (re-applied after every rebuild; refused if birth dates differ). Everything else is listed for review in
data/processed/research/tm_duplicate_review.csv.   Run: python -m processing.merge_tm_duplicates"""
import collections, json, pathlib, sys
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from analytics.names import tokens, same_person, person_key
from processing.manager_match_mapping import attribute
from processing.open_end import with_floors


def compatible(a, b):
    ta, tb = set(tokens(a)) - {"sir"}, set(tokens(b)) - {"sir"}
    if not ta or not tb: return False
    if same_person(a, b) or ta <= tb or tb <= ta: return True
    from rapidfuzz import fuzz
    return fuzz.ratio(person_key(a), person_key(b)) >= 88


def main(eng=None, dry=False):
    if eng is None:
        from database.connection import engine as eng
    rows = []
    with eng.begin() as c:
        v = pd.read_sql(text("""SELECT mm.match_id, mm.club_id, mm.manager_id AS t, m.match_date AS date FROM match_managers mm JOIN matches m USING(match_id)
            JOIN managers g ON g.manager_id = mm.manager_id WHERE mm.attribution_confidence='VERIFIED' AND g.external_ids->>'pkey' LIKE 'tm:%'"""), c, parse_dates=["date"])
        ap = pd.read_sql(text("""SELECT appointment_id, manager_id, club_id, start_date AS start, end_date AS "end", start_precision AS start_prec, end_precision AS end_prec, role, confidence_level AS conf, source_id
            FROM manager_appointments WHERE role <> 'assistant' AND source_id IN (SELECT source_id FROM data_sources WHERE source_name IN ('lma_english_football_managers','wikidata','manual_review','wikipedia_manager_lists','wikipedia_season_articles'))"""), c, parse_dates=["start", "end"])
        if v.empty or ap.empty: print("nothing to check"); return
        ap = with_floors(c, ap)
        r = attribute(v[["match_id", "date", "club_id"]].drop_duplicates(), ap.drop(columns="source_id"))
        r = r[r.confidence.isin(["HIGH", "MEDIUM"])]
        one = r.groupby(["match_id", "club_id"]).manager_id.agg(lambda s: s.iloc[0] if s.nunique() == 1 else None).dropna().rename("w").reset_index()
        x = v.merge(one, on=["match_id", "club_id"], how="left")
        names = dict(c.execute(text("SELECT manager_id, canonical_name FROM managers")).fetchall())
        merges = []
        for t, g in x.groupby("t"):
            n = int(g.w.notna().sum()); cnt = g.w.dropna().astype(int).value_counts()      # share among matches where our sources give one definite answer
            if not len(cnt): continue
            w, k = int(cnt.index[0]), int(cnt.iloc[0])
            if w == t: continue
            ok_votes = k >= 5 and k / n >= 0.8
            ok_name = compatible(names.get(t, ""), names.get(w, ""))
            row = dict(tm_manager_id=int(t), tm_name=names.get(t), other_manager_id=w, other_name=names.get(w), named_matches=n, agreeing=k, share=round(k / n, 2), names_compatible=ok_name)
            if ok_votes and ok_name: merges.append((w, int(t))); row["action"] = "merge"
            elif k >= 5 and k / n >= 0.5: row["action"] = "review"
            else: continue
            rows.append(row)
        done = 0
        if not dry and merges:
            from processing.merge import record_merge
            from processing.decisions import reattribute
            clubs = set()
            for keep, drop in merges:
                try: clubs |= record_merge(c, keep, drop, note="same person: Transfermarkt spelling, our date-window attribution agrees on >= 80% of matches", reattr=False); done += 1
                except ValueError as e:
                    for rr in rows:
                        if rr["tm_manager_id"] == drop: rr["action"] = f"merge refused: {e}"
            if clubs: reattribute(c, clubs)
    out = ROOT / "data/processed/research"; out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(out / "tm_duplicate_review.csv", index=False)
    print(f"Transfermarkt-created records checked: {v.t.nunique()}; merged: {done}; for review: {sum(1 for r in rows if r['action'] == 'review')}")

if __name__ == "__main__": main(dry="--dry" in sys.argv)
