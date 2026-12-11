# fmap data dictionary (December 2026)

Money conventions used in every value table:
- `*_eur` or no suffix: nominal euros (Transfermarkt values and fees as recorded).
- `*_real_2025eur`: in 2025 euros, deflated with the euro-area HICP (July of the season's start year, 2004 onwards).
- `*_market_2025`: in 2025 football-market euros, deflated with our football index (seasons 2011 onwards; empty before then).
- Seasons are named by their start year: 2019 = 2019-20, with the season starting on 1 July.

## Core database (schema.sql and migrations)
| Table | What it holds |
|---|---|
| clubs, club_aliases | canonical clubs, alternative names and Wikidata/external ids |
| managers, manager_aliases | canonical managers (name, DOB, nationality, external ids and photos) and their alternative names |
| manager_appointments | appointment rows from every source (start/end, precision, interim flag) |
| manager_spells | cleaned spells per manager and club (joint managers credited to both) |
| competitions, seasons, team_seasons | leagues and cups, seasons, club-in-competition-season |
| matches, match_scores_by_source | every match (league, cup, European) and the score per source where sources disagree |
| match_managers | manager attributed to each side of each match |
| manager_season_claims | season-level attributions where match-level dates are unknown |
| standings, trophies | final tables and honours |
| match_odds | closing bookmaker odds (football-data.co.uk) |
| manual_decisions, resolution_candidates | review queue and decisions (merges, namesakes) |
| data_sources, raw_files, ingestion_log | where every row came from |
| team_match_results, model_team_matches, hire_prior_record, manager_low_matches | views used by the app and the models |

## Ratings and manager performance (step 1 and follow-ups)
| Table | Grain | Key columns |
|---|---|---|
| team_season_ratings | club × season | strength (goals/game vs average team, one scale for all leagues and tiers), strength_expected_preseason, strength_prev_filtered, move (promoted, relegated or stayed) |
| tier_ppg_translation | league × tier × ppg | the same ppg one, two or three tiers up (up1–up3) |
| manager_spell_performance | spell | games, ppg, expected_ppg, pts_above_exp_per_game, gd_above_exp_per_game, pts_above_exp_shrunk (k = 46), split halves, joint_games |
| club_squad_values | club × season | pre-season squad value (Transfermarkt, nominal) |
| manager_hires | hire | first-19-game over-performance vs rating (y19), squad (y19_sq) and odds (y19_odds); prior record, experience, age, table position, form, mid-season, step-up |
| manager_spell_components | spell | split of results into budget, selection (the XI fielded) and coaching |

## Values, inflation, transfers and players (new)
| Table | Grain | Rows | Key columns |
|---|---|---|---|
| inflation_index | season 2004–2025 | 22 | hicp_july, cpi_to_2025, football_index (value-weighted, chain-linked, 2025 = 1), football_index_equal_weight, football_inflation_pct, cpi_inflation_pct, football_to_2025, median_top11_<country> |
| club_squad_snapshots | club × month (2011-07 to 2026-06) | 60,813 | players, value_total, value_top25, value_top11, value_top3, max_player_value, value by position (gk, def, mid, att), age_top25, age_value_weighted, citizenships |
| league_values_monthly | league × tier × month | 2,784 | clubs, total, median and max of top-25 values, median top-11, gini_top25, mean age, top_to_median; each in three money versions |
| league_values_season | league × tier × season (August) | 232 | same as monthly, plus growth_nominal_pct, growth_real_pct, growth_vs_market_pct (above 0 = grew faster than the football market) |
| club_season_transfers | club × season | 5,731 | arrivals, departures, paid moves, fees_in, fees_out, net_spend, market value in/out, record signing and sale (three money versions), net_spend_rel_squad |
| transfers_tm | transfer | 175,165 | date, from/to (Transfermarkt and our club_id), fee (empty = unknown, 0 = free or loan), market value; real and market versions; future_dated flags scheduled returns |
| players_tm | player | 50,149 | name, DOB, birth country and citizenship, position, sub-position, foot, height, caps, current club, contract end, current and highest value |
| player_values_tm | valuation | 656,301 | date, value (three versions), club, age at valuation, change_vs_previous_pct |
| tm_club_map | Transfermarkt club → club_id | 357 | 349 mapped |
| club_window_transfers | club × season × window (summer Jun–Sep, winter Dec–Feb, outside) | 11,135 | arrivals, departures, paid moves, loans or free moves, fees_in (spent), fees_out (received), net_spend, market value in and out, record signing and sale, share of fees known; real and market versions; squad_value_at_open, net_spend_rel_squad, gross_spend_rel_squad; country, tier |
| league_window_transfers | league × tier × season × window | 913 | clubs, arrivals, paid arrivals, fees in and out, net spend of the league, market value in and out, record signing; real and market versions |

## Hire variables (hire_variables, 2,042 top-flight hires since 2012-13)
**A. Squad at the hire date** (snapshot of the hire month)
- sq_value_eur / _real_2025eur / _market_2025: value of the top 25 players.
- sq_value_rel_league: log value minus the league mean.
- sq_value_rank, sq_value_share: rank and share of the league total.
- sq_top11_share, sq_top3_share: how much of the value sits in the best 11 and best 3.
- sq_depth_players: players valued.
- sq_age_top25, sq_age_value_weighted: average age, plain and value-weighted.
- sq_share_gk / def / mid / att: share of value by position.
- sq_star_rel: best player versus an average top-25 player.
- sq_momentum_12m: change in value relative to the league over the past 12 months.
- sq_foreign_share: share of the top 25 who are not from the league's country.

**B. Players actually used** (last 10 league games before the hire)
- used_players_10g: players used.
- used_age_minutes: minutes-weighted age.
- used_u21_minutes_share, used_u23_minutes_share: minutes by under-21s and under-23s.
- used_foreign_minutes_share: minutes by foreign players.
- used_new_signing_minutes_share: minutes by players signed in the past year.
- used_minutes_concentration: share of minutes going to the top 11.

**C. Transfers**
- tr_before_*: the 12 months before the hire.
  - fees_in, fees_out, net_spend (three money versions);
  - arrivals, departures, paid_arrivals;
  - net market value;
  - fee_known_share;
  - net_spend_rel_squad, gross_spend_rel_squad.
- tr_after_*: the same measures for the 200 days after the hire. This is board backing, partly an outcome, so it is never used as a pre-hire predictor.

**D. League**
- lg_value_market_2025, lg_value_real_2025eur: league total value.
- lg_gini: inequality of club values.
- lg_growth_12m: growth over the past 12 months.
- lg_clubs: number of clubs.
- lg_strength_vs_epl: rating gap to the Premier League.
- inflation_cpi_to_2025, inflation_football_to_2025: the deflators used for this hire.

**E. Club context**
- club_managers_3y: managers in the past three years.
- club_prev_manager_games, club_prev_manager_days: length of the previous manager's spell.
- club_attendance: average attendance over the past 12 months, games with 1,000 or more fans only.
- club_attendance_rel_league: log ratio to the league average over the same 12 months.
- club_european_games: European games that season.
- club_promoted: promoted that season.

**F. Style and manager background** (Transfermarkt formations and line-ups, matched on manager name; covers about 55% of hires)
- style_prev_games: earlier Transfermarkt games for the manager.
- style_mgr_back3, style_mgr_two_strikers: his usual shape.
- style_mgr_formations_used: number of formations used.
- style_mgr_age_used, style_mgr_u21_share: age of the players he uses.
- style_club_*: the club's shape and age in its last 10 games.
- style_fit_back3, style_fit_strikers: 1 minus the gap between manager and club.
- style_age_gap: manager's usual team age minus the club's.
- mgr_foreign: manager is not from the league's country.

**Window and money history** (decision_model_hires; decision_features.py)
- win_last_net_rel, win_last_gross_rel, win_last_fees_in_market, win_last_net_market, win_last_is_summer: the last completed transfer window before the hire.
- win_in_window: the hire happens while a window is open.
- win_next_net_rel, win_next_gross_rel: the next window (post-hire; scenario only, never a predictor).
- mgr_backing_hist, mgr_gross_hist, mgr_windows: net and gross spend per window (share of squad value) during his earlier top-flight spells, shrunk toward 0 by 3 windows.
- mgr_club_level_hist: games-weighted squad value vs league of his earlier clubs at the start of each spell; club_level_gap = that minus this club's.

## Full decision model
- decision_model_hires: the 2,042 top-flight hires since 2012-13 with every variable the model uses.
- decision_club_context: each top-flight club-season 2012–2026 at the season start (2026-27 as of 1 July 2026): every club variable the model uses.
- decision_manager_profiles: each manager's money history and style profile as of the end of the data (reference; the app rebuilds these as of the decision date).
- decision_club_context now has a phase column: pre (1 August) and mid (1 December, seasons to 2025-26).
- club_phase_state: every club-season at 1 August and 1 December: league position, clubs, games played, points per game, table percentile, form over the last 8 games against expectation.
- Files for the as-of rebuild (out/, read by the app): asof_manager_matches (every reliable match of a non-interim spell with points above expectation), asof_manager_windows, asof_manager_spell_level, asof_manager_style.
- decision_model_validation: out-of-sample checks (trained before 2019-07, tested after) for each block of variables.
- The model itself is research/tier_translation/out/decision_model.json (features built by web/decision_design.py).

## Tests of the hire variables
- hire_variable_group_tests: the out-of-sample gain of each group (ridge and boosted trees; train before 2019-07, test after), with 90% bootstrap intervals.
- hire_variable_effects: the effect of each variable on its own, per SD, next to the baseline, with manager-clustered p-values and FDR q-values.
- hire_fit_interactions: does the manager's track record count more or less depending on each variable (prior × variable).

## Players (out/, read by the app; built by player_tables.py from the Transfermarkt export, top European leagues, cups and Europe from 2012-13)
- players_profile: one row per player who played a game in the data (50,149): position, foot, height, nationality, current club (and our club id), contract, current and peak market value (peak also in 2025 market money), career totals, first and last game.
- player_seasons: player × club × season (108,100): apps, starts, minutes, goals, assists, cards, split into league / cups / Europe; age and market value at the season. club_id is empty for teams missing from the Transfermarkt club list (national sides at tournaments, small clubs in cup or qualifying games).
- player_managers: player × manager (96,347): games, starts, minutes, goals, assists, first and last game, clubs. A game is matched when its manager name on Transfermarkt maps to exactly one of our managers (82.7% of appearances).
- manager_signings: players who joined the club from 30 days before a manager's first game to his last game (non-interim spells): fee (nominal and 2025 market money), market value then and one year later, growth.
- manager_debuts: first senior game at age 21 or under, at least a year after the data starts, for players not bought for a fee: the manager in charge that day.
- Fees of zero are frees or loans; fee_known is false where Transfermarkt shows no fee.
- manager_player_stats (manager_player_stats.py; read by the Manager finder): per manager, as of the end of the data: paid signings, fees (nominal and 2025 market money), sign_value_add (log change in his signings' market value over the year after arriving, minus signings of the same year, age band and value band; shrunk to 0 by 5 signings), sign_up_share, youth debuts and debuts per 38 games since 2012-13 (shrunk to the league rate by 38 games), under-21 minutes share and minutes-weighted age of players used (line-ups).
- player_measures_validation / player_measures.json: test of those measures (rebuilt as of each hire date) on first-19-game results of top-flight hires, train 2012-2019, test 2019-2026. None improved the out-of-sample fit; youth debuts per 38 games had a positive full-sample effect (+0.013 pts/game per extra debut, p 0.01) that held after 2019 only, so it is not in the model.
