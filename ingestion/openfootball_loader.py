"""Fill England seasons missing from engsoccerdata (2022-23) from OpenFootball (CC0). Idempotent.
Download first (once):  mkdir -p data/raw/openfootball/2022-23 && for f in 1-premierleague 2-championship 3-league1 4-league2; do curl -sL -o data/raw/openfootball/2022-23/$f.txt https://raw.githubusercontent.com/openfootball/england/master/2022-23/$f.txt; done
Run:  python -m ingestion.openfootball_loader"""
import pathlib, sys
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from database.connection import engine
from processing.normalize_clubs import norm
from ingestion.openfootball_parser import parse

SEASONS = {2022: {1: "1-premierleague", 2: "2-championship", 3: "3-league1", 4: "4-league2"}}
# Same club, different spelling in engsoccerdata. Exact facts, but still listed explicitly so they are reviewable.
MANUAL = {"Cheltenham Town": "Cheltenham", "Accrington Stanley": "Accrington", "Stevenage FC": "Stevenage Borough"}

def main():
    with engine.begin() as c:
        c.execute(text("""INSERT INTO data_sources(source_name,source_url,license,collection_date,reliability_notes)
            SELECT 'openfootball','https://github.com/openfootball/england','CC0 1.0',CURRENT_DATE,'League matches only; play-offs excluded.'
            WHERE NOT EXISTS (SELECT 1 FROM data_sources WHERE source_name='openfootball')"""))
        sid = c.execute(text("SELECT source_id FROM data_sources WHERE source_name='openfootball'")).scalar_one()
        clubs = {r.canonical_name: r.club_id for r in c.execute(text("SELECT club_id, canonical_name FROM clubs WHERE country='England'"))}
        by_norm = {norm(n): i for n, i in clubs.items()}
        comps = {r.historical_division_level: r.competition_id for r in c.execute(text("SELECT competition_id, historical_division_level FROM competitions WHERE country='England' AND competition_type='league'"))}
        for y, files in SEASONS.items():
            sea = c.execute(text("INSERT INTO seasons(season_name,start_year,end_year) VALUES (:n,:a,:b) ON CONFLICT (season_name) DO UPDATE SET season_name=EXCLUDED.season_name RETURNING season_id"),
                            {"n": f"{y}-{str(y + 1)[2:]}", "a": y, "b": y + 1}).scalar_one()
            for tier, f in files.items():
                rows = parse((ROOT / f"data/raw/openfootball/{y}-{str(y + 1)[2:]}/{f}.txt").read_text(), y)
                new = skipped = 0
                for d, h, a, hs, as_ in rows:
                    ids = []
                    for n in (h, a):
                        cid = by_norm.get(norm(n)) or (clubs.get(MANUAL.get(n)) if MANUAL.get(n) else None)
                        if cid is None:                      # create the club only when nothing matches; logged for review
                            cid = c.execute(text("INSERT INTO clubs(canonical_name,country) VALUES (:n,'England') RETURNING club_id"), {"n": n}).scalar_one()
                            clubs[n] = cid; by_norm[norm(n)] = cid
                            c.execute(text("INSERT INTO ingestion_log(source_id,level,message,record_ref) VALUES (:s,'WARN','new club created (no match)',:r)"), {"s": sid, "r": n})
                        c.execute(text("INSERT INTO club_aliases(club_id,alias,source_id,match_method,review_status) VALUES (:i,:a,:s,:m,:r) ON CONFLICT DO NOTHING"),
                                  {"i": cid, "a": n, "s": sid, "m": "manual" if n in MANUAL else "normalized", "r": "pending" if n in MANUAL else "auto"})
                        ids.append(cid)
                    res = c.execute(text("""INSERT INTO matches(match_date,competition_id,season_id,home_team_id,away_team_id,home_score,away_score,match_status,source_id,source_key)
                        VALUES (:d,:c,:s,:h,:a,:hs,:as_,'FT',:sid,:k) ON CONFLICT (source_id,source_key) DO NOTHING"""),
                        {"d": d, "c": comps[tier], "s": sea, "h": ids[0], "a": ids[1], "hs": hs, "as_": as_, "sid": sid, "k": f"england|{d}|{h}|{a}|{tier}"})
                    new += res.rowcount
                print(f"{y}-{y + 1} tier {tier}: parsed {len(rows)}, new {new}")

if __name__ == "__main__": main()
