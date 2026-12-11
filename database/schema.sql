-- Proposed PostgreSQL schema (Phase 1 draft). Changes vs. brief are marked  -- [CHG] with reasoning.
CREATE TABLE data_sources (
  source_id SERIAL PRIMARY KEY, source_name TEXT UNIQUE NOT NULL, source_url TEXT,
  license TEXT, collection_date DATE, snapshot_ref TEXT,          -- [CHG] git commit / file hash for reproducibility
  reliability_notes TEXT);

CREATE TABLE raw_files (                                          -- [CHG] raw layer kept separate from processed data
  raw_file_id SERIAL PRIMARY KEY, source_id INT REFERENCES data_sources, path TEXT, sha256 TEXT UNIQUE, fetched_at TIMESTAMPTZ);

CREATE TABLE clubs (club_id SERIAL PRIMARY KEY, canonical_name TEXT NOT NULL, country TEXT, founded_year INT,
  wikidata_id TEXT UNIQUE, external_ids JSONB DEFAULT '{}');
CREATE TABLE club_aliases (alias_id SERIAL PRIMARY KEY, club_id INT REFERENCES clubs, alias TEXT NOT NULL, source_id INT REFERENCES data_sources,
  valid_from DATE, valid_to DATE, match_method TEXT, review_status TEXT DEFAULT 'auto',  -- auto|manual_ok|pending|rejected
  UNIQUE(alias, source_id));                                       -- [CHG] alias table required by brief §6; validity range for renamed clubs

CREATE TABLE managers (manager_id SERIAL PRIMARY KEY, canonical_name TEXT NOT NULL, full_name TEXT, date_of_birth DATE,
  dob_precision TEXT, nationality TEXT, wikidata_id TEXT UNIQUE, external_ids JSONB DEFAULT '{}');
CREATE TABLE manager_aliases (alias_id SERIAL PRIMARY KEY, manager_id INT REFERENCES managers, alias TEXT NOT NULL, source_id INT REFERENCES data_sources,
  match_method TEXT, review_status TEXT DEFAULT 'auto', UNIQUE(alias, source_id));
CREATE TABLE resolution_candidates (                              -- [CHG] manual review queue; ambiguous matches are never auto-merged
  candidate_id SERIAL PRIMARY KEY, entity_type TEXT, left_ref TEXT, right_id INT, score NUMERIC, status TEXT DEFAULT 'pending');

CREATE TABLE manager_appointments (
  appointment_id SERIAL PRIMARY KEY, manager_id INT NOT NULL REFERENCES managers, club_id INT NOT NULL REFERENCES clubs,
  start_date DATE, start_precision TEXT,  end_date DATE, end_precision TEXT,   -- [CHG] precision: day|month|year|unknown (historic dates are fuzzy)
  role TEXT CHECK (role IN ('permanent','interim','caretaker','unknown','coach_unverified','assistant')),  -- [CHG] coach_unverified: Wikidata staff-coach spells not confirmed as head coach
  source_id INT REFERENCES data_sources, source_record TEXT,
  confidence_level TEXT CHECK (confidence_level IN ('VERIFIED','HIGH','MEDIUM','LOW','UNKNOWN')),
  conflict_flag BOOLEAN DEFAULT FALSE,
  UNIQUE(manager_id, club_id, start_date, source_id));

CREATE TABLE competitions (competition_id SERIAL PRIMARY KEY, competition_name TEXT NOT NULL, country TEXT,
  competition_type TEXT CHECK (competition_type IN ('league','domestic_cup','league_cup','continental','international','friendly','playoff','super_cup')),
  historical_division_level INT, valid_from_year INT, valid_to_year INT,
  successor_id INT REFERENCES competitions, points_for_win SMALLINT DEFAULT 2);  -- [CHG] lineage (First Division -> Premier League) + historic points system
CREATE TABLE seasons (season_id SERIAL PRIMARY KEY, season_name TEXT UNIQUE, start_year INT, end_year INT);
CREATE TABLE team_seasons (team_season_id SERIAL PRIMARY KEY, club_id INT REFERENCES clubs, competition_id INT REFERENCES competitions,
  season_id INT REFERENCES seasons, division_level INT, final_position INT, promoted BOOLEAN, relegated BOOLEAN, UNIQUE(club_id, competition_id, season_id));

