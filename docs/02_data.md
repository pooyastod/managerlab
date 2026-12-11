# 2. Data: sources, licences, coverage, and how to check it

Everything here comes from free, public sources. **This repository contains no third-party data**: no raw files, no database dump, no row-level outputs. It holds the code, the hand-made reference files in `data/reference/`, and aggregate research results such as model coefficients and validation tables. To run the project you download the sources yourself (see [06_reproduce.md](06_reproduce.md)) and accept each source's terms.

> I'm not a lawyer. This page records what each source says about reuse, as I read it on 11 Dec 2026, and how this project deals with it. If you plan anything beyond personal research, read the original terms yourself.

## 2.1 Sources and licences

| Source | What it gives this project | Licence / terms (as published by the source) | What that means here |
|---|---|---|---|
| **engsoccerdata** (James P. Curley), [github.com/jalapic/engsoccerdata](https://github.com/jalapic/engsoccerdata) | League results 1990-91 onwards for 11 countries: England tiers 1–4, Germany tiers 1–2, Scotland tiers 1–4, and the top flights of Italy, Spain, France, the Netherlands, Belgium, Portugal, Turkey and Greece | The GitHub README says the data is **free to use for non-commercial use** and asks you to credit the source. The CRAN package is GPL (≥ 2). | Non-commercial use only. Credit: *James P. Curley (2016). engsoccerdata: English Soccer Data 1871-2016.* Not redistributed. |
| **OpenFootball** ([github.com/openfootball](https://github.com/openfootball)) | England 2022-23; 2025-26 and the started 2026-27 for England, Spain, Italy, Germany and France; Champions League (2011-12 on), Europa League (2020-21 on), Conference League (2021-22 on), FA Cup and EFL Cup (2018-19 on), Coppa Italia (2020-21 on) | **Public domain**: "use as you please with no restrictions whatsoever". | Free to use. Credit given anyway. |
| **footballcsv / cache.soccerverse** ([github.com/footballcsv/cache.soccerverse](https://github.com/footballcsv/cache.soccerverse)), a cache of David Schoch's [football-data](https://github.com/schochastics/football-data) | France 1994-95, plus a second source to cross-check top-flight scores 1990-91 to 2018-19 | The cache repository is **CC0-1.0**. The upstream dataset is under the **Open Data Commons Attribution License (ODC-By 1.0)**. | Attribution to David Schoch / Soccerverse is given (ODC-By asks for it). Not redistributed. |
| **Transfermarkt datasets** (David Cariboo), [github.com/dcaribou/transfermarkt-datasets](https://github.com/dcaribou/transfermarkt-datasets) and the Kaggle version [player-scores](https://www.kaggle.com/datasets/davidcariboo/player-scores) | The manager named on each team sheet for top-flight league games, cups and European games from 2012-13; players, appearances, line-ups, market values and transfers | The repository is labelled **CC0-1.0**. The data is **scraped from transfermarkt.com**, which says its data is protected under German law and does not license it. | Downloaded by hand, used for personal research, never redistributed. Market values are Transfermarkt's estimates. Treat this as the most restricted source: don't publish anything row-level built from it. |
| **football-data.co.uk** ([data page](https://www.football-data.co.uk/data.php)) | Pre-match 1X2 betting odds (2000-01 on) and a third score cross-check | The site says use is **"intended for private individuals only"**, **"NOT commerical or data training products using automated bots/scrapers/AI"**, and that the data is provided **"for the purposes of league match prediction only"**. | Personal, non-commercial research only. Not redistributed. `ingestion/fetch_odds.py` downloads the season files politely (one request per second). If you run it, you are bound by the site's terms. Downloading the files by hand works just as well. |
| **Wikidata** ([licensing](https://www.wikidata.org/wiki/Wikidata:Licensing)) | Coaching spells, Wikidata ids, birth dates, nationalities, links to photos | Structured data is **CC0**. | Free to use. |
| **Wikipedia**: English, plus German, Spanish, French, Italian, Dutch, Portuguese, Greek and Turkish | Club "list of managers" pages and club articles; club season articles; division season "Managerial changes" tables; "List of Premier League managers"; lists of cup and European finals | Text is **CC BY-SA 4.0** (and GFDL). Reusers must credit the authors, link the licence, say what was changed, and share adaptations under the same licence. | Facts are extracted for personal research. The page title and revision id behind every extracted appointment are stored, so each one can be traced. Anything published that is built from these pages must be credited and released under CC BY-SA 4.0. |
| **Wikimedia Commons** | Manager photos in the web app | **Each file has its own licence**, shown on its file page. | The app stores **links only**, never copies, and links each photo to its file page, where the author and licence are shown. Screenshots that show photos are subject to those licences. |
| **Eurostat**: HICP, euro area, all items, index 2025 = 100 (`prc_hicp_minr`), July values | Converting money to 2025 euros | Free reuse, including commercial, as long as **Eurostat is named as the source** and changes are stated. | Source: Eurostat. Changed: only the July value of each year is used, typed into `research/tier_translation/snapshots_index.py`. |

**Not used:** the League Managers Association table that circulates on GitHub (iainharlow/English-Football-Managers) was used early in development and later removed. It is not in the repo, not in the database, and not needed to rebuild anything. While Wikipedia replaced it, it was used only to *compare* coverage (see [05_limits.md](05_limits.md)).

### What you may do with the outputs

- **Code** (this repo): MIT, see `LICENSE`.
- **The database you build** mixes all the sources above, so it inherits the strictest terms: non-commercial (engsoccerdata), private use only (football-data.co.uk), no redistribution (Transfermarkt), and share-alike with attribution (Wikipedia). **Don't publish the built database or row-level exports.**
- **Aggregate results** in this repo (coefficients, validation tables, the league translation table) are statistics computed from the data. They contain no rows of any source.
- **Photos**: always link to the Commons file page; never copy the files.

## 2.2 Coverage

### Matches
| | |
|---|---|
| League matches | 202,432 (404,864 team-matches) |
| Cup, European and super-cup matches | 21,430 |
| Seasons | 1990-91 to 2026-27 (the last one in progress) |
| Clubs | 657 with league matches; 2,365 including cup and European opponents |
| Manager records | 5,200; of these, 2,860 have league matches the research can use |
| Bookmaker odds | 151,142 league matches (2000-01 onwards) |

League coverage by country and tier (seasons are named by their first year):

| Country | Tier | Seasons | Matches |
|---|---|---|---|
| England | 1–2 | 1990–2026 | 14,058 / 19,967 |
| England | 3–4 | 1990–2025 | 19,524 / 19,124 |
| Germany | 1 / 2 | 1990–2026 / 1990–2025 | 11,086 / 11,281 |
| Spain, Italy, France | 1 | 1990–2026 | 13,913 / 12,694 / 13,031 |
| Netherlands | 1 | 1990–2024 | 10,636 |
| Portugal, Turkey, Greece | 1 | 1994–2024 | 8,958 / 9,786 / 7,901 |
| Belgium | 1 | 1995–2024 | 8,394 |
| Scotland | 1–2 / 3–4 | 1994–2024 / 1997–2024 | 6,731, 5,492 / 4,929, 4,927 |

### Managers per match

Every league team-match carries the manager in charge and a confidence level: **verified, high, medium, low** or **none**. The research uses only verified, high and medium; this document calls those *usable*. Low-confidence or empty matches stay in the database but are left out of every model.

Share of league team-matches with a usable manager:

| Country | Tier | 1990-91 to 2011-12 | 2012-13 onwards |
|---|---|---|---|
| England | 1 | 91.2% | 99.9% |
| England | 2 | 93.5% | 96.0% |
| England | 3 | 86.4% | 96.2% |
| England | 4 | 68.0% | 96.1% |
| Germany | 1 / 2 | 56.1% / 30.3% | 99.9% / 59.5% |
| Spain / Italy / France | 1 | 33.5% / 42.6% / 45.3% | 99.7% / 99.9% / 99.9% |
| Netherlands / Portugal / Turkey | 1 | 18.6% / 13.7% / 11.2% | 100% / 99.9% / 99.6% |
| Belgium / Greece | 1 | 5.2% / 11.5% | 98.4% / 93.5% |
| Scotland | 1 / 2 / 3–4 | 68.5% / 30.5% / ~8.5% | 99.0% / 46.2% / ~17.5% |

Overall: 49.8% before 2012-13 and 90.3% from 2012-13 on. This is why the models are fitted on 2012-13 onwards, with earlier seasons used only as a manager's previous record (England has good coverage throughout).

### Players and money (Transfermarkt export, top flights 2012-13 onwards)
- About 29,500 players with games; 175,165 transfers; 656,301 market valuations.
- Monthly squad snapshots for each club, July 2011 to June 2026 (60,813 club-months).
- Money is kept in three versions: nominal euros, real 2025 euros (Eurostat HICP), and "market" 2025 euros (an index of the football transfer market built from the same values).

## 2.3 How to check the data

You don't have to trust the pipeline; every fact can be traced back.

- **Match results.** Each match is stored with its source. Where two sources disagree on a score, both are kept in `match_scores_by_source`. Scores are cross-checked against three sources: engsoccerdata, the Soccerverse cache, and football-data.co.uk. Hand fixes live in `data/reference/score_corrections.csv`, each with a note on the evidence.
- **Manager appointments.** A manager's page in the app shows each appointment's source, its start and end dates, and how precise each date is: an exact day, a month, a year, "in charge by" a date, or "still in charge after" a date.
  - Appointments from Wikipedia carry the page title and **revision id**. Open `https://en.wikipedia.org/w/index.php?oldid=<revid>` to see the exact version the data was read from. Other languages use the same pattern on their own domain.
  - The revision ids are in `data/raw/wikipedia_managers/index.csv` (club lists and articles) and `data/processed/research/wiki_seasons_spells.csv` (season articles, column `pages`).
- **Per-match managers from 2012-13.** The Transfermarkt games file names the manager on each team sheet (`home_club_manager_name`, `away_club_manager_name`), so any 2012+ match can be checked line by line.
- **Hand decisions.** Every manual merge, spell fix or deletion is a row in a CSV in `data/reference/`, with its evidence written next to it. Nothing is edited in the database by hand.
- **Raw files.** The pipeline records a SHA-256 hash for every raw file it loads (`raw_files` table, `data/raw/MANIFEST.sha256`), so you can confirm you rebuilt from the same inputs.
