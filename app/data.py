"""Data access for the dashboard. Portable SQL (PostgreSQL in production, SQLite in tests)."""
import os
import pandas as pd
import streamlit as st
from sqlalchemy import create_engine, text

@st.cache_resource
def engine():
    return create_engine(os.getenv("DATABASE_URL", "postgresql+psycopg://fm:fm@localhost:5432/fm"))

def q(sql: str, **params) -> pd.DataFrame:
    with engine().connect() as c:
        return pd.read_sql(text(sql), c, params=params)

_MSEL = """SELECT m.match_id, m.match_date AS date, s.start_year AS season, k.historical_division_level AS tier, k.country, k.competition_name AS competition, k.competition_type AS ctype, k.competition_id AS comp_id,
                    m.home_team_id AS home_id, m.away_team_id AS away_id, h.canonical_name AS home, a.canonical_name AS away,
                    m.home_score AS hs, m.away_score AS as_, m.source_id{extra}
             FROM matches m JOIN competitions k USING(competition_id) JOIN seasons s USING(season_id)
             JOIN clubs h ON h.club_id=m.home_team_id JOIN clubs a ON a.club_id=m.away_team_id WHERE k.competition_type {op} 'league'"""

@st.cache_data(ttl=600, show_spinner="Loading matches...")
def matches() -> pd.DataFrame:
    """League matches only: every existing league statistic is computed from these, so adding cups never changes them."""
    d = q(_MSEL.format(extra="", op="="))
    d["date"] = pd.to_datetime(d["date"]); return d

@st.cache_data(ttl=600, show_spinner="Loading cup matches...")
def cup_matches() -> pd.DataFrame:
    """Domestic cups, league cups and European competitions (only the seasons the sources have)."""
    d = q(_MSEL.format(extra=", m.round, m.match_status", op="<>"))
    d["date"] = pd.to_datetime(d["date"]); return d

@st.cache_data(ttl=600, show_spinner="Loading attributions...")
def attributions() -> pd.DataFrame:
    return q("""SELECT mm.match_id, mm.club_id, mm.manager_id, g.canonical_name AS manager, mm.attribution_confidence AS confidence,
                       mm.attribution_method AS method, mm.attribution_source AS attr_source
                FROM match_managers mm JOIN managers g USING(manager_id)""")

@st.cache_data(ttl=600)
def appointments() -> pd.DataFrame:
    """One consolidated spell per manager/club (overlapping records from different sources merged; see analytics/appointments.py)."""
    from analytics.appointments import consolidate
    return consolidate(appointments_raw())

@st.cache_data(ttl=600)
def appointments_raw() -> pd.DataFrame:
    d = q("""SELECT a.appointment_id, a.manager_id, g.canonical_name AS manager, a.club_id, c.canonical_name AS club, a.start_date, a.end_date,
                    a.start_precision, a.end_precision, a.role, a.confidence_level AS confidence, ds.source_name AS source, g.external_ids
             FROM manager_appointments a JOIN managers g USING(manager_id) JOIN clubs c USING(club_id) JOIN data_sources ds USING(source_id)""")
    for c in ("start_date", "end_date"): d[c] = pd.to_datetime(d[c])
    from processing.decisions import key_of
    d["key"] = [key_of(e, m) for e, m in zip(d.pop("external_ids"), d.manager_id)]
    return d

def _with_images(d: pd.DataFrame) -> pd.DataFrame:
    """image / image_page (Wikimedia Commons links stored in external_ids by ingestion.wikidata_images); None where unknown"""
    import json
    def get(e, k):
        if isinstance(e, str):
            try: e = json.loads(e)
            except Exception: return None
        return (e or {}).get(k) if isinstance(e, dict) else None
    ext = d.pop("external_ids") if "external_ids" in d else pd.Series([None] * len(d), index=d.index)
    d["image"] = [get(e, "image") for e in ext]; d["image_page"] = [get(e, "image_page") for e in ext]
    return d

@st.cache_data(ttl=600)
def managers() -> pd.DataFrame:
    return _with_images(q("SELECT manager_id, canonical_name, full_name, date_of_birth, nationality, wikidata_id, external_ids FROM managers"))
@st.cache_data(ttl=600)
def clubs() -> pd.DataFrame:
    try: d = q("SELECT club_id, canonical_name, country, founded_year, wikidata_id, external_ids FROM clubs")
    except Exception: d = q("SELECT club_id, canonical_name, country, founded_year, wikidata_id FROM clubs")   # schemas without clubs.external_ids
    return _with_images(d)
@st.cache_data(ttl=600)
def sources() -> pd.DataFrame: return q("SELECT source_id, source_name, source_url, license, reliability_notes FROM data_sources")
@st.cache_data(ttl=600)
def n_competitions() -> int: return int(q("SELECT count(*) AS n FROM competitions").n[0])

@st.cache_data(ttl=600)
def team_matches() -> pd.DataFrame:
    """One row per attributed (team, match): joins results with manager attribution."""
    m, a = matches(), attributions()
    home = m.assign(club_id=m.home_id, gf=m.hs, ga=m.as_, is_home=True, club=m.home, opponent=m.away)
    away = m.assign(club_id=m.away_id, gf=m.as_, ga=m.hs, is_home=False, club=m.away, opponent=m.home)
    t = pd.concat([home, away], ignore_index=True)[["match_id", "date", "season", "tier", "country", "competition", "club_id", "club", "opponent", "gf", "ga", "is_home", "source_id"]]
    return t.merge(a, on=["match_id", "club_id"], how="left")

