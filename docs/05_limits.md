# 5. Limits and open points

## Data
- **Coverage before 2012-13 outside England is thin.** Before 2012-13, under half the matches in most top flights have a usable manager. Scotland tiers 2–4 and the German second tier stay weak even after 2012-13. That's why the models are fitted on 2012-13 onwards.
- **English lower tiers, 1990–2004.** Coverage here dropped when the League Managers Association table was replaced by Wikipedia (11 Dec 2026):
  - Before the switch, English team-matches with a usable manager were 89.5%; after it, 88.9%.
  - 1990–2004 fell from about 89–92% to 79–84%.
  - 2010 onwards rose from about 85–92% to 95–98%. Many of the old LMA spells were open-ended and credited the wrong manager.
  - Where both sources name a manager, they agree 97.8% of the time.

  The missing seasons are mostly club-seasons with no Wikipedia season article or dated list. Examples: Shrewsbury, Wrexham, Chesterfield, Scunthorpe, Leyton Orient, Southend and Bristol Rovers.
- **Dates.** Some appointment dates are only known to the month, the year, or "in charge by the first match". Appointments that come from Transfermarkt team sheets run from the first to the last match observed, not contract dates.
- **League tables are derived from results.** Points deductions and official tie-breaks are not applied, so positions are approximate. The switch from 2 to 3 points for a win is set per country in `analytics/stats.py`. Those years are an assumption that hasn't been checked against an official source.
- **Club-name matching.** The club matches in `data/reference/club_alias_decisions.csv` were proposed by an AI assistant (Claude) and have not been checked by a person.
- **Transfermarkt data** (players, values, transfers, team-sheet managers) covers the top flights from 2012-13 only. Market values are Transfermarkt's crowd estimates, not fees or wages.
- **Odds** start in 2000-01.

## Method
- **Ratings across countries** are tied together only through cup and European matches, and lower tiers outside England are linked even more loosely. Differences inside one country are more reliable than those between countries.
- **The translation table** is slightly optimistic for promoted teams (−0.11 ppg on average).
- **Noise.** A 19-game outcome is dominated by match noise; the best R² any model could reach is about 0.35. All effects on hiring are small in points terms, and many have wide intervals.
- **Selection.** Only managers who were actually hired are observed. Clubs choose candidates, so what predicts success among hires may not hold for candidates who were never hired.
- **One definition of success:** points above expectation in the first 19 league games. Longer-term effects, player development, cups and finances are not the outcome. They are only tested as predictors, or not at all.
- **Many tests.** Many variables and interactions were tested. False-discovery-rate correction is applied where it matters, but treat any single significant term with care.
- **The mid-season sacking result depends on the control design.** Both designs are shown in [04_results.md](04_results.md).

## Not done (yet)
- Women's football, leagues outside the 11 countries, and English tiers 5 and below.
- Contract dates, wages, assistant coaches, and directors of football.
- Event or tracking data (expected goals and the like). The rating uses goals only.
