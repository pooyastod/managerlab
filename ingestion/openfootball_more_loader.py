"""Load recent seasons (2025-26 and the started 2026-27) from OpenFootball (CC0) for every country in data/raw/openfootball_more.
Clubs are resolved by exact/normalized name only; unmatched names create a new club + WARN log (never fuzzy-merged).
Idempotent.  Run:  python -m ingestion.openfootball_more_loader"""
import pathlib, sys, re
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from database.connection import engine
from processing.normalize_clubs import norm
from ingestion.openfootball_parser import parse

RAW = ROOT / "data/raw/openfootball_more"
COUNTRY = {"england": "England", "france": "France", "germany": "Germany", "italy": "Italy", "spain": "Spain"}
# Same club, different spelling than engsoccerdata. Explicit and reviewable (review_status='pending').
MANUAL = {
 # England
 "Cheltenham Town": "Cheltenham", "Accrington Stanley": "Accrington", "Stevenage FC": "Stevenage Borough",
 # France
 "Auxerre": "AJ Auxerre", "ES Troyes AC": "ESTAC Troyes", "Le Havre": "Le Havre AC", "Lens": "RC Lens", "Racing Club de Lens": "RC Lens",
 "Lille": "Lille OSC", "Olympique Lyonnais": "Olympique Lyon", "Olympique de Marseille": "Olympique Marseille",
 "RC Strasbourg Alsace": "RC Strasbourg", "Rennes": "Stade Rennes", "Stade Rennais FC 1901": "Stade Rennes",
 "Stade Brestois": "Stade Brest", "Stade Brestois 29": "Stade Brest", "Le Mans FC": "Le Mans UC 72",
 # Germany
 "Bayer 04 Leverkusen": "Bayer Leverkusen", "Borussia M'gladbach": "Bor. Monchengladbach", "Borussia Mönchengladbach": "Bor. Monchengladbach",
 "Heidenheim": "1. FC Heidenheim", "Preußen Münster": "Preussen Munster", "RB Leipzig": "RasenBallsport Leipzig", "SV 07 Elversberg": "SV Elversberg",
 "SV Werder Bremen": "Werder Bremen", "TSG 1899 Hoffenheim": "1899 Hoffenheim", "Union Berlin": "1. FC Union Berlin", "Wolfsburg": "VfL Wolfsburg",
 # Italy
 "Atalanta BC": "Atalanta", "Bologna FC 1909": "Bologna FC", "Cagliari": "Cagliari Calcio", "Como": "Como Calcio", "Como 1907": "Como Calcio",
 "Cremonese": "US Cremonese", "FC Internazionale Milano": "Inter", "Fiorentina": "ACF Fiorentina", "Genoa": "Genoa CFC", "Lazio": "Lazio Roma",
 "SS Lazio": "Lazio Roma", "Lecce": "US Lecce", "Milan": "AC Milan", "Napoli": "SSC Napoli", "Parma Calcio 1913": "Parma FC",
 "Sassuolo": "Sassuolo Calcio", "US Sassuolo Calcio": "Sassuolo Calcio", "Udinese": "Udinese Calcio", "Venezia FC": "AC Venezia",
 # Spain
 "Athletic Club": "Athletic Bilbao", "Atlético de Madrid": "Atletico Madrid", "Club Atlético de Madrid": "Atletico Madrid", "Deportivo Alavés": "CD Alaves", "RC Celta": "Celta Vigo",
 "RC Celta de Vigo": "Celta Vigo", "RC Deportivo La Coruña": "Deportivo La Coruna", "RCD Espanyol": "Espanyol Barcelona",
 "RCD Espanyol de Barcelona": "Espanyol Barcelona", "Rayo Vallecano de Madrid": "Rayo Vallecano", "Real Betis Balompié": "Real Betis",
 "Real Racing Club de Santander": "Racing Santander", "Real Sociedad de Fútbol": "Real Sociedad",
}

def main():
    with engine.begin() as c:
        c.execute(text("""INSERT INTO data_sources(source_name,source_url,license,collection_date,reliability_notes)
            SELECT 'openfootball_recent','https://github.com/openfootball','CC0 1.0',CURRENT_DATE,'League matches only; play-offs excluded; current season may be incomplete.'
            WHERE NOT EXISTS (SELECT 1 FROM data_sources WHERE source_name='openfootball_recent')"""))
        sid = c.execute(text("SELECT source_id FROM data_sources WHERE source_name='openfootball_recent'")).scalar_one()
        for key, country in COUNTRY.items():
            clubs = {r.canonical_name: r.club_id for r in c.execute(text("SELECT club_id,canonical_name FROM clubs WHERE country=:c"), {"c": country})}
            by_norm = {norm(n): i for n, i in clubs.items()}
            comps = {r.historical_division_level: r.competition_id for r in c.execute(text("SELECT competition_id,historical_division_level FROM competitions WHERE country=:c AND competition_type='league'"), {"c": country})}
            for d in sorted((RAW / key).glob("*-*")):
                y = int(d.name[:4]); sname = f"{y}-{str(y + 1)[2:]}"
                sea = c.execute(text("INSERT INTO seasons(season_name,start_year,end_year) VALUES (:n,:a,:b) ON CONFLICT (season_name) DO UPDATE SET season_name=EXCLUDED.season_name RETURNING season_id"), {"n": sname, "a": y, "b": y + 1}).scalar_one()
                for f in sorted(d.glob("*.txt")):
                    tier = int(f.name.split("-")[0])
                    if tier not in comps:
                        comps[tier] = c.execute(text("INSERT INTO competitions(competition_name,country,competition_type,historical_division_level) VALUES (:n,:c,'league',:t) RETURNING competition_id"), {"n": f"{country} league, tier {tier}", "c": country, "t": tier}).scalar_one()
                    rows = parse(f.read_text(), y); new = 0
                    for dt, h, a, hs, as_ in rows:
                        ids = []
                        for n in (h, a):
                            cid = by_norm.get(norm(n)) or (clubs.get(MANUAL[n]) if n in MANUAL else None)
                            if cid is None:
                                cid = c.execute(text("INSERT INTO clubs(canonical_name,country) VALUES (:n,:c) RETURNING club_id"), {"n": n, "c": country}).scalar_one()
                                clubs[n] = cid; by_norm[norm(n)] = cid
                                c.execute(text("INSERT INTO ingestion_log(source_id,level,message,record_ref) VALUES (:s,'WARN','new club created (no match)',:r)"), {"s": sid, "r": f"{country}:{n}"})
                            c.execute(text("INSERT INTO club_aliases(club_id,alias,source_id,match_method,review_status) VALUES (:i,:a,:s,:m,:r) ON CONFLICT DO NOTHING"),
                                      {"i": cid, "a": n, "s": sid, "m": "manual" if n in MANUAL else "normalized", "r": "pending" if n in MANUAL else "auto"})
                            ids.append(cid)
                        new += c.execute(text("""INSERT INTO matches(match_date,competition_id,season_id,home_team_id,away_team_id,home_score,away_score,match_status,source_id,source_key)
                            VALUES (:d,:c,:s,:h,:a,:hs,:as_,'FT',:sid,:k) ON CONFLICT (source_id,source_key) DO NOTHING"""),
                            {"d": dt, "c": comps[tier], "s": sea, "h": ids[0], "a": ids[1], "hs": hs, "as_": as_, "sid": sid, "k": f"{key}|{dt}|{h}|{a}|{tier}"}).rowcount
                    print(f"{country} {sname} tier {tier}: parsed {len(rows)}, new {new}")

if __name__ == "__main__": main()
