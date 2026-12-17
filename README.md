# managerlab: who should a football club hire?

A football-manager analytics project built from free, public data. It covers 11 European countries, the 1990-91 to 2026-27 seasons, about 202,000 league matches and 5,200 managers. It has two parts:

1. **A research question.** How does a manager's performance at one level translate to another? And which manager suits which club, in which league position?
2. **A local web app (managerlab)** for exploring it: manager, club and player pages, every league on one strength scale, rankings against expectation, and a hiring simulator that ranks candidates for any club at any date.

**▶ Try it online:** [huggingface.co/spaces/pooyastod/managerlab](https://huggingface.co/spaces/pooyastod/managerlab). The **hiring simulator** has precomputed lists for 12 leagues from 2012-13 to 2026-27, and the **hot seat** shows each manager's chance of being gone within five games in six leagues, rebuilt daily from Wikipedia (see [`space/`](space/) and [doc 7](docs/07_sacking.md)).

![Hiring simulator: candidates for Tottenham Hotspur before the 2026-27 season, ranked by predicted points above expectation over their first 19 games](docs/img/hiring.png)

*The hiring simulator: candidates for Tottenham Hotspur on 1 August 2026, ranked by the points per game above expectation predicted for their first 19 games. Manager photos are hidden in these screenshots.*

## The question
- **Q1.** If a manager does well in League Two, what is that worth in League One, the Championship or the Premier League? This is asked for teams (points per game across leagues) and for managers (does over-performance survive a move?).
- **Q2.** Given a club, a date and a league position, which available managers are most likely to get more out of the squad than expected over their first 19 games? And is there a real manager–club *fit*?

Managers are never judged on raw points. Every match has an expected result, from a club's pre-season strength, its squad value, or the betting odds, and a manager is judged on **points per game above expectation**.

## What I found
- **One scale works.** A single model puts all 18 leagues and tiers on one strength scale. For example, 1.8 points per game in League Two is worth about 0.41 in the Premier League. On promoted teams the table is slightly optimistic (by 0.11 ppg).
- **Managers matter, but noisily.** The real spread between managers is about 0.18 points per game. A record needs about 46 games before it counts for half its face value.
- **Records travel within a level, not across levels.** About 0.36 of a manager's over-performance shows up again at his next club in the same tier, and about **0.00 when he moves up or down a tier**.
- **What predicts a new manager's first 19 games:**
  - his record, which counts **more at clubs that are strong for their league**;
  - mid-season hires and step-ups do slightly worse.

  The betting market already prices about two-thirds of what a record says.
- **No specific "fit" was found.** Style, squad age, money, the players a manager uses, or a record at similar clubs: none of these improves the ranking on later hires the model never saw.
- On those later hires, the top fifth of ranked candidates beat the bottom fifth by about **0.1 points per game**, roughly 2 points over 19 games. It's real, but small.
- **Mid-season sackings:** the "new manager bounce" is mostly regression to the mean. Against fair controls, the effect of a change is about zero.
- **Who gets sacked, and why.** A model of 1,345 in-season departures ranks the manager who leaves among the three highest-risk in his league **two times in three** on seasons it never saw (AUC 0.84). Clubs react to **luck** (points beyond what the goal difference usually brings) about as strongly as to performance, though luck predicts almost nothing about the next ten games. See [doc 7](docs/07_sacking.md).

## The app
| Every league on one scale | A manager against expectation |
|---|---|
| ![Leagues on one scale and the points translator](docs/img/leagues.png) | ![Eddie Howe: career estimate against expectation, split into budget, selection and coaching](docs/img/manager.png) |

## Documentation
| | |
|---|---|
| [1. The question](docs/01_question.md) | what is asked and how it is made measurable |
| [2. Data](docs/02_data.md) | sources, **licences**, coverage, and how to check any fact |
| [3. Method](docs/03_method.md) | ratings, expectations, shrinkage, carry-over, hiring models, validation |
| [4. Results](docs/04_results.md) | the full results with numbers and uncertainty |
| [5. Limits](docs/05_limits.md) | what the data and the method can't do |
| [6. Reproduce](docs/06_reproduce.md) | rebuild everything from the raw sources, and the repository layout |
| [7. Who gets sacked?](docs/07_sacking.md) | a sacking model, the luck finding, and the live hot seat that updates itself |

## Quick start
```bash
pip install -r requirements.txt
docker compose up -d
```
This repository ships **code only**; the data has to be downloaded from each source under its own terms. To build the database and the research outputs, follow [docs/06_reproduce.md](docs/06_reproduce.md). Then:
```bash
./start_web.command      # http://localhost:8504
python3 -m pytest -q     # tests, no data needed
```

## Stack
PostgreSQL 16 (Docker), Python (pandas, NumPy, SciPy, statsmodels, scikit-learn, SQLAlchemy), FastAPI, and a hand-written HTML/JS front end.

## Data and licences
The code is under the MIT licence (`LICENSE`). **No third-party data is included.** The sources are engsoccerdata, OpenFootball, footballcsv/Soccerverse, the Transfermarkt datasets (dcaribou), football-data.co.uk, Wikidata, Wikipedia, Wikimedia Commons and Eurostat. Their terms range from public domain to "private use only", so a database built from them must not be republished. Details and credits: [docs/02_data.md](docs/02_data.md) and `NOTICE.md`.

## Author
Pouya Sotoudeh, MSc Data Science, University of Milano-Bicocca.