@st.cache_data(ttl=600, show_spinner="Loading cup team-matches...")
def cup_team_matches() -> pd.DataFrame:
    """Like team_matches() but for cups / European competitions."""
    m, a = cup_matches(), attributions()
    if m.empty: return m.assign(club_id=[], club=[], opponent=[], gf=[], ga=[], is_home=[])
    home = m.assign(club_id=m.home_id, gf=m.hs, ga=m.as_, is_home=True, club=m.home, opponent=m.away)
    away = m.assign(club_id=m.away_id, gf=m.as_, ga=m.hs, is_home=False, club=m.away, opponent=m.home)
    t = pd.concat([home, away], ignore_index=True)[["match_id", "date", "season", "country", "competition", "comp_id", "ctype", "round", "match_status", "club_id", "club", "opponent", "gf", "ga", "is_home", "source_id"]]
    return t.merge(a, on=["match_id", "club_id"], how="left")

@st.cache_data(ttl=600)
def odds() -> pd.DataFrame:
    """Pre-match outcome probabilities (bookmaker margin removed) per match; empty if the odds were never loaded."""
    try: return q("SELECT match_id, p_home, p_draw, p_away FROM match_odds")
    except Exception: return pd.DataFrame(columns=["match_id", "p_home", "p_draw", "p_away"])

@st.cache_data(ttl=600)
def trophies() -> pd.DataFrame:
    """Derived league-champion records (computed from results; see ingestion/derive_standings.py)."""
    return q("""SELECT t.trophy_id, t.competition_id AS comp_id, k.historical_division_level AS tier, t.manager_id, g.canonical_name AS manager, t.club_id, c.canonical_name AS club, s.start_year AS season, k.country, k.competition_name AS competition, k.competition_type AS ctype, t.achievement, ds.source_name AS source
                FROM trophies t JOIN clubs c USING(club_id) JOIN seasons s USING(season_id) JOIN competitions k USING(competition_id)
                JOIN data_sources ds ON ds.source_id=t.source_id LEFT JOIN managers g ON g.manager_id=t.manager_id""")

@st.cache_data(ttl=600, show_spinner="Loading league finishes...")
def finishes() -> pd.DataFrame:
    """Derived final league tables (one row per club per season). See ingestion/derive_standings.py for the method and its limits."""
    d = q("""SELECT k.country, k.historical_division_level AS tier, s.start_year AS season, s.season_name, st.competition_id, st.club_id, c.canonical_name AS club,
                    st.position, st.played, st.wins, st.draws, st.losses, st.goals_for, st.goals_against, st.points, ts.promoted, ts.relegated
             FROM standings st JOIN competitions k USING(competition_id) JOIN seasons s USING(season_id) JOIN clubs c USING(club_id)
             LEFT JOIN team_seasons ts ON ts.club_id=st.club_id AND ts.competition_id=st.competition_id AND ts.season_id=st.season_id""")
    if d.empty: return d
    d["goal_diff"] = d.goals_for - d.goals_against
    d["n_clubs"] = d.groupby(["competition_id", "season"]).club_id.transform("size")
    d["tie_unresolved"] = d.duplicated(["competition_id", "season", "points", "goal_diff", "goals_for"], keep=False)
    # Rank in the whole league pyramid of that country and season: clubs in all higher divisions + position here.
    # Only when every higher division has a derived table that season (otherwise NaN: never estimated).
    size = d.groupby(["country", "season", "tier"]).n_clubs.first()
    def _rank(r):
        up = [t for t in range(1, int(r.tier))]
        try: return float(sum(size[(r.country, r.season, t)] for t in up) + r.position)
        except KeyError: return float("nan")
    d["pyramid_rank"] = [_rank(r) for r in d[["country", "season", "tier", "position"]].itertuples()]
    return d.sort_values(["country", "tier", "season", "position"]).reset_index(drop=True)

@st.cache_data(ttl=600)
def score_checks() -> pd.DataFrame:
    """Matches whose score exists in two sources: whether they agree."""
    d = q("""SELECT s.match_id, s.source_id, s.home_score AS hs, s.away_score AS as_ FROM match_scores_by_source s""")
    if d.empty: return d.assign(agree=[])
    g = d.groupby("match_id").agg(n=("source_id", "nunique"), hs=("hs", "nunique"), aw=("as_", "nunique")).reset_index()
    g["agree"] = (g.hs == 1) & (g.aw == 1); return g[g.n >= 2]

@st.cache_data(ttl=600)
def conflicts() -> pd.DataFrame:
    """Overlapping spells of different managers at one club (assistants already excluded), most overlap first."""
    from analytics.appointments import consolidate
    from analytics.conflicts import find_conflicts
    raw = appointments_raw(); sp = consolidate(raw[raw.role != "assistant"])
    c = find_conflicts(sp)
    if not len(c): return c.assign(n_matches=[])
    M = matches(); tm = pd.concat([M[["home_id", "date"]].rename(columns={"home_id": "club_id"}), M[["away_id", "date"]].rename(columns={"away_id": "club_id"})])
    dates = {k: g.date.sort_values().values for k, g in tm.groupby("club_id")}
    c["n_matches"] = [int(len(dates[r.club_id]) and (dates[r.club_id].searchsorted(r.overlap_end.to_datetime64(), "right") - dates[r.club_id].searchsorted(r.overlap_start.to_datetime64(), "left"))) if r.club_id in dates else 0 for r in c.itertuples()]
    return c.sort_values(["n_matches", "overlap_days"], ascending=False).reset_index(drop=True)

def decisions() -> pd.DataFrame:
    try: return q("SELECT decision_id, club_id, manager_key, action, action_date, pair_key, note, decided_at FROM manual_decisions ORDER BY decision_id DESC")
    except Exception: return pd.DataFrame(columns=["decision_id", "club_id", "manager_key", "action", "action_date", "pair_key", "note", "decided_at"])
