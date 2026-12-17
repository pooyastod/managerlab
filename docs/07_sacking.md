# 7. Who gets sacked? And a hot seat that updates itself

Docs 1–6 ask who a club should hire. This one asks the question before that: **when does a club let its manager go, and does it do so for the right reasons?** It has two parts:

1. **A sacking model**, fitted on 1,345 in-season departures (2012-13 to 2025-26) and tested on seasons it never saw.
2. **A live hot seat.** The Hugging Face Space rebuilds the current season from Wikipedia every day and applies the model, with no database and no manual step.

Code: `research/tier_translation/sack_model.py` (model and tests), `research/tier_translation/build_live_base.py` (frozen inputs for the live layer), `space/live.py` (the live layer), `space/app.py` (the "Hot seat" tab).

## The question, made measurable

One row per club and league match, when the club's manager for that match is reliably attributed and is not a caretaker. The target asks: **after this match, is the manager gone before the club's next league match of the same season?**

- **Seasons:** 2012-13 to 2025-26, all 11 countries and every tier with reliable attribution. That gives 135,177 rows and 1,345 departures, or 1.0% per match.
- **Not counted as a departure:**
  - leaving at the end of a season;
  - "left for another job": the manager starts at another club within 45 days. These 161 cases are dropped from the data, because a club poaching a manager is not the club deciding to sack him.
- **Dropped:** caretaker spells, meaning spells of 10 league games or fewer, since their end is not a sacking.
- **Event rows:** the club's next match must also be reliably attributed.

The data has no "manner of departure" field, so "departure" here means a sacking, a resignation under pressure or a mutual-consent exit. For mid-season exits that aren't to another job, that is nearly always the same thing.

## Features: only what was known after that match

Every feature is something a club, or a fan with the league table, knew after the match. The live layer can compute the same thing from Wikipedia every week.

| Feature | What it is |
|---|---|
| Season vs expectation | points minus expected points this season, per game, shrunk with 5 games |
| Last 5 vs expectation | the same over the last five league games |
| Position, gap to expected position, bottom three | league table after the match; expected position from pre-season strength |
| Stage, early season | game number divided by games in the season; the first five games |
| Tenure | games in charge at the club so far (log) |
| New this season | appointed during this season or the summer before it |
| Record at the club | the manager's points against expectation at this club, per game, shrunk with 10 games |
| Earlier record, first job | his record before this job, shrunk with 46 games (as in doc 3); no earlier job in the data |
| Club turnover | permanent appointments at the club in the three years before (capped at 5) |
| Top flight, expected strength | the league level and the club's pre-season expected strength |

**Expected points** come from the pre-season expected strength of both teams, home advantage and the ordered logit of doc 3. No in-season ratings are used, so nothing from later in the season leaks in.

**League offsets.** Points against expectation don't average zero within a league, because draw rates differ and one expectation model serves all leagues. La Liga, for example, runs about −0.25 a game. Every measure is therefore centred by **the league's average in the previous season**, which was known beforehand.

## How well it predicts

The model is a logistic regression on standardised features. It is fitted on 2012-13 to 2020-21 and tested on 2021-22 to 2025-26: 46,116 rows and 490 departures it never saw.

| Model (test seasons) | AUC | Log loss | Brier |
|---|---|---|---|
| Constant rate | 0.50 | 0.0589 | 0.01051 |
| League position only | 0.71 | 0.0559 | 0.01044 |
| Points against expectation only (season, last 5) | 0.80 | 0.0528 | 0.01038 |
| **Full model** | **0.84** | **0.0497** | **0.01023** |

**Ranking.** After each manager's last match, where did the model rank him in his league?

| Departures in the test seasons | Ranked 1st | Top 3 | Top 5 | Median rank |
|---|---|---|---|---|
| All leagues (470) | 35% | 66% | 80% | 2nd |
| Top flights of England, Spain, Italy, Germany, France (173) | 39% | 69% | 82% | 2nd |

**Precision.** The three highest-risk managers in a league in a given week were gone within five games **13%** of the time. Across all managers the figure is 5%.

**Calibration.** On the test seasons, predicted and observed rates match by decile. The top decile predicts 5.3% per match and observes 5.6%. Full table: `out/sack_calibration.csv`.

**What drives it** (standardised coefficients, training fit):
- **Last-five form against expectation is the strongest signal** (−0.97).
- **Record at the club** follows (−0.54).
- **Tenure** raises risk once results turn (+0.64), and the **first five games** are a honeymoon (−0.53).
- **Clubs that changed manager often** keep doing so (+0.32), and **top-flight** clubs act faster (+0.53).
- **Sitting below the expected position** adds risk (−0.23 on the gap).
- **League position on its own adds little** once results against expectation are known.

The full coefficients are in `out/sack_model.json`.

## The finding: clubs react to luck

The question here is whether clubs sack managers because a team plays badly or because results went against it. To separate the two, a club's points against expectation are split into two parts that add up exactly:

