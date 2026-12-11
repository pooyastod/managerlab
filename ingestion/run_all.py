"""Run the whole pipeline in order (idempotent; safe to re-run).  python -m ingestion.run_all
Prerequisite (once): PostgreSQL up (docker compose up -d) and the schema applied (python -c "from database.connection import init_schema; init_schema()")."""
import importlib, sys, pathlib, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
STEPS = ["ingestion.engsoccerdata_loader",        # league results 1990+ for 11 countries
         "ingestion.openfootball_loader",         # England 2022-23
         "ingestion.openfootball_more_loader",    # 2025-26 / 2026-27 (5 countries)
         "ingestion.soccerverse_loader",          # France 1994-95 + cross-source score check
         "processing.apply_match_deletions",      # drop source duplicates with wrong scores (data/reference/match_deletions.csv)
         "processing.apply_score_corrections",    # hand-checked score fixes (data/reference/score_corrections.csv)
         "ingestion.manager_appointments_loader", # managers and appointments (needs data/raw/wikidata, data/raw/wikipedia_managers, data/raw/wikipedia_seasons)
         "ingestion.transfermarkt_loader",        # per-match managers 2012-13+ (needs data/raw/transfermarkt/games.csv; skipped if absent)
         "ingestion.derive_standings",            # derived tables + league champions
         "ingestion.cups_loader",                 # cup + European matches (openfootball, CC0) and winners of stored finals
         "ingestion.tm_cups_loader",              # cup / European / super-cup games 2012-13+ with named managers (Transfermarkt games.csv, manual download)
         "ingestion.cup_winners",                 # cup + European winners back to 1990 (Wikipedia finals lists, saved under data/raw/wikipedia_finals)
         "ingestion.fetch_odds",                  # football-data.co.uk results + odds CSVs (needs internet; saved files are reused)
         "ingestion.odds_loader",                 # pre-match odds per league match -> match_odds
         "ingestion.manager_qids",                # Wikidata ids for managers without one (name + club evidence; needs internet once)
         "ingestion.manager_profiles",            # birth date + nationality from Wikidata, by Wikidata ID (needs internet)
         "processing.merge_same_person",
         "processing.apply_review",                # hand-reviewed merges, spell dates and missing spells (data/reference/review_decisions.csv, manual_appointments.csv)
         "processing.auto_assistants",            # spells every Transfermarkt match inside them contradicts -> assistant (stored as decisions)
         "processing.reliability",                # view team_match_manager: one manager per team-match + reliability tier for modelling
         "processing.model_views"]                # 2012+ modelling views + each hire's earlier record (reliable matches only)
if __name__ == "__main__":
    for s in STEPS:
        t = time.time(); print(f"\n=== {s}"); importlib.import_module(s).main(); print(f"    done in {time.time() - t:.0f}s")
