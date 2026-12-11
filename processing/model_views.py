"""Modelling layer (decision 7 Dec 2026): model on 2012-13 onwards; use earlier seasons only as background (a manager's record before a hire),
counted from reliable attributions only (verified / high / medium). Nothing is deleted: these are (materialised) views over the full database, rebuilt by this script.

team_match_results   one row per league team-match, all seasons: result, goals, points, division level, manager + reliability (team_match_manager)
model_team_matches   the same from 2012-07-01 on                                  <- training / evaluation window
manager_spells       (table; joint_games = games shared with a joint manager, who gets his own spell over them) runs of consecutive league matches by one manager at one club, from verified/high/medium matches; the run continues
                     across matches whose manager is unknown, breaks after a gap of 400+ days, and is not broken by a stand-in of <= 15 games (A ... A within 240 days)
                     (stand-in runs flagged interim_inside_spell). start_uncertain: the club's previous known match is 120+ days earlier (or none),
                     so the spell may have begun before our data shows it with first/last match, games and points
hire_prior_record    every spell (not a stand-in) that starts on/after 2012-07-01 + the manager's record BEFORE it: reliable games, ppg, win share, clubs, years
                     since his first match in charge, mean division level, and how many earlier games are uncertain (prior_unknown_games)
Run: python -m processing.model_views   (also in ingestion.run_all after processing.reliability)"""
import pathlib, sys
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
START = "2012-07-01"

VIEWS = {
"team_match_results": """
CREATE MATERIALIZED VIEW team_match_results AS
SELECT m.match_id, m.match_date, m.season_id, m.competition_id, k.historical_division_level AS division_level, s.club_id, s.opponent_id, s.home,
       s.gf AS goals_for, s.ga AS goals_against,
       CASE WHEN s.gf > s.ga THEN 'W' WHEN s.gf = s.ga THEN 'D' ELSE 'L' END AS result,
       CASE WHEN s.gf > s.ga THEN 3 WHEN s.gf = s.ga THEN 1 ELSE 0 END AS points,
       t.manager_id, t.co_manager_ids, COALESCE(t.reliability, 'unknown') AS reliability
FROM matches m JOIN competitions k USING (competition_id)
CROSS JOIN LATERAL (VALUES (m.home_team_id, m.away_team_id, TRUE, m.home_score, m.away_score),
                           (m.away_team_id, m.home_team_id, FALSE, m.away_score, m.home_score)) s(club_id, opponent_id, home, gf, ga)
LEFT JOIN team_match_manager t ON t.match_id = m.match_id AND t.club_id = s.club_id
WHERE k.competition_type = 'league' AND m.canonical_match_id IS NULL AND m.home_score IS NOT NULL AND m.away_score IS NOT NULL""",

"model_team_matches": f"""
CREATE VIEW model_team_matches AS SELECT * FROM team_match_results WHERE match_date >= DATE '{START}'""",

"manager_low_matches": """
CREATE MATERIALIZED VIEW manager_low_matches AS
SELECT DISTINCT mm.manager_id, mm.club_id, y.match_id, y.match_date FROM match_managers mm JOIN matches y USING (match_id) WHERE mm.attribution_confidence = 'LOW'""",

"hire_prior_record": f"""
CREATE MATERIALIZED VIEW hire_prior_record AS
SELECT h.spell_id, h.club_id, h.manager_id, h.first_match AS hire_first_match, h.last_match, h.games AS spell_games, h.ppg AS spell_ppg, h.division_level AS spell_division,
       h.start_uncertain, h.days_since_prev_known_match,
       p.prior_games, p.prior_ppg, p.prior_win_share, p.prior_clubs, p.prior_division_level,
       ROUND(((h.first_match - p.first_match_in_charge) / 365.25)::numeric, 1) AS years_since_first_match,
       u.prior_unknown_games
FROM manager_spells h
LEFT JOIN LATERAL (SELECT COUNT(*) AS prior_games, ROUND(AVG(points)::numeric, 3) AS prior_ppg, ROUND(AVG((result = 'W')::int)::numeric, 3) AS prior_win_share,
                          COUNT(DISTINCT club_id) AS prior_clubs, ROUND(AVG(division_level), 2) AS prior_division_level, MIN(match_date) AS first_match_in_charge
                   FROM team_match_results x WHERE (x.manager_id = h.manager_id OR h.manager_id = ANY(x.co_manager_ids)) AND x.match_date < h.first_match AND x.reliability IN ('verified', 'high', 'medium')) p ON TRUE
LEFT JOIN LATERAL (SELECT COUNT(*) AS prior_unknown_games FROM manager_low_matches y
                   WHERE y.manager_id = h.manager_id AND y.match_date < h.first_match) u ON TRUE
WHERE h.first_match >= DATE '{START}' AND NOT h.interim_inside_spell""",
}
ORDER = ["team_match_results", "model_team_matches", "manager_low_matches", "manager_spells", "hire_prior_record"]   # manager_spells: table built in pandas


