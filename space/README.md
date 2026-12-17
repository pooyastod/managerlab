---
title: managerlab hiring simulator and hot seat
emoji: ⚽
colorFrom: indigo
colorTo: green
sdk: gradio
sdk_version: 6.33.0
app_file: app.py
pinned: false
license: other
short_description: Who should a club hire, and who is next to be sacked?
---

# managerlab: hiring simulator and hot seat

Two tabs:

- **Hiring simulator.** Pick a club, a season and a decision point (1 August or 1 December). The app lists the managers the model would have ranked highest, using only what was known on that date. The prediction is points above expectation in the new manager's first 19 league games. It covers the top flights of England, Spain, Italy, Germany, France, the Netherlands, Portugal, Belgium, Turkey, Greece and Scotland, plus the English Championship, seasons 2012-13 to 2026-27.
- **Hot seat (updated daily).** For every club in the 2026-27 Premier League, Championship, La Liga, Serie A, Bundesliga and Ligue 1: the chance that the manager is gone within the next five league games, and this season's departures with what the model said the week before. The season is rebuilt from Wikipedia every day (`live.py`). The model was fitted on 1,345 in-season departures and tested on seasons it never saw (AUC 0.84).

- **Project, code and method:** [github.com/pooyastod/managerlab](https://github.com/pooyastod/managerlab); the sacking model is [doc 7](https://github.com/pooyastod/managerlab/blob/main/docs/07_sacking.md)
- **How the lists are built:** [`space/build_rankings.py`](https://github.com/pooyastod/managerlab/blob/main/space/build_rankings.py) and [`research/tier_translation/build_live_base.py`](https://github.com/pooyastod/managerlab/blob/main/research/tier_translation/build_live_base.py)

## What's in this Space

- `data/rankings.parquet`, `data/scenarios.parquet`: one ranked list (top 40) per club, season and decision point.
- `data/live_base.json`: frozen aggregates for the hot seat: pre-season strengths, managers' records and tenure as totals, the sacking model.
- `data/wiki_clubs.csv`: which Wikipedia article is which club.

No match results, spells or other source data are published. The hot seat's results and managers are read from Wikipedia while the app runs.

The demo uses the results-based simulator only. Every input built from Transfermarkt data (squad values, transfers, line-ups) and from betting odds is left out, so numbers can differ slightly from the full app.

## Read it with care

- The gaps between candidates are small. On later hires the model's top fifth beat its bottom fifth by about 2 points over 19 games, while a single manager's 19-game result varies by about ±7 points.
- The model doesn't know the squad, tactics, personal qualities, contracts or who was actually gettable. National-team jobs are not in the data.
- For 2026-27 the data ends on 20 September 2026, so the mid-season list uses that date and can't tell who is free.

## Licence and credits

The app code is MIT (see the GitHub repository). The ranking files are derived from these sources, credited here:

- engsoccerdata, James P. Curley (2016), free for non-commercial use
- OpenFootball (public domain)
- footballcsv cache of David Schoch's football-data (ODC-By 1.0)
- Wikipedia (CC BY-SA 4.0) and Wikidata (CC0). The hot-seat tables are derived from Wikipedia pages, linked by revision, and shared under CC BY-SA 4.0
- Manager names on team sheets from David Cariboo's transfermarkt-datasets (data from transfermarkt.com)

This is a non-commercial demo. Full details: [NOTICE.md](https://github.com/pooyastod/managerlab/blob/main/NOTICE.md).
