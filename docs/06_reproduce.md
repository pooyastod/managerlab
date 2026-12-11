# 6. Reproduce it

Rebuilding everything takes an afternoon, mostly downloads plus a few long steps. Tested on macOS with Python 3.11+ and Docker.

You download every source yourself. Each one has its own terms (see [02_data.md](02_data.md)): football-data.co.uk is for private use only, and engsoccerdata is for non-commercial use only. The Transfermarkt export must not be redistributed.

## 6.1 Setup
```bash
git clone <this repo> fmap && cd fmap
python3 -m pip install -r requirements.txt
docker compose up -d                       # PostgreSQL 16, user/password/db = fm/fm/fm on localhost:5432
export DATABASE_URL=postgresql+psycopg://fm:fm@localhost:5432/fm
python3 -c "from database.connection import init_schema; init_schema()"
```

## 6.2 Download the sources into `data/raw/`
| Folder | What to put there | How |
|---|---|---|
| `engsoccerdata/` | `england.csv`, `germany.csv`, `italy.csv`, `spain.csv`, `france.csv`, `holland.csv`, `belgium.csv`, `portugal.csv`, `scotland.csv`, `turkey.csv`, `greece.csv` | From the `data-raw/` folder of github.com/jalapic/engsoccerdata |
| `openfootball/2022-23/` | England 2022-23, tiers 1–4 | The `curl` line in `ingestion/openfootball_loader.py` |
| `openfootball_more/<country>/<season>/` | 2025-26 and 2026-27 for England, Spain, Italy, Germany and France | From github.com/openfootball (the country repositories) |
| `openfootball_europe/<comp>/` | `cl`, `el`, `conf`, `facup`, `eflcup`, `coppa` season files | From github.com/openfootball (`champions-league` and the country repositories) |
| `soccerverse/<country>/<season>/` | Top-flight seasons 1990-91 to 2018-19 | From github.com/footballcsv/cache.soccerverse |
| `transfermarkt/` | `games.csv`, `clubs.csv`, `competitions.csv` | By hand, from github.com/dcaribou/transfermarkt-datasets |
| `player_scores/` | Every CSV of the Kaggle dataset "player-scores" | By hand, from kaggle.com/datasets/davidcariboo/player-scores |
| `wikidata/` | Coaching spells | `python3 -m ingestion.wikidata_loader` (about 20 minutes: one query a minute) |
| `wikipedia_managers/` | Club manager lists and club articles in 9 languages | `python3 -m ingestion.fetch_wiki_manager_lists`. Needs the database, so run it after the match loaders in 6.3. |
| `wikipedia_seasons/` | Club season articles and division "Managerial changes" tables | `python3 -m ingestion.fetch_wiki_seasons`. Also needs the database. Set `FMAP_CONTACT=<your email>` so Wikipedia can contact you. |
| `wikipedia_finals/` | Lists of cup and European finals | `python3 -m ingestion.fetch_wikipedia_finals` |
| `football_data_uk/` | Results and odds CSVs | `python3 -m ingestion.fetch_odds`. This also runs inside `run_all`. Files already saved are skipped. |

The Wikipedia and Wikidata steps are polite on purpose: one request per second, and they back off when rate-limited. They save the revision ids, so you can see which version of each page was read.

## 6.3 Build the database
```bash
# 1. match results first (the Wikipedia fetchers need the clubs and seasons)
python3 -m ingestion.engsoccerdata_loader
python3 -m ingestion.openfootball_loader
python3 -m ingestion.openfootball_more_loader
# 2. fetch the Wikipedia pages (see 6.2)
python3 -m ingestion.fetch_wiki_manager_lists
python3 -m ingestion.fetch_wiki_seasons
# 3. everything, in order (idempotent: safe to re-run)
python3 -m ingestion.run_all
# 4. optional: photo links for the app (links only, never copies)
python3 -m ingestion.wikidata_images
```

## 6.4 Rebuild the research
```bash
./export_ratings.command                    # database -> data/processed/export/*.csv.gz
bash research/tier_translation/run_all.sh   # every analysis, in order (about 15-20 min)
./load_tier_translation.command             # outputs -> database tables for the app
```
`run_all.sh` lists the order of the scripts. [03_method.md](03_method.md) explains each one.

## 6.5 Run the app
```bash
./start_web.command        # http://localhost:8504
./dev_web.command          # the same, but reloads on code changes and enables the /api/admin/job maintenance endpoints
```

## 6.6 Tests
```bash
python3 -m pytest -q       # 74 tests; they run without the real data
```

## 6.7 Repository layout
```
ingestion/          downloaders and loaders, one per source
processing/         building, cleaning and checking the database; Wikipedia parsers
analytics/          shared statistics for the app (tables, points system, names)
research/           export for the analyses; tier_translation/ = all the research scripts and out/ results
web/                FastAPI backend (api.py, research.py, players.py, competitions.py) and the static front end
app/                older Streamlit app for data corrections (localhost:8503)
database/           schema.sql and migrations
data/reference/     hand decisions with evidence (merges, score fixes, manual appointments)
docs/               this documentation
tests/              pytest suite
```