CREATE TABLE matches (
  match_id BIGSERIAL PRIMARY KEY, match_date DATE, date_precision TEXT DEFAULT 'day',
  competition_id INT REFERENCES competitions, season_id INT REFERENCES seasons, round TEXT,
  home_team_id INT REFERENCES clubs, away_team_id INT REFERENCES clubs, home_score INT, away_score INT,
  ht_home INT, ht_away INT, match_status TEXT, source_id INT REFERENCES data_sources, source_key TEXT,
  canonical_match_id BIGINT REFERENCES matches,                    -- [CHG] duplicate pointer: same match from several sources, never deleted
  UNIQUE(source_id, source_key));
CREATE TABLE match_scores_by_source (                              -- [CHG] keep disagreeing scores instead of picking silently
  match_id BIGINT REFERENCES matches, source_id INT REFERENCES data_sources, home_score INT, away_score INT, PRIMARY KEY(match_id, source_id));

CREATE TABLE match_managers (
  match_id BIGINT REFERENCES matches, club_id INT REFERENCES clubs, manager_id INT REFERENCES managers,  -- NULL manager_id = unassigned (kept)
  appointment_id INT REFERENCES manager_appointments,
  attribution_confidence TEXT CHECK (attribution_confidence IN ('VERIFIED','HIGH','MEDIUM','LOW','UNKNOWN')),
  attribution_source INT REFERENCES data_sources, attribution_method TEXT,
  PRIMARY KEY(match_id, club_id, manager_id));                     -- [CHG] manager_id in PK so two managers can share a match record if conflicted
CREATE TABLE manager_season_claims (                                -- [CHG] season-level only attribution, without pretending match-level precision
  claim_id SERIAL PRIMARY KEY, manager_id INT REFERENCES managers, club_id INT REFERENCES clubs, season_id INT REFERENCES seasons,
  source_id INT REFERENCES data_sources, confidence_level TEXT);

CREATE TABLE standings (competition_id INT, season_id INT, club_id INT, position INT, played INT, wins INT, draws INT, losses INT,
  goals_for INT, goals_against INT, points INT, source_id INT REFERENCES data_sources, PRIMARY KEY(competition_id, season_id, club_id));
CREATE TABLE trophies (trophy_id SERIAL PRIMARY KEY, manager_id INT REFERENCES managers, club_id INT REFERENCES clubs,
  competition_id INT REFERENCES competitions, season_id INT REFERENCES seasons, achievement TEXT, source_id INT REFERENCES data_sources);

CREATE TABLE ingestion_log (log_id BIGSERIAL PRIMARY KEY, source_id INT, raw_file_id INT, level TEXT, message TEXT, record_ref TEXT, ts TIMESTAMPTZ DEFAULT now());
CREATE INDEX ON matches(match_date); CREATE INDEX ON matches(home_team_id); CREATE INDEX ON matches(away_team_id);
CREATE INDEX ON manager_appointments(club_id, start_date, end_date);

-- Manual corrections made in the dashboard ("Data Corrections"). Re-applied by the manager loader on every run, so they survive re-ingestion.
CREATE TABLE IF NOT EXISTS manual_decisions (
  decision_id SERIAL PRIMARY KEY, club_id INT, manager_key TEXT, manager_id INT, span_start DATE, span_end DATE,
  action TEXT CHECK (action IN ('assistant','head_coach','keep_both','start_on','end_on','merge')), action_date DATE,
  pair_key TEXT, before_json TEXT, note TEXT, decided_at TIMESTAMP DEFAULT now());

-- indexes that keep deletes of matches / clubs fast (foreign-key checks)
CREATE INDEX IF NOT EXISTS matches_canonical_match_id_idx ON matches(canonical_match_id);
CREATE INDEX IF NOT EXISTS match_scores_by_source_match_id_idx ON match_scores_by_source(match_id);
CREATE INDEX IF NOT EXISTS match_managers_club_id_idx ON match_managers(club_id);
CREATE INDEX IF NOT EXISTS club_aliases_club_id_idx ON club_aliases(club_id);

-- pre-match betting odds per league match (football-data.co.uk; see ingestion/odds_loader.py)
CREATE TABLE IF NOT EXISTS match_odds (
  match_id BIGINT PRIMARY KEY REFERENCES matches, source_id INT REFERENCES data_sources, odds_from TEXT,
  home_odds REAL, draw_odds REAL, away_odds REAL, p_home REAL, p_draw REAL, p_away REAL,
  closing_from TEXT, close_home REAL, close_draw REAL, close_away REAL, pc_home REAL, pc_draw REAL, pc_away REAL);
