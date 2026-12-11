"""Find LMA/Wikidata spells that were really assistant / staff jobs, using Transfermarkt's per-match head coaches (VERIFIED, 2012-13+).
A spell is marked 'assistant' (stored as a manual decision, note 'auto: transfermarkt', so it is re-applied on every rebuild) when
  * at least MIN_GAMES VERIFIED league team-matches of that club fall well inside the spell (its definite window), and
  * every one of them names someone else, and
  * the person is never the VERIFIED head coach of that club at any time, and
  * those games span at least half of the spell's 2012-07+ part (otherwise only its end is doubtful, which this does not decide), and
  * for >= 90% of those games the VERIFIED coach also has his own appointment record at the club covering that date (so the spell really overlaps
    a documented head coach; protects a real coach whose name differs between sources, e.g. Míchel / Miguel Ángel Sánchez Muñoz).
Spells already covered by the club's Wikipedia manager list are left alone (that list already supersedes them).
Run: python -m processing.auto_assistants [--dry]   -> data/processed/research/auto_assistants.csv"""
import json, pathlib, sys
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from processing.decisions import SRC_SQL, apply_one, key_of, reattribute
from processing.manager_match_mapping import _bounds
from processing.load_wiki_lists import pname
MIN_GAMES = 10
TM0 = pd.Timestamp("2012-07-01")


def plan(conn):
    ap = pd.read_sql(text(f"""SELECT a.appointment_id, a.manager_id, a.club_id, a.start_date AS start, a.end_date AS "end", a.start_precision AS sp, a.end_precision AS ep,
        a.role, m.canonical_name AS manager, m.external_ids, c.canonical_name AS club FROM manager_appointments a JOIN managers m USING(manager_id) JOIN clubs c USING(club_id)
        WHERE a.role NOT IN ('assistant') AND a.source_id IN (SELECT source_id FROM data_sources WHERE source_name IN ({SRC_SQL}) AND source_name <> 'manual_review')"""),
        conn, parse_dates=["start", "end"])
    v = pd.read_sql(text("""SELECT mm.club_id, x.match_date AS date, mm.manager_id FROM match_managers mm JOIN matches x USING(match_id) JOIN competitions k USING(competition_id)
        WHERE mm.attribution_confidence='VERIFIED' AND k.competition_type='league'"""), conn, parse_dates=["date"])
    names = {int(i): pname(n) for i, n in conn.execute(text("SELECT manager_id, canonical_name FROM managers"))}
    ver_people = v.assign(n=v.manager_id.map(names)).groupby("club_id").n.agg(set).to_dict()
    vby = {c: g for c, g in v.groupby("club_id")}
    try: wiki = {int(r[0]) for r in conn.execute(text("SELECT DISTINCT club_id FROM manager_appointments WHERE source_id=(SELECT source_id FROM data_sources WHERE source_name='wikipedia_manager_lists')"))}
    except Exception: wiki = set()
    today = pd.Timestamp.today().normalize(); out = []
    b = ap.assign(n=ap.manager_id.map(names), lo=[_bounds(x, p, False)[0] for x, p in zip(ap.start, ap.sp)],
                  hi=[_bounds(x, p, True)[1] if pd.notna(x) else today for x, p in zip(ap.end, ap.ep)])
    byclub = {c: g for c, g in b.groupby("club_id")}
    for r in ap[ap.club_id.isin(vby.keys()) & ~ap.club_id.isin(wiki)].itertuples():
        lo = _bounds(r.start, r.sp, False)[1]; hi = _bounds(r.end, r.ep, True)[0] if pd.notna(r.end) else None
        if hi is None or pd.isna(lo): continue                                     # open-ended spells: no definite window to test
        g = vby[r.club_id]; g = g[(g.date > lo) & (g.date < min(hi, today))]
        if len(g) < MIN_GAMES: continue
        if names.get(r.manager_id) in ver_people.get(r.club_id, set()): continue   # he was head coach there at some point: leave it to review
        if (g.manager_id.map(names) == names.get(r.manager_id)).any(): continue
        here = byclub.get(r.club_id)
        cov = [((here.n == names.get(m)) & (here.lo <= d) & (here.hi >= d)).any() for d, m in zip(g.date, g.manager_id)]
        if sum(cov) < 0.9 * len(g): continue
        w0, w1 = max(lo, TM0), min(hi, today)                                      # the part of the spell Transfermarkt could contradict
        if (g.date.max() - g.date.min()).days < 0.5 * (w1 - w0).days: continue    # most of it must be contradicted (else only the end is wrong)
        out.append(dict(appointment_id=r.appointment_id, manager_id=r.manager_id, manager_key=key_of(r.external_ids, r.manager_id), manager=r.manager, club_id=r.club_id,
                        club=r.club, start=r.start, end=r.end, verified_games=len(g), verified_coaches=", ".join(sorted({names.get(m, "") for m in g.manager_id}))[:200]))
    return pd.DataFrame(out)


def main(eng=None, dry=False):
    if eng is None:
        from database.connection import engine as eng
    with eng.begin() as c:
        p = plan(c)
        d = ROOT / "data/processed/research"; d.mkdir(parents=True, exist_ok=True); p.to_csv(d / "auto_assistants.csv", index=False)
        print(f"spells contradicted by every Transfermarkt match inside them: {len(p)}")
        if dry or p.empty: return p
        done = {r[0] for r in c.execute(text("SELECT pair_key FROM manual_decisions WHERE note='auto: transfermarkt'"))}
        for r in p.itertuples():
            pk = f"auto|{r.manager_key}|{r.club_id}|{str(r.start)[:10]}"
            if pk in done: continue
            dd = dict(club_id=int(r.club_id), span_start=str(r.start)[:10], span_end=str(r.end)[:10], action="assistant", action_date=None)
            before = apply_one(c, dd, int(r.manager_id))
            c.execute(text("""INSERT INTO manual_decisions(club_id,manager_key,manager_id,span_start,span_end,action,action_date,pair_key,before_json,note,decided_at)
                VALUES (:c,:k,:m,:ss,:se,'assistant',NULL,:pk,:b,'auto: transfermarkt',:t)"""),
                dict(c=int(r.club_id), k=r.manager_key, m=int(r.manager_id), ss=dd["span_start"], se=dd["span_end"], pk=pk, b=json.dumps(before), t=str(pd.Timestamp.now())[:19]))
        reattribute(c, set(int(x) for x in p.club_id))
        return p


if __name__ == "__main__":
    main(dry="--dry" in sys.argv)