- **The goal-difference part:** the points a club's goal difference usually brings. Across seasons, points per game ≈ 1.37 + 0.63 × goal difference per game (R² 0.92). This part counts the club's expected points against expectation.
- **The luck part:** points beyond that, from winning or losing the close games.

Both parts enter a sacking model with only results and the non-results controls. Position and record terms are left out, because they are built from points and so already carry the luck. Then each part is checked against the next ten games under the same manager.

| Part (points per game) | Sacking response (log-odds per point per game) | Points per game over the next 10 games, per point per game now |
|---|---|---|
| Season: goal-difference part | −1.47 (s.e. 0.17) | **0.55** (s.e. 0.02) |
| Season: luck part | **−2.13** (s.e. 0.28) | **0.05** (s.e. 0.04) |
| Last 5: goal-difference part | −1.83 (s.e. 0.08) | |
| Last 5: luck part | −1.21 (s.e. 0.10) | |

Read across the rows:

- **Over the season,** clubs respond to luck at least as strongly as to performance. The difference leans towards luck (z = 2.0).
- **Over the last five games,** they weigh luck about two-thirds as much as performance.
- **Luck doesn't last.** It predicts almost nothing about the next ten games (0.05 against 0.55).

So a large share of sacking decisions answers a signal that carries little information about what comes next. That is the "outcome bias" that van Ours (*Journal of Economic Psychology*) finds with bookmaker odds. It also fits doc 4's result that the "new manager bounce" is mostly regression to the mean: a run of bad luck ends whether or not the manager goes.

The caveat: goal difference is itself partly luck, since finishing and goalkeeping vary. Without expected-goals data the split is cruder than an xG split would be, so this understates how much of the response is to noise.

## The live hot seat

The Space's "Hot seat" tab covers the 2026-27 Premier League, Championship, La Liga, Serie A, Bundesliga and Ligue 1. It refreshes once a day by itself.

**Where the data comes from.** Wikipedia's season articles, for example "2026–27 Premier League", fetched through the Wikipedia API (CC BY-SA 4.0, with revision ids shown).
- The **Personnel** table names every club's manager and marks caretakers.
- The **league table module** lists every played result as `match_HOME_AWAY=score`. That is in the article, or for La Liga, the Bundesliga and Ligue 1 in its "… table" template.
- Wikipedia also has dated match lists, but not in a form that's the same across leagues.

**How the season is rebuilt.** The pages carry no match dates, so the season is rebuilt from **weekly revisions** (every Monday since 3 August, plus the latest).
- A result belongs to the first week it appears in.
- The manager in charge of a match is the one named at the start of that week.
- A departure is a change of name between two weekly revisions.
- Past weeks are cached, so a daily refresh fetches only a few pages.

**What is frozen, from the research data** (`space/data/live_base.json`, aggregates only):
- each club's pre-season strength;
- the manager in charge at the end of 2025-26, with his games and record at the club;
- managers' earlier records;
- each club's recent appointments;
- the league offsets and the model, refitted on all seasons with the same features and scaling.

**Outputs:**
- per club: table position against expected position, points against expectation, last five, games in charge, and the chance that the manager is gone within the next five games (1 − (1 − p)⁵);
- this season's departures, with the model's risk and the club's rank the week before.

**Checks.**
- The parsers are tested on the real formats of all six articles: caretakers, `{{sortname}}`, `{{nobreak}}`, non-ASCII team codes, linked scores.
- The whole pipeline was run on weekly revisions rebuilt from the database's own 2026-27 results (to 20 September). The match counts came out equal in all six leagues.
- In that run, the managers who had already left were ranked 1st or 2nd in their league the week before in five of six cases: Heckingbottom (Preston), Corberán (Valencia), Polanski (Gladbach), Cuesta (Parma) and Grosso (Fiorentina). The sixth, Tedesco (Bologna), was 5th.

**Once a season,** the frozen inputs need rebuilding after the summer: new pre-season strengths, and the end-of-season managers. Run `sack_model.py` and then `build_live_base.py` with the new season's data, and add promoted clubs to `space/data/wiki_clubs.csv`. League One and League Two can join once their current-season results are in the database, because pre-season strengths need them.

## Limits

- **No reasons.** The model sees results, tenure and history. It can't see board politics, a manager's own wish to leave, injuries, ownership changes or dressing-room trouble. Some departures (a resignation in a good run, a new owner's own choice) are unpredictable from results.
- **Departures are mixed.** Sackings, resignations under pressure and mutual-consent exits are counted together. Moves to other jobs within 45 days are removed, but a move after a longer gap would still count.
- **Live dating is weekly.** A result is dated to the week it first appeared on Wikipedia, and a sacking and appointment in the same week as a match can attribute that match to the wrong manager. Wikipedia is fast but not instant, and edits can be wrong for a while.
- **Coverage.** Training uses 11 countries where attribution is reliable; the live layer covers 6 leagues. Ten promoted clubs from second tiers abroad have no previous manager in the data and are treated as starting fresh.
- **Luck is measured crudely.** As above, the split uses goal difference, not expected goals.
