"""Read-only export for manual review: appointments behind the P1 / P5 verification flags, and a fresh LOW attribution sample.
Writes data/processed/review/*.csv.   python -m processing.review_export"""
import pathlib, sys
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
OUT = ROOT / "data/processed/review"; VER = ROOT / "data/processed/verification"

APPS = """SELECT a.appointment_id, a.manager_id, g.canonical_name AS manager, g.external_ids->>'pkey' AS pkey, g.wikidata_id, g.date_of_birth,
       a.club_id, cl.canonical_name AS club, a.start_date, a.start_precision, a.end_date, a.end_precision, a.role, a.confidence_level, ds.source_name,
       LEFT(a.source_record::text, 160) AS source_record
  FROM manager_appointments a JOIN managers g USING(manager_id) JOIN clubs cl USING(club_id) JOIN data_sources ds USING(source_id)"""


def main(eng=None):
    if eng is None:
        from database.connection import engine as eng
    OUT.mkdir(parents=True, exist_ok=True)
    with eng.begin() as c:
        # 1. same-name manager records still separate
        p1 = pd.read_csv(VER / "P1_duplicate_manager_names.csv")
        ids = [int(x) for x in p1.manager_id]
        pd.read_sql(text(APPS + " WHERE a.manager_id = ANY(:ids) ORDER BY g.canonical_name, a.start_date"), c, params={"ids": ids}) \
            .to_csv(OUT / "p1_appointments.csv", index=False)
        pd.read_sql(text("""SELECT mm.manager_id, cl.canonical_name AS club, s.season_name, mm.attribution_confidence AS conf, COUNT(*) n, MIN(m.match_date) first, MAX(m.match_date) last
            FROM match_managers mm JOIN matches m USING(match_id) JOIN seasons s USING(season_id) JOIN clubs cl ON cl.club_id=mm.club_id
            WHERE mm.manager_id = ANY(:ids) GROUP BY 1,2,3,4 ORDER BY 1,6"""), c, params={"ids": ids}).to_csv(OUT / "p1_matches.csv", index=False)

        # 2. overlapping spells: every appointment of the named managers at that club
        p5 = pd.read_csv(VER / "P5_attribution_conflicts.csv")
        rows = []
        for r in p5.itertuples():
            names = [n.strip() for n in r.names.split("|")]
            d = pd.read_sql(text(APPS + " WHERE cl.canonical_name=:c AND g.canonical_name = ANY(:n) ORDER BY a.start_date"), c,
                            params={"c": r.club, "n": names})
            rows.append(d.assign(flag_club=r.club, flag_season=r.season, flag_matches=r.team_matches))
        pd.concat(rows).drop_duplicates(["flag_club", "flag_season", "appointment_id"]).to_csv(OUT / "p5_appointments.csv", index=False)

        # 3. fresh LOW sample: 4 per country, spread over eras, league only
        low = pd.read_sql(text("""SELECT mm.match_id, m.match_date, co.country, co.historical_division_level AS tier, cl.canonical_name AS club, g.canonical_name AS our_manager,
                mm.manager_id, mm.attribution_method, mm.appointment_id
            FROM match_managers mm JOIN matches m USING(match_id) JOIN competitions co USING(competition_id) JOIN clubs cl ON cl.club_id=mm.club_id
            JOIN managers g ON g.manager_id=mm.manager_id
            WHERE mm.attribution_confidence='LOW' AND co.competition_type='league'"""), c, parse_dates=["match_date"])
        low["era"] = (low.match_date.dt.year // 10) * 10
        smp = low.groupby("country", group_keys=False).apply(lambda g: g.sample(min(len(g), 4), random_state=20261207))
        apps = pd.read_sql(text(APPS + " WHERE a.club_id IN (SELECT club_id FROM clubs WHERE canonical_name = ANY(:c)) ORDER BY cl.canonical_name, a.start_date"), c,
                           params={"c": list(smp.club.unique())})
        smp.to_csv(OUT / "low_sample2.csv", index=False)
        apps.to_csv(OUT / "low_sample2_appointments.csv", index=False)
    print("written to", OUT, "| LOW sample:", len(smp), "| P5 appointment rows:", sum(len(x) for x in rows))


if __name__ == "__main__": main()
