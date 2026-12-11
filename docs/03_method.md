# 3. Method

The pipeline runs in four layers: **data → expectations → managers → hiring models.** Every step that uses time is built leak-free: anything predicted for a date only uses what was known before that date. Scripts are in `research/tier_translation/`. The order to run them is in [06_reproduce.md](06_reproduce.md).

## 3.1 Data layer
- PostgreSQL, built by `ingestion/` and `processing/`. Every row keeps its source. Hand decisions live in CSV files under `data/reference/`, never as edits in the database.
- League tables and champions are **derived** from results, and only for seasons that are a complete double round robin (`ingestion/derive_standings.py`).
- Each league team-match has a manager and a confidence level. The research only uses the verified, high and medium levels; [02_data.md](02_data.md) shows how much that covers.

## 3.2 One strength scale for every league (`rating.py`)
A single least-squares model for every league, tier and country, 1990-91 onwards:

```
goal difference (clipped to ±6) = home advantage[group] + s[home club, season] − s[away club, season] + noise
```

- `s` is a club's strength in a season, in goals per game against an average team.
- Home advantage is estimated separately for each country's league, for domestic cups and for European games. Finals and super cups count as neutral.
- **Linking the leagues.** Within a league, strengths only mean something relative to each other. They are tied together in two ways:
  - **cup and European games** between clubs from different leagues;
  - **club continuity:** a penalty (λ = 40, chosen by held-out cross-validation) on how much a club's strength changes from one season to the next. Promoted and relegated clubs carry their level across tiers.
- Output: 18,603 club-seasons on one scale (`out/ratings_full.csv`, table `team_season_ratings`).

## 3.3 From strength to expected points (`translate.py`)
- An **ordered logit** turns the expected goal difference of a match (home advantage + s_home − s_away) into win, draw and loss probabilities, and so into expected points (xPts).
- **The translation table** (`out/ppg_translation.csv`) inverts this: a points-per-game rate in one league becomes a strength, then the points per game that strength would earn one, two or three tiers up against that league's clubs.

## 3.4 Pre-season expectations (`prior.py`, `overperf.py`)
- **Leak-free.** For season S, the ratings are refitted on seasons up to S−1 only.
- The expected strength for season S comes from the filtered strength in S−1, with separate slopes for clubs that were promoted, relegated, stayed up, or are new, plus a league intercept. Fit: R² 0.886, RMSE 0.377 goals per game.
- **Over-performance** of a team-match = points − xPts, centred within each league-season (this removes differences in draw rates between leagues and eras).

## 3.5 Managers: spells, noise and shrinkage (`carry.py`, `lib.py`)
- A **spell** is a run of usable matches for one manager at one club. Its over-performance is the average over those matches.
- **Most of a spell's result is noise.**
  - One match's points vary by about 1.2 around expectation.
  - The true spread of manager quality across spells is about **0.18 points per game**.
  - Splitting each spell into odd and even games, the two halves correlate only about **0.40** (spells of 38+ games).
- Records are therefore **shrunk towards 0** with k = 46 games: `shrunk = mean × n / (n + 46)`. The 46 is the ratio of match-level noise variance to true between-spell variance, so a 46-game record counts for half its face value.
- **Carry-over.** Take every pair of consecutive spells at different clubs (both 10+ games, the second starting within 4 years, no caretaker spells). Regress the next spell's over-performance on the shrunk previous one with weighted least squares, separately for each kind of move: same tier, up one tier, down one, two or more tiers, and top flight in another country. A slope of 1 means the record fully carries over; 0 means it tells you nothing.

## 3.6 Other baselines
- **Squad value** (`squad.py`, `squad_baseline.py`). Pre-season Transfermarkt squad value, in logs relative to the league mean, added to the rating expectation. Top flights from 2012-13.
- **The XI fielded** (`lineup_agg.py`, `xi.py`, `xi_carry.py`). The value of the starting XI in each game, using values frozen at 1 August. This splits a manager's over-performance into three parts:
  - **budget:** what the squad value explains;
  - **selection:** what the XI actually fielded explains beyond that;
  - **coaching:** results beyond the XI.
