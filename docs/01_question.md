# 1. The question

## The two questions

**Q1. How does performance at one level translate to another?**
If a manager does well in League Two, what is that worth in League One, the Championship or the Premier League? This has two parts:
- **Teams:** what is a points-per-game rate in one league worth in another league? This needs every league and tier on one strength scale.
- **Managers:** a manager whose teams did better than expected at one level, does he keep doing better than expected after moving up, moving down, or switching country?

**Q2. Which manager suits which team, in which league position?**
Given a club at a given moment, for example 1 August before the season, or 1 December while near the bottom of the table, which available managers are most likely to get more out of the squad than expected? And is there any "fit", meaning managers who suit certain kinds of club, or is it just general quality?

## How the questions are made measurable

- **Expected results come first.** A manager isn't judged on raw points, because a big club wins more whoever is in charge. Each match has an expected number of points, and a manager is judged on **points above expectation per game**. Three expectations ("baselines") are used, from crude to sharp:
  1. **Rating:** the club's strength expected before the season, from last season's results on a single scale for all leagues. Available for every league and season.
  2. **Squad value:** the rating plus the club's pre-season Transfermarkt squad value. Top flights from 2012-13.
  3. **Bookmaker odds:** the pre-match odds. From 2000-01. The market already knows the squad, the injuries, and who the manager is.
- **The outcome for a hire** is the new manager's points above expectation over his **first 19 league games**, half of a 38-game season.
- **"Who to hire" becomes a ranking problem.** At a given date, rank the candidates by predicted first-19-game over-performance at this club. The ranking only uses information available on that date. It is then checked on hires the model never saw: did the managers ranked higher actually do better?
- **Fit becomes an interaction test.** Does a manager trait (his record, experience, playing style, the money he usually has, the kind of players he uses) predict better or worse results depending on the club's situation (squad, money, league, table position)?

## Scope
- Men's club football, 11 European countries, seasons 1990-91 to 2026-27.
- Models are fitted on **2012-13 onwards**, where manager coverage is near complete (see [02_data.md](02_data.md)). Earlier seasons only provide managers' earlier careers.
- Only head coaches are counted. Caretaker spells are recorded and shown, but they don't count as hires.

## Short answers (details in [04_results.md](04_results.md))
- **Q1, teams:** yes, there is a usable translation table. On average, 1.8 points per game in League Two is worth about 1.45 in League One, 0.94 in the Championship and 0.41 in the Premier League. When checked on promoted teams, the table is slightly optimistic, by about 0.11 ppg.
- **Q1, managers:** over-performance carries over when a manager moves to another club **in the same tier** (about 0.36 of it shows up again). It does **not** carry over when he changes tier (about 0.00). A great record in a lower tier tells you very little about the next tier up.
- **Q2:** track record helps, and **counts more at stronger clubs**. Mid-season hires and step-ups do a little worse. Beyond that, no reliable manager–club fit was found: style, squad age, money, the kind of players a manager uses, or a record at similar clubs. The bookmakers already price most of what a record says. On hires the models never saw, the top fifth of ranked candidates beat the bottom fifth by about **0.1 points per game**, roughly 2 points over 19 games. It's real, but small next to the noise.
