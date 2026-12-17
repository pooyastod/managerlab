# Third-party data: credits and terms

This repository contains code, documentation, hand-made reference files (`data/reference/`) and aggregate research results (model coefficients and validation tables in `research/tier_translation/out/`). **It contains no third-party datasets.** Anyone who runs the pipeline downloads the sources below and must follow their terms. Full details: [docs/02_data.md](docs/02_data.md).

| Source | Credit | Terms |
|---|---|---|
| engsoccerdata | James P. Curley (2016). *engsoccerdata: English Soccer Data 1871-2016.* https://github.com/jalapic/engsoccerdata | Free for non-commercial use (README); the R package is GPL (≥ 2) |
| OpenFootball | openfootball contributors, https://github.com/openfootball | Public domain |
| Soccerverse cache | footballcsv, https://github.com/footballcsv/cache.soccerverse (CC0-1.0), a cache of David Schoch's football-data, https://github.com/schochastics/football-data | Upstream: Open Data Commons Attribution License 1.0 |
| Transfermarkt datasets | David Cariboo, https://github.com/dcaribou/transfermarkt-datasets; Kaggle "player-scores". Data from transfermarkt.com | Repository labelled CC0-1.0; the underlying data is Transfermarkt's. Not redistributed |
| football-data.co.uk | https://www.football-data.co.uk | For private individuals only, for league match prediction only; not for commercial or data-training products using bots, scrapers or AI. Not redistributed |
| Wikidata | Wikidata contributors, https://www.wikidata.org | CC0 |
| Wikipedia | Wikipedia contributors (en, de, es, fr, it, nl, pt, el, tr). Page titles and revision ids are stored by the pipeline | CC BY-SA 4.0. Anything built from these pages and published must be credited and shared under CC BY-SA 4.0 |
| Wikimedia Commons | Photo authors, as named on each file page (linked from the app) | Per-file licence. The app links to files; it does not copy them |
| Eurostat | HICP, euro area, all items, index 2025 = 100 (`prc_hicp_minr`) | Free reuse with acknowledgement. Only the July value of each year is used |

The League Managers Association table that circulates on GitHub was used during development. It is not used, included or needed now.

## The Hugging Face Space

- **Hiring simulator:** precomputed model output only (`space/data/rankings.parquet`, `scenarios.parquet`). No match data. Every input built from Transfermarkt data and from betting odds is left out.
- **Hot seat:** at run time the Space reads the current season's league articles and their "… table" templates from English Wikipedia through the Wikipedia API. That means results and the managers named in each article's Personnel table, with every revision used linked by its id. The tables it shows are derived from those pages and are shared under **CC BY-SA 4.0**, with credit to the Wikipedia contributors. Its frozen inputs (`space/data/live_base.json`) are aggregates from the project: pre-season strengths, managers' records and tenure as totals, and the sacking model. They contain no match rows.
