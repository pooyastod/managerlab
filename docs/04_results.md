# 4. Results

All numbers below come from the files in `research/tier_translation/out/` (rebuilt 11 Dec 2026). Points per game is shortened to **ppg**. "Above expectation" is measured against the rating baseline unless a different baseline is named. Standard errors are in brackets.

## 4.1 One scale for all leagues

Average club strength, in goals per game against an average team, over seasons 2015-16 to 2024-25:

| League | Strength | | League | Strength |
|---|---|---|---|---|
| England 1 | 2.25 | | Netherlands 1 | 0.71 |
| Spain 1 | 2.04 | | Turkey 1 | 0.68 |
| Germany 1 | 1.91 | | Greece 1 | 0.46 |
| Italy 1 | 1.74 | | England 3 | 0.40 |
| France 1 | 1.49 | | Scotland 1 | 0.03 |
| England 2 | 1.10 | | England 4 | −0.06 |
| Portugal 1 | 1.06 | | Scotland 2 | −0.96 |
| Germany 2 | 0.82 | | Scotland 3 | −1.89 |
| Belgium 1 | 0.74 | | Scotland 4 | −2.56 |

Leagues in different countries are tied together only through cup and European games, so a figure like "the Championship is level with the Portuguese top flight" is less precise than comparisons inside one country.

## 4.2 Q1, teams: the points translation (`out/ppg_translation.csv`)

What a ppg rate in one English tier is worth one, two or three tiers up:

| ppg in | One tier up | Two up | Three up |
|---|---|---|---|
| League Two, 1.4 | 1.07 | 0.63 | 0.25 |
| League Two, 1.8 | 1.45 | 0.94 | 0.41 |
| League Two, 2.2 | 1.89 | 1.35 | 0.66 |
| League One, 1.8 | 1.26 | 0.60 | |
| Championship, 1.8 | 1.01 | | |

Germany and Scotland are in the same file.

![The Leagues page: strength by league (2012-13 onwards) and the points translator](img/leagues.png)

**Checked on promoted teams:** their actual ppg after promotion is on average **0.11 ppg below** what the table predicts, and the correlation between predicted and actual is 0.43. The table is a fair guide but slightly optimistic for promoted teams.

## 4.3 Q1, managers: does over-performance carry over? (`out/carry_over.csv`)

The true spread of manager quality across spells is about **0.18 ppg**. Records are shrunk with k = 46 games. Slope of the next spell's over-performance on the shrunk previous record:

| Move | Moves | Carry-over |
|---|---|---|
| Same tier | 1,202 | **0.36** (0.08) |
| Up 1 tier | 205 | −0.06 (0.12) |
| Down 1 tier | 260 | 0.08 (0.13) |
| Up 2+ tiers | 63 | −0.04 (0.16) |
| Down 2+ tiers | 70 | −0.07 (0.36) |
| Top flight, another country | 328 | 0.15 (0.11) |
| All moves | 2,128 | 0.25 (0.05) |

- Fitting both cases in one model gives a carry-over of **0.37 within the same tier and 0.00 when the tier changes**. The gap between the two is significant (p = 0.001).
- The same pattern holds for moves after 2008, where coverage is best: 0.40 (0.08) within a tier and −0.14 (0.18) going up one tier.

![A manager page: the career estimate with its range, each spell against expectation, and the budget / selection / coaching split](img/manager.png)

**Answer:** a manager's over-performance is partly real and partly travels with him, but only within the same level. Doing better than expected in a lower tier gives almost no information about how he will do a tier higher.

## 4.4 What the betting market already knows (`odds_hire.py`, `odds_cmp.py`)
- A manager's previous record predicts his first 19 games:
  - against the rating baseline, with a slope of **0.39** (0.06);
  - against the bookmaker odds, with a slope of only **0.13** (0.04).

  The market already prices about two-thirds of what a record says, but not all of it.
- After game 19 the slope against the odds falls to 0.06 (0.03). Once the market has seen a manager at his new club, almost nothing is left over.
- Against the odds, spell-level over-performance is indistinguishable from noise. This is expected, because the odds update with every match.

## 4.5 Q2: what predicts a new manager's first 19 games (`out/fit_coefs.csv`)

Weighted least squares on 4,240 hires, all tiers, from July 1996. The outcome is ppg above expectation:

| Term | Coefficient |
|---|---|
| Previous record (shrunk, ppg) | **+0.37** (0.10) |
| Step up (never managed at this level) | −0.05 (0.03) |
| Mid-season hire | −0.06 (0.02) |
| Club in the bottom fifth at a mid-season hire | −0.07 (0.02) |
| Club in the top 30% at a mid-season hire | +0.16 (0.03) |
| Form over the last 8 games before the hire | +0.05 (0.01) |
| **Record × club strength compared with its league** | **+0.93** (0.20) |
| Record × mid-season | −0.25 (0.13) |
| Experience (log games), age, first job, lower tier | ≈ 0, all non-significant |

How these hold up against the other baselines (`out/fit_robustness.csv`):