- **Bookmaker odds** (`odds_cmp.py`, `odds_hire.py`). Implied probabilities, normalised to sum to 1, give xPts per match. The odds already know the manager, so this baseline asks what a record tells you *beyond what the market already prices*.

## 3.7 Hires and the outcome (`fit_data.py`, `fit_model.py`)
- **What counts as a hire:** a non-caretaker spell starting from July 1996 on, with at least 10 of its first 19 games usable. That gives 4,240 hires over all tiers, of which 2,041 are top-flight hires from 2012-13.
- **The outcome** (`y19`) is points above expectation per game over the first 19 league games. `y19_sq` uses the squad-value baseline and `y19_odds` the odds baseline.
- **Features known at the hire.** Manager side:
  - shrunk previous record, overall and within the same tier;
  - games managed before;
  - first job or not;
  - a step up (never managed at this level before);
  - age;
  - the strength of his last league compared with this one;
  - years out of work;
  - same country or not;
  - a return to a former club.

  Club side:
  - mid-season hire or not;
  - table position (bottom fifth, top 30%);
  - form over the last 8 games before the hire;
  - expected strength compared with the league.

  Interactions: the manager's record × each of the club's situations.
- **The noise ceiling.** The first-19-game outcome has a variance of 0.126 (points per game, squared). Pure match noise accounts for 0.082 of it, so even a perfect model could not explain more than about **R² ≈ 0.35**.

## 3.8 Testing on later hires the model never saw
- Models are fitted on earlier hires and tested on later ones. The two splits are:
  - **all tiers:** trained on 1996–2016, tested on 2016–2026;
  - **top flights:** trained on 2012–2019, tested on 2019–2026.
- What is reported:
  - **Test R².**
  - **The manager-part slope.** Within one club, only the manager terms change the ranking, so the check is whether the predicted manager part comes true: regress the realised outcome on it (1 = right on average, 0 = useless), with a 95% interval.
  - **Top fifth minus bottom fifth:** the realised gap between hires ranked in the top and bottom fifth, in points per game.
- **Many tests at once.** When many variables are tested, p-values are adjusted for the false discovery rate (Benjamini–Hochberg). Standard errors are clustered by manager.

## 3.9 The full decision model (`hire_vars.py`, `decision_features.py`, `decision_model.py`)
- 82 variables per top-flight hire from 2012-13, in six groups:
  - **A.** Squad at hire: value, depth, age, star concentration, momentum.
  - **B.** Players used: minutes for under-21s, new signings and foreigners.
  - **C.** Transfers and windows: spend before the hire, and whether a window is open.
  - **D.** League: strength compared with the Premier League, inequality.
  - **E.** Club context: attendance, European games, manager turnover.
  - **F.** Style and background: formation, back three, strikers, the age of players a manager uses, and how well that matches the club.
- **Money history:** the transfer backing a manager has had before, and the level of club he is used to.
- **Ridge regression** on standardised features. The penalty is chosen by time-ordered validation inside the training years. Blocks of features are added one at a time to see what each adds.
- **As of any date** (`asof_tables.py`, `decision_context.py`): every candidate's record, money history and style are rebuilt as of 1 August or 1 December of any season. A past season therefore only shows managers who had managed by then, with their records up to that date.

## 3.10 Other analyses
- **Mid-season sackings** (`sacking.py`, `sacking_b.py`). Compare an in-season change after a bad run (8 games before against 8 after) with similar bad runs where the manager stayed. This follows van Ours & van Tuijl. Two designs for the control windows are reported, because the choice of controls drives the answer.
- **Record at similar clubs** (`similar_record.py`). Each past match is weighted by how similar that club and league were to the hiring club. The weighting widths are tuned on the training years.
- **Player-based measures** (`player_tables.py`, `manager_player_stats.py`):
  - how the value of a manager's signings moved after they joined, against comparable signings;
  - youth debuts;
  - the under-21 share of minutes;
  - the age of the players he uses.

  Each is tested the same way as above.
- **Money in three versions** (`snapshots.py`, `snapshots_index.py`, `value_tables.py`):
  - nominal euros;
  - real 2025 euros, deflated by the July euro-area HICP from Eurostat;
  - market-adjusted 2025 euros, deflated by a chain-linked index of top-11 squad values across the leagues.