MAX_INTERIM_GAMES, MAX_INTERIM_DAYS, MAX_GAP_DAYS = 15, 240, 400   # 240: a ban can start in the summer break


def spells_from(tm):
    """tm: reliable team-matches (club_id, manager_id, match_date, match_id, points, result, division_level, reliability), any order.
    Runs of one manager at one club; a run of <= MAX_INTERIM_GAMES by someone else between two runs of the same manager (illness, ban, a one-off
    stand-in; e.g. Conte's 2012 touchline ban) does not end his spell: the stand-in's run is kept but flagged interim_inside_spell. A gap of MAX_GAP_DAYS+ starts a new spell."""
    import pandas as pd
    out = []
    for club, g in tm.sort_values(["club_id", "match_date", "match_id"]).groupby("club_id", sort=False):
        runs = []
        for r in g.itertuples(index=False):
            if runs and runs[-1]["manager_id"] == r.manager_id and (r.match_date - runs[-1]["last"]).days <= MAX_GAP_DAYS:
                runs[-1]["rows"].append(r); runs[-1]["last"] = r.match_date
            else:
                runs.append(dict(manager_id=r.manager_id, rows=[r], first=r.match_date, last=r.match_date, prev_known=runs[-1]["last"] if runs else None))
        # glue A - short stand-in - A
        k = 1
        while k < len(runs):
            a = runs[k - 1]; n = 0; j = k
            while j < len(runs) and runs[j]["manager_id"] != a["manager_id"] and n + len(runs[j]["rows"]) <= MAX_INTERIM_GAMES:
                n += len(runs[j]["rows"]); j += 1
            if j < len(runs) and j > k and runs[j]["manager_id"] == a["manager_id"] and (runs[j]["first"] - a["last"]).days <= MAX_INTERIM_DAYS:
                b = runs.pop(j); a["rows"] += b["rows"]; a["last"] = b["last"]
                for x in runs[k:j]: x["interim"] = True
                k = j; continue
            k += 1
        for r in runs:
            d = pd.DataFrame(r["rows"])
            out.append(dict(club_id=club, manager_id=r["manager_id"], first_match=r["first"], last_match=r["last"], games=len(d), points=int(d.points.sum()),
                            ppg=round(d.points.mean(), 3), wins=int((d.result == "W").sum()), draws=int((d.result == "D").sum()), losses=int((d.result == "L").sum()),
                            division_level=round(d.division_level.mean(), 2) if d.division_level.notna().any() else None, any_verified=bool((d.reliability == "verified").any()),
                            interim_inside_spell=bool(r.get("interim", False)), joint_games=int(d.joint.sum()) if "joint" in d else 0,
                            days_since_prev_known_match=None if r["prev_known"] is None else (r["first"] - r["prev_known"]).days))
    s = pd.DataFrame(out)
    # the club's previous known match is long before this one (or there is none): the spell may really have started earlier
    s["start_uncertain"] = s.days_since_prev_known_match.isna() | (s.days_since_prev_known_match > 120)
    return s