| | Rating, all tiers | Rating, top flights 2012+ | Squad value, top flights 2012+ | Odds, 2000+ |
|---|---|---|---|---|
| Hires | 4,240 | 2,041 | 2,031 | 3,951 |
| Record | +0.34* | +0.49* | +0.34* | +0.10 |
| Record × strong club | +0.88* | +1.22* | +0.99* | +0.18 |
| Mid-season | −0.05* | −0.06* | −0.07* | 0.00 |

\* = significant at 5%.

- The record matters, and matters **more at clubs that are strong for their league**.
- Most of this is already in the odds.
- Experience and age add nothing once the record is known.

## 4.6 Does the ranking work on hires the model never saw? (`out/simulator_validation.csv`)

Simulator ("fit model + career path"):

| Test | R² | Manager-part slope (95% interval) | Top minus bottom fifth |
|---|---|---|---|
| All tiers, trained 1996–2016, tested 2016–2026 (2,047 hires) | 0.027 | 0.35 (0.12 to 0.59) | **0.11 ppg** |
| Same, judged against the odds | | 0.27 (0.10 to 0.43) | 0.08 ppg |
| Top flights, trained 2012–19, tested 2019–26 (972 hires) | 0.100 | 0.75 (0.56 to 0.95) | 0.13 ppg |
| Same, judged against the odds | | 0.31 (0.15 to 0.46) | 0.11 ppg |

The ranking works out of sample, but the effect is small:
- The candidates ranked in the top fifth beat those in the bottom fifth by about 0.1 ppg, about **2 points over 19 games**.
- The noise ceiling for this outcome is R² ≈ 0.35.

## 4.7 Does more data about the club and the manager help? (`out/decision_validation.csv`, `out/group_gains.csv`)

Full decision model, top flights, trained 2012–19 and tested 2019–26:

| Features | Count | Test R² | Manager-part slope against the odds |
|---|---|---|---|
| Simulator features | 23 | 0.102 | 0.39 (0.21 to 0.58) |
| + club situation (squad, players, money, windows, league, club) | 66 | 0.146 | 0.28 (−0.02 to 0.58) |
| + manager money and style history | 76 | 0.150 | 0.29 (0.01 to 0.57) |
| + new manager × club terms | 89 | 0.143 | 0.23 (−0.02 to 0.47) |

Gain in test R² from each group of variables, ridge model:

| Group | Against the rating baseline | Against the odds |
|---|---|---|
| A. Squad at hire | +0.087 (+0.063 to +0.110) | ≈ 0 |
| C. Transfers before the hire | +0.033 | ≈ 0 |
| E. Club context | +0.061 | ≈ 0 |
| B. Players used, D. league, F. style | ≈ 0 | ≈ 0 (style +0.009) |
| All groups before the hire | +0.091 | ≈ 0 |

- Club data improves the prediction of **the club's** results, because the rating baseline doesn't know the squad.
- It does **not** improve the **ranking of managers**. Against the odds, nothing adds anything.
- **Manager–club fit.** 18 variables were tested in the form "record × club or style variable", each against all three baselines (54 tests). Examples: back-three fit, two-striker fit, the age-profile gap, a foreign manager, net spend and European games.
  - Only one survives the false-discovery-rate correction. Against the rating baseline, a record counts less at clubs playing European football (−0.27, q = 0.005).
  - That one disappears against squad value (q = 0.21) and against the odds.
  - No style or money "fit" term survives. See `out/fit_interactions.csv`.
- **Record at similar clubs:** no gain out of sample (`out/similar_record_validation.csv`).
- **Player-based measures:** signing value added, youth debuts, under-21 minutes and age of players used. None predicts out of sample (`out/player_measures_validation.csv`).

## 4.8 Budget, selection or coaching? (`out/xi_carry.csv`, top flights 2012+)

| Part | Share of the variance in managers' over-performance | Carry-over to the next club (834 moves) |
|---|---|---|
| Budget (squad value) | 26% | **0.35** (0.04) |
| Selection (the XI fielded) | 8% | 0.17 (0.04) |
| Coaching (results beyond the XI) | 66% | **−0.01** (0.12) |
| Total | | 0.45 (0.12) |

The part that travels with a manager is the part tied to money: managers move between similarly resourced clubs. The coaching part, which is most of the spread, does not reliably repeat at the next club.

## 4.9 Do mid-season sackings work? (`sacking.py`, `sacking_b.py`)

- 2,346 in-season changes after a bad run, against comparable bad runs where the manager stayed.
- The clubs that changed went from −0.44 ppg below expectation in the 8 games before to −0.08 in the 8 after.
- Similar bad runs without a change recover almost as much. The bounce is mostly **regression to the mean**:

| Control design | Effect of the change (ppg) |
|---|---|
| Controls keep the same manager before *and* after (this flatters the controls) | −0.05 (0.01) |
| Controls keep the same manager before only | **+0.00 (0.01)** |

With the fairer control design, a mid-season change has no measurable effect on the next 8 games.

## 4.10 Bottom line
1. **Leagues:** one strength scale and a translation table work, with care across countries.
2. **Managers:** about 0.18 ppg of real spread. A record needs about 46 games to count for half its face value. It carries over **within a tier**, not across tiers.
3. **Hiring:** the useful rules are general ones. A good record counts, especially at strong clubs. Be cautious with step-ups and mid-season hires. No specific manager–club fit could be found in this data, and the betting market already prices most of what a record shows.
