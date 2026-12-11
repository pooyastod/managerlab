"""Calibration against Transfermarkt per-match records (VERIFIED, 2012-13 onwards): for every VERIFIED team-match, what would the date-window
attribution (appointment sources only) have said? Accuracy by confidence x method, split by whether the club has a Wikipedia manager list.
A pick counts as correct when it is the same manager record or a record with the same normalised name (the same person stored twice).
Run: python -m processing.calibrate   -> data/processed/verification/calibration.csv (+ calibration_errors.csv)"""
import pathlib, sys
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from processing.manager_match_mapping import attribute
from processing.open_end import with_floors
from processing.load_wiki_lists import pname
from processing.decisions import ATTR_SQL


def main(eng=None):
    if eng is None:
        from database.connection import engine as eng
    with eng.connect() as c:
        v = pd.read_sql(text("""SELECT mm.match_id, x.match_date AS date, mm.club_id, mm.manager_id AS ver FROM match_managers mm JOIN matches x USING(match_id)
            JOIN competitions k USING(competition_id) WHERE mm.attribution_confidence='VERIFIED' AND k.competition_type='league'"""), c, parse_dates=["date"])
        ap = pd.read_sql(text(f"""SELECT appointment_id, manager_id, club_id, start_date AS start, end_date AS "end", start_precision AS start_prec, end_precision AS end_prec,
            role, confidence_level AS conf, source_id FROM manager_appointments WHERE role <> 'assistant' AND source_id IN (SELECT source_id FROM data_sources WHERE source_name IN ({ATTR_SQL}))"""),
            c, parse_dates=["start", "end"])
        ap = ap[ap.club_id.isin(set(v.club_id))]
        ap = with_floors(c, ap)
        wsid = c.execute(text("SELECT source_id FROM data_sources WHERE source_name='wikipedia_manager_lists'")).scalar()
        names = {int(i): pname(n) for i, n in c.execute(text("SELECT manager_id, canonical_name FROM managers"))}
        full = dict(c.execute(text("SELECT manager_id, canonical_name FROM managers")).fetchall())
        clubn = dict(c.execute(text("SELECT club_id, canonical_name FROM clubs")).fetchall())
    if v.empty or ap.empty:
        print("no VERIFIED league team-matches with appointments to calibrate against"); return
    wiki = set(ap[ap.source_id == wsid].club_id) if wsid else set()
    r = attribute(v[["match_id", "date", "club_id"]].drop_duplicates(), ap.drop(columns="source_id"))
    r = r.merge(v, on=["match_id", "club_id"])
    r["ok"] = (r.manager_id == r.ver) | (r.manager_id.map(names) == r.ver.map(names))
    # one verdict per team-match: correct if the (single) pick is right; for several LOW candidates, correct if any is right but counted as 'conflict'
    g = r.groupby(["match_id", "club_id"]).agg(confidence=("confidence", "first"), method=("method", "first"), ok=("ok", "max"), n=("manager_id", "nunique"))
    g["wiki_list"] = g.index.get_level_values("club_id").isin(wiki)
    out = g.groupby(["wiki_list", "confidence", "method"]).agg(team_matches=("ok", "size"), accuracy=("ok", "mean")).reset_index()
    d = ROOT / "data/processed/verification"; d.mkdir(parents=True, exist_ok=True)
    out.to_csv(d / "calibration.csv", index=False)
    bad = r[~r.ok & (r.confidence != "UNKNOWN")].assign(got=lambda x: x.manager_id.map(full), verified=lambda x: x.ver.map(full), club=lambda x: x.club_id.map(clubn))
    bad.groupby(["club", "got", "verified", "confidence", "method"]).date.agg(["min", "max", "size"]).reset_index().sort_values("size", ascending=False).to_csv(d / "calibration_errors.csv", index=False)
    # likely the same person under two names (e.g. Míchel / Miguel Ángel Sánchez Muñoz): the appointment person never appears in Transfermarkt, the
    # Transfermarkt person has no appointment record from the appointment sources, and the two agree on 20+ HIGH/MEDIUM team-matches at one club -> review list (never merged automatically)
    with eng.connect() as c:
        in_tm = {int(x[0]) for x in c.execute(text("SELECT DISTINCT manager_id FROM match_managers WHERE attribution_confidence='VERIFIED'"))}
        in_ap = {int(x[0]) for x in c.execute(text(f"SELECT DISTINCT manager_id FROM manager_appointments WHERE source_id IN (SELECT source_id FROM data_sources WHERE source_name IN ({ATTR_SQL}))"))}
    sp = r[~r.ok & r.confidence.isin(["HIGH", "MEDIUM"]) & (r.method != "joint") & ~r.manager_id.isin(in_tm) & ~r.ver.isin(in_ap)]
    sp = sp.groupby(["club_id", "manager_id", "ver"]).date.agg(["min", "max", "size"]).reset_index()
    sp = sp[sp["size"] >= 20].assign(club=lambda x: x.club_id.map(clubn), appointment_person=lambda x: x.manager_id.map(full), transfermarkt_person=lambda x: x.ver.map(full))
    (ROOT / "data/processed/review").mkdir(parents=True, exist_ok=True)
    sp.to_csv(ROOT / "data/processed/review/same_person_candidates.csv", index=False)
    print(f"same-person candidates for review: {len(sp)} (data/processed/review/same_person_candidates.csv)")
    print(out.to_string(index=False))
    tot = g[g.confidence != "UNKNOWN"]
    print("overall (assigned):", round(tot.ok.mean(), 4), "of", len(tot), "| unassigned:", int((g.confidence == "UNKNOWN").sum()))


if __name__ == "__main__":
    main()