def build_spells(c):
    import pandas as pd
    tm = pd.read_sql(text("""SELECT club_id, manager_id, co_manager_ids, match_date, match_id, points, result, division_level, reliability FROM team_match_results
                             WHERE reliability IN ('verified','high','medium')"""), c, parse_dates=["match_date"])
    tm["joint"] = tm.co_manager_ids.map(lambda v: v is not None and len(v) > 0)
    s = spells_from(tm.drop(columns="co_manager_ids"))
    # joint managers: the other person(s) get their own spell over the joint games
    co = tm[tm.joint].explode("co_manager_ids").drop(columns="manager_id").rename(columns={"co_manager_ids": "manager_id"})
    if len(co): s = pd.concat([s, spells_from(co.astype({"manager_id": int}))], ignore_index=True)
    c.execute(text("DROP TABLE IF EXISTS manager_spells CASCADE"))
    c.execute(text("""CREATE TABLE manager_spells (spell_id SERIAL PRIMARY KEY, club_id INT, manager_id INT, first_match DATE, last_match DATE, games INT, points INT,
        ppg NUMERIC, wins INT, draws INT, losses INT, division_level NUMERIC, any_verified BOOL, interim_inside_spell BOOL, days_since_prev_known_match INT, start_uncertain BOOL, joint_games INT)"""))
    rows = s.assign(first_match=s.first_match.dt.date, last_match=s.last_match.dt.date).astype(object).where(s.notna(), None).to_dict("records")
    c.execute(text("""INSERT INTO manager_spells (club_id, manager_id, first_match, last_match, games, points, ppg, wins, draws, losses, division_level, any_verified,
        interim_inside_spell, days_since_prev_known_match, start_uncertain, joint_games) VALUES (:club_id, :manager_id, :first_match, :last_match, :games, :points, :ppg, :wins, :draws,
        :losses, :division_level, :any_verified, :interim_inside_spell, :days_since_prev_known_match, :start_uncertain, :joint_games)"""), rows)
    c.execute(text("CREATE INDEX ON manager_spells (manager_id, first_match)"))


def main(eng=None):
    if eng is None:
        from database.connection import engine as eng
    with eng.begin() as c:
        for v in reversed(ORDER):
            kind = c.execute(text("SELECT relkind FROM pg_class WHERE relname=:v"), {"v": v}).scalar()
            if kind: c.execute(text(f"DROP {dict(m='MATERIALIZED VIEW', v='VIEW', r='TABLE').get(kind, 'VIEW')} IF EXISTS {v} CASCADE"))
        for v in ORDER:
            if v == "manager_spells": build_spells(c); print("  built manager_spells", flush=True); continue
            c.execute(text(VIEWS[v]))
            if v == "team_match_results":
                c.execute(text("CREATE INDEX ON team_match_results (manager_id, match_date)"))
                c.execute(text("CREATE INDEX ON team_match_results (club_id, match_date)"))
            if v == "manager_low_matches": c.execute(text("CREATE INDEX ON manager_low_matches (manager_id, match_date)"))
            print(f"  built {v}", flush=True)
        n = c.execute(text("SELECT reliability, COUNT(*) FROM model_team_matches GROUP BY 1 ORDER BY 2 DESC")).fetchall()
        print("model_team_matches (2012+):", dict(n))
        h = c.execute(text("SELECT COUNT(*), COUNT(*) FILTER (WHERE prior_games > 0), ROUND(AVG(prior_games)) FROM hire_prior_record")).fetchone()
        print(f"hires since 2012: {h[0]}  with an earlier record: {h[1]}  mean earlier reliable games: {h[2]}")


if __name__ == "__main__":
    main()
