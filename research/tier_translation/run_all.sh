#!/bin/bash
# Rebuild every research output in order. Run from the repository root after the database is built and exported:
#   ./export_ratings.command            (writes data/processed/export/*.csv.gz)
#   bash research/tier_translation/run_all.sh
#   ./load_tier_translation.command     (loads the outputs into the database for the web app)
# Needs data/raw/player_scores/ (the Transfermarkt export, see docs/06_reproduce.md). About 15-20 minutes on a laptop.
set -euo pipefail
cd "$(dirname "$0")"; HERE="$(pwd)"
ln -sfn ../../data/processed/export data
ln -sfn ../../data/raw/player_scores tm
mkdir -p out
run() { echo "=== $1"; python3 -u "$1.py"; }

# line-ups (once): starting XIs and XI values per game
[ -f tm/starts.csv.gz ] || python3 make_starts.py
[ -f tm/xi_values.csv.gz ] || (cd tm && python3 "$HERE/lineup_agg.py")

# 1. one strength scale, expectations, managers' over-performance and carry-over
for s in rating translate prior overperf carry carry_seasons checks prior_groups; do run $s; done
# 2. squad values, money, inflation
for s in squad squad_baseline snapshots snapshots_index value_tables window_tables; do run $s; done
python3 -c "import pandas as pd; pd.read_parquet('squad_snapshots.parquet').to_csv('squad_snapshots.csv.gz', index=False)"
# 3. hires, baselines, other analyses
for s in fit_data fit_model fit_robust xi xi_carry odds_cmp odds_hire sacking sacking_b; do run $s; done
# 4. hiring simulator, players, full decision model, as-of tables
for s in simulator player_tables hire_vars groups_model fit_interactions decision_features decision_model asof_tables decision_context similar_record manager_player_stats band_thresholds; do run $s; done

# 5. who gets sacked (doc 7) and the frozen inputs of the live hot seat (space/data/live_base.json)
run sack_model
python3 build_live_base.py

# scripts write some tables next to themselves and some to out/: collect everything in out/ (what load_to_db.py and the app read)
for f in *.csv *.csv.gz; do [ -f "$f" ] && cp "$f" out/; done
echo "=== done: outputs in research/tier_translation/out/"
