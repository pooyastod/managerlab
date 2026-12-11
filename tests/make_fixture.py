"""Synthetic SQLite database with the production table/column names, for testing the dashboard without Postgres."""
import itertools, random, sqlite3, pathlib
def build(path):
    p = pathlib.Path(path); p.unlink(missing_ok=True); c = sqlite3.connect(p); r = random.Random(1)
    c.executescript("""
    CREATE TABLE data_sources(source_id INTEGER PRIMARY KEY, source_name TEXT, source_url TEXT, license TEXT, collection_date TEXT, reliability_notes TEXT);
    CREATE TABLE clubs(club_id INTEGER PRIMARY KEY, canonical_name TEXT, country TEXT, founded_year INT, wikidata_id TEXT);
    CREATE TABLE managers(manager_id INTEGER PRIMARY KEY, canonical_name TEXT, full_name TEXT, date_of_birth TEXT, nationality TEXT, wikidata_id TEXT, external_ids TEXT);
    CREATE TABLE competitions(competition_id INTEGER PRIMARY KEY, competition_name TEXT, country TEXT, competition_type TEXT, historical_division_level INT);
    CREATE TABLE seasons(season_id INTEGER PRIMARY KEY, season_name TEXT, start_year INT, end_year INT);
    CREATE TABLE matches(match_id INTEGER PRIMARY KEY, match_date TEXT, competition_id INT, season_id INT, home_team_id INT, away_team_id INT, home_score INT, away_score INT, source_id INT, canonical_match_id INT, round TEXT, match_status TEXT);
    CREATE TABLE standings(competition_id INT, season_id INT, club_id INT, position INT, played INT, wins INT, draws INT, losses INT, goals_for INT, goals_against INT, points INT, source_id INT);
    CREATE TABLE team_seasons(team_season_id INTEGER PRIMARY KEY, club_id INT, competition_id INT, season_id INT, division_level INT, final_position INT, promoted INT, relegated INT, UNIQUE(club_id, competition_id, season_id));
    CREATE TABLE manager_appointments(appointment_id INTEGER PRIMARY KEY, manager_id INT, club_id INT, start_date TEXT, end_date TEXT, start_precision TEXT, end_precision TEXT, role TEXT, source_id INT, confidence_level TEXT);
    CREATE TABLE match_managers(match_id INT, club_id INT, manager_id INT, appointment_id INT, attribution_confidence TEXT, attribution_source INT, attribution_method TEXT);
    CREATE TABLE trophies(trophy_id INTEGER PRIMARY KEY, manager_id INT, club_id INT, competition_id INT, season_id INT, achievement TEXT, source_id INT);
    CREATE TABLE match_scores_by_source(match_id INT, source_id INT, home_score INT, away_score INT, PRIMARY KEY(match_id, source_id));
    INSERT INTO data_sources VALUES (1,'engsoccerdata','u','GPL','2026-01-01','n'),(2,'wikidata','u','CC0','2026-01-01','n');
    INSERT INTO competitions VALUES (1,'England league, tier 1','England','league',1),(2,'England league, tier 2','England','league',2),(3,'Italy league, tier 1','Italy','league',1),(4,'FA Cup','England','domestic_cup',NULL),(5,'UEFA Champions League',NULL,'continental',NULL);
    INSERT INTO managers VALUES (1,'Alex Test',NULL,NULL,NULL,'Q1','{"pkey":"Q1"}'),(2,'Bob Sample',NULL,NULL,NULL,NULL,'{"pkey":"lma:bob"}'),(3,'Cy Example',NULL,NULL,NULL,NULL,'{"pkey":"lma:cy"}'),(4,'Dee Assistant',NULL,NULL,NULL,NULL,'{"pkey":"Q4"}');
    CREATE TABLE manager_aliases(alias_id INTEGER PRIMARY KEY AUTOINCREMENT, manager_id INT, alias TEXT, source_id INT, match_method TEXT, review_status TEXT);
    CREATE TABLE manual_decisions(decision_id INTEGER PRIMARY KEY AUTOINCREMENT, club_id INT, manager_key TEXT, manager_id INT, span_start TEXT, span_end TEXT, action TEXT, action_date TEXT, pair_key TEXT, before_json TEXT, note TEXT, decided_at TEXT);
    """)
    for i, n in enumerate("Aston Borough Carlton Dunmore Everly Fenwick Gresham Holt".split(), 1): c.execute("INSERT INTO clubs VALUES (?,?,?,?,?)", (i, n, "England", None, None))
    for i, n in enumerate(["Roma Test", "Milano Test"], 9): c.execute("INSERT INTO clubs VALUES (?,?,?,?,?)", (i, n, "Italy", None, None))
    mid = 0; pool = {1: [1, 2, 3, 4, 5, 6], 2: [7, 8]}
    for si, y in enumerate(range(2000, 2005), 1):
        c.execute("INSERT INTO seasons VALUES (?,?,?,?)", (si, f"{y}-{y+1}", y, y + 1))
        for comp, clubs in ((1, pool[1]), (3, [9, 10])):
            for h, a in itertools.permutations(clubs, 2):
                mid += 1; c.execute("INSERT INTO matches(match_id,match_date,competition_id,season_id,home_team_id,away_team_id,home_score,away_score,source_id) VALUES (?,?,?,?,?,?,?,?,?)", (mid, f"{y}-{r.randint(8,12):02d}-{r.randint(1,28):02d}", comp, si, h, a, r.randint(0, 4), r.randint(0, 3), 1))
                if comp == 1:
                    for club in (h, a):
                        mgr = 1 if club == 1 else (2 if club == 2 and y <= 2002 else (3 if club == 2 else None))
                        if mgr is None or r.random() < 0.08: continue          # unassigned
                        conf = r.choice(["VERIFIED"] * 2 + ["HIGH"] * 4 + ["MEDIUM"] * 2 + ["LOW"]); meth = "overlap_conflict" if conf == "LOW" else "date_window"
                        c.execute("INSERT INTO match_managers VALUES (?,?,?,?,?,?,?)", (mid, club, mgr, 1, conf, 2, meth))
        for h, a in itertools.permutations(pool[2], 2):
            mid += 1; c.execute("INSERT INTO matches(match_id,match_date,competition_id,season_id,home_team_id,away_team_id,home_score,away_score,source_id) VALUES (?,?,?,?,?,?,?,?,?)", (mid, f"{y}-09-01", 2, si, h, a, 1, 1, 1))
    for si, y in enumerate(range(2000, 2005), 1):
        for k, (rd, comp, opp) in enumerate([("Round 3", 4, 2), ("Round 4", 4, 3), ("Quarter-finals", 4, 4), ("Group, Matchday 1", 5, 9)]):
            mid += 1; c.execute("INSERT INTO matches(match_id,match_date,competition_id,season_id,home_team_id,away_team_id,home_score,away_score,source_id,round,match_status) VALUES (?,?,?,?,?,?,?,?,?,?,?)", (mid, f"{y+1}-0{k+1}-10", comp, si, 1, opp, 2, 1, 1, rd, "FT"))
            c.execute("INSERT INTO match_managers VALUES (?,?,?,?,?,?,?)", (mid, 1, 1, 1, "HIGH", 2, "date_window"))
    c.executescript("""INSERT INTO manager_appointments VALUES (1,1,1,'1999-07-01',NULL,'month','unknown','permanent',2,'HIGH'),(2,2,2,'2000-01-01','2002-12-31','day','day','permanent',2,'MEDIUM'),(3,3,2,'2003-01-01',NULL,'day','unknown','permanent',2,'LOW');""")
    c.executescript("""INSERT INTO manager_appointments VALUES (10,4,1,'2001-01-01',NULL,'day','unknown','coach_unverified',2,'MEDIUM');""")   # overlaps manager 1 at club 1 -> a conflict
    c.executescript("""INSERT INTO trophies VALUES (1,1,1,1,1,'League champion (derived from results)',2);
        INSERT INTO match_scores_by_source SELECT match_id, 1, home_score, away_score FROM matches WHERE match_id<=5;
        INSERT INTO match_scores_by_source SELECT match_id, 2, home_score + (match_id=3), away_score FROM matches WHERE match_id<=5;""")
    c.commit(); c.close()
