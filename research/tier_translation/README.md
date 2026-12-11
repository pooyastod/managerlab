# Research scripts

**To rebuild everything in order: `bash research/tier_translation/run_all.sh`** (see docs/06_reproduce.md; what each step does: docs/03_method.md). The notes below are the working log of each step.

## Step 1: tier translation and manager over-performance

To rerun: run `export_ratings.command` (writes data/processed/export/), then from this folder:
`ln -s ../../data/processed/export data; python3 rating.py; python3 translate.py; python3 prior.py; python3 overperf.py; python3 carry.py; python3 carry_seasons.py; python3 checks.py`
Then `load_tier_translation.command` loads team_season_ratings, manager_spell_performance and tier_ppg_translation into the DB.

- rating.py: team-season strength (goals/game), one scale for all leagues; linked by club continuity (penalty 40, chosen by held-out CV), cups and European games
- translate.py: ordered-logit map strength -> W/D/L probabilities; ppg equivalence table (out/ppg_translation.csv)
- prior.py + overperf.py: leak-free pre-season expected strength; expected points per team-match; over-performance = points - expected (centred per league-season)
- carry.py / carry_seasons.py / checks.py: shrinkage (k = 46 games), carry-over of over-performance across moves, tests

## Follow-ups (same folder)
- squad.py / squad_baseline.py: pre-season squad value (Transfermarkt Kaggle export, extracted to data/raw/player_scores/, symlink as tm/) and the squad-value baseline
- odds_cmp.py / odds_hire.py: bookmaker odds as baseline; market pricing of track record at hire
- prior_groups.py: shrinkage prior by experience / age / tier
- sacking.py, sacking_b.py: in-season change vs comparison windows (two control designs)
- fit_data.py, fit_model.py, fit_robust.py: hire-level fit model, time-split validation, four baselines
- lib.py: shared helpers
- lineup_agg.py (runs next to data/raw/player_scores: XI value per game from game_lineups.csv, values frozen at 1 August) -> xi_values.csv.gz
- xi.py / xi_carry.py: nested baselines (rating, squad, XI fielded); budget / selection / coaching split per spell and carry-over -> table manager_spell_components

## Values, inflation, transfers, players (December 2026)
Run from this folder with the `tm` symlink (data/raw/player_scores) and `data` symlink in place:
`python3 snapshots.py; python3 snapshots_index.py; python3 value_tables.py; python3 hire_vars.py; python3 groups_model.py; python3 fit_interactions.py`
(snapshots.py and hire_vars.py read the intermediate CSVs from out/ — copy or symlink them next to the scripts first, as for the earlier steps.)
- snapshots.py: each club's squad on the 1st of every month 2011-07..2026-06 (latest valuation in the previous 365 days) -> club_squad_snapshots
- snapshots_index.py: inflation_index — euro-area HICP (July, 2025 = 100) and a chain-linked, value-weighted football index (league totals of clubs' top-11 values, 2025 = 1)
- value_tables.py: league_values_monthly / league_values_season, club_season_transfers, transfers_tm, players_tm, player_values_tm; all money nominal, real (2025 eur) and market-adjusted (2025 market)
- hire_vars.py: 82 variables per top-flight hire since 2012-13, groups A squad, B players used, C transfers (before / after), D league, E club, F style and background -> hire_variables
- groups_model.py: out-of-sample gain of each group (train to 2019-06, test after) -> hire_variable_group_tests, hire_variable_effects
- fit_interactions.py: does track record count more in some contexts (prior x variable) -> hire_fit_interactions
`load_tier_translation.command` loads all of these (the player valuation table takes a few minutes).
- simulator.py: hiring simulator. Leak-free candidate features (record, experience, career path: last league's strength, time out, country, former club), models against the rating and the squad-value expectation, out-of-sample validation (out/simulator_validation.csv, out/simulator_fifths.csv) and out/simulator_model.json, which the web app's Hiring page reads (no database load needed; rerun simulator.py and press refresh in the app).

## Transfer windows and the full decision model (December 2026)
`python3 window_tables.py; python3 decision_features.py; python3 decision_model.py; python3 decision_context.py` (after the steps above; decision_context.py takes about 4 minutes)
- window_tables.py: money per club and per league in every summer (Jun-Sep) and winter (Dec-Feb) window -> club_window_transfers, league_window_transfers
- decision_features.py: per hire, the last completed window and whether a window is open; per manager, the transfer backing he has had and the level of club he is used to (leak-free)
- decision_model.py: two-stage ridge on everything (web/decision_design.py builds the features for both fitting and the app); validation on hires from 2019 -> out/decision_model.json, decision_validation.csv, decision_fifths.csv
- decision_context.py: the inputs the app needs: every top-flight club-season's situation (out/decision_club_context.csv) and every manager's money and style profile (out/decision_manager_profiles.csv)
The Hiring page uses the full model for top-flight clubs from 2012-13 and the simple simulator elsewhere.

## Decisions as of any date (December 2026)
`python3 asof_tables.py` (1 minute), then `python3 decision_context.py` (3 minutes) after the steps above.
- asof_tables.py: per-match records, windows, spell club levels and Transfermarkt style games for every manager, plus each club's league position and form at 1 August and 1 December. The Hiring page rebuilds every candidate from these as of the decision date (1 August pre-season, 1 December mid-season), so a past season only shows managers who had managed by then, with their records up to then, and leaves out the club's own manager at the time.
- decision_context.py: club inputs for the full model at 1 August and 1 December (column phase).

## Club-specific shortlist (December 2026)
- realistic_bands.json (from hire_level_gaps.csv): how far real hires move between club levels; the Hiring page's level filter
- band_thresholds.py -> band_thresholds.json: band cut-offs (20th/80th percentile of the predicted part among real hires)
- similar_record.py: record at similar clubs, widths tuned on training years, validated on later hires (no gain) -> similar_record.json, similar_record_validation.csv; the page shows it as information only
- Fit here and the club's brief are computed in web/research.py at request time.
