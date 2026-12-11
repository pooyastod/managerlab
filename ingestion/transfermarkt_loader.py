"""Transfermarkt datasets (dcaribou/transfermarkt-datasets, CC0-labelled, MANUAL download -> data/raw/transfermarkt/{games,clubs,competitions}.csv).
For every top-flight league game (2012-13 onwards) the file names the manager of each side. We use that as the primary evidence:
  * games are matched to our matches by (date, home club, away club); club names are learned from the data itself (same date + same score,
    unique candidate, >=90% of >=5 votes) - never by fuzzy name guessing;
  * managers are matched to existing managers by normalized name only when that manager also has an appointment at the same club within
    +-1 year, otherwise a new manager is created (key tm:<name>);
  * attributions are stored as VERIFIED (method source_match_record), overriding date-window inference for those matches;
  * appointments are DERIVED from consecutive runs of matches (start/end = first/last observed league match, NOT contract dates).
Idempotent. Run after manager_appointments_loader:  python -m ingestion.transfermarkt_loader"""
import pathlib, sys, json
import pandas as pd
from collections import Counter, defaultdict
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from database.connection import engine
from processing.normalize_clubs import norm
from analytics.names import person_key

RAW = ROOT / "data/raw/transfermarkt"
LEAGUES = {"GB1": "England", "ES1": "Spain", "FR1": "France", "IT1": "Italy", "L1": "Germany", "NL1": "Netherlands", "BE1": "Belgium",
           "PO1": "Portugal", "SC1": "Scotland", "GR1": "Greece", "TR1": "Turkey"}
SRC = ("transfermarkt_games", "https://github.com/dcaribou/transfermarkt-datasets", "CC0 (as labelled by the dataset); underlying data from Transfermarkt. Manually downloaded. "
       "Manager name per match, top flights of 11 countries, 2012-13 onwards.")

def main():
    if not (RAW / "games.csv").exists(): print("data/raw/transfermarkt/games.csv not found - skipping (manual download)"); return
    g = pd.read_csv(RAW / "games.csv", parse_dates=["date"])
    g = g[g.competition_id.isin(LEAGUES) & g.competition_type.eq("domestic_league")].copy()
    g["country"] = g.competition_id.map(LEAGUES)
    with engine.begin() as c:
        c.execute(text("INSERT INTO data_sources(source_name,source_url,license,collection_date,reliability_notes) SELECT :n,:u,'CC0 (labelled)',CURRENT_DATE,:r WHERE NOT EXISTS (SELECT 1 FROM data_sources WHERE source_name=:n)"),
                  {"n": SRC[0], "u": SRC[1], "r": SRC[2]})
        sid = c.execute(text("SELECT source_id FROM data_sources WHERE source_name=:n"), {"n": SRC[0]}).scalar_one()
        m = pd.read_sql(text("""SELECT m.match_id, m.match_date d, k.country, m.home_team_id h, m.away_team_id a, m.home_score hs, m.away_score aws
                                FROM matches m JOIN competitions k USING(competition_id) WHERE k.historical_division_level=1 AND k.competition_type='league' AND m.match_date>='2012-07-01'"""), c, parse_dates=["d"])
        # 1) learn club names (TM name -> club_id) from unique same-day same-score pairings
        idx = defaultdict(list)
        for r in m.itertuples(): idx[(r.country, r.d, r.hs, r.aws)].append(r)
        votes = defaultdict(Counter)
        for r in g.itertuples():
            cand = idx.get((r.country, r.date, r.home_club_goals, r.away_club_goals), [])
            if len(cand) == 1:
                votes[(r.country, r.home_club_name)][cand[0].h] += 1; votes[(r.country, r.away_club_name)][cand[0].a] += 1
        cmap = {}      # (country, TM name) -> set of club_ids (a club can exist under two names/ids in engsoccerdata, e.g. Heracles / Heracles Almelo)
        for k, v in votes.items():
            good = {cid for cid, n in v.items() if n >= 5}
            if good and sum(v[i] for i in good) / sum(v.values()) >= 0.9: cmap[k] = good
        # 2) match games
        byteams = defaultdict(list)
        for r in m.itertuples(): byteams[(r.h, r.a)].append(r)
        rows, unmatched = [], 0
        for r in g.itertuples():
            hs_, as_ = cmap.get((r.country, r.home_club_name)), cmap.get((r.country, r.away_club_name))
            if not hs_ or not as_: unmatched += 1; continue
            hit = [x for h_ in hs_ for a_ in as_ for x in byteams.get((h_, a_), []) if abs((x.d - r.date).days) <= 1 and x.hs == r.home_club_goals and x.aws == r.away_club_goals]
            h, a = (hit[0].h, hit[0].a) if len(hit) == 1 else (None, None)
            if len(hit) != 1: unmatched += 1; continue
            for club, mgr in ((h, r.home_club_manager_name), (a, r.away_club_manager_name)):
                if isinstance(mgr, str) and mgr.strip(): rows.append((int(hit[0].match_id), club, mgr.strip(), hit[0].d))
        A = pd.DataFrame(rows, columns=["match_id", "club_id", "name", "d"])
        print(f"TM league games {len(g)}, unmatched/ambiguous {unmatched}, team-matches with a named manager {len(A)}, clubs mapped {len(cmap)}")
        # 3) managers  (clean this source's earlier appointments first; manager rows are kept so manual decisions keep pointing at them)
        c.execute(text("DELETE FROM match_managers WHERE attribution_source=:s"), {"s": sid})
        c.execute(text("DELETE FROM manager_appointments WHERE source_id=:s"), {"s": sid})
        ex = pd.read_sql(text("SELECT manager_id, canonical_name n FROM managers UNION SELECT manager_id, alias FROM manager_aliases"), c)
        by_name = defaultdict(set)
        for r in ex.itertuples(): by_name[person_key(r.n)].add(int(r.manager_id))
        ap = pd.read_sql(text("SELECT manager_id, club_id, start_date s, end_date e FROM manager_appointments"), c, parse_dates=["s", "e"])
        apx = defaultdict(list)
        for r in ap.itertuples(): apx[(int(r.manager_id), int(r.club_id))].append((r.s, r.e))
        tm_keys = {r.k: r.manager_id for r in c.execute(text("SELECT external_ids->>'pkey' k, manager_id FROM managers WHERE external_ids->>'pkey' LIKE 'tm:%'"))}
        def pick(name, club, d0, d1):
            cands = by_name.get(person_key(name), set())
            for mid in cands:
                if any((s is None or pd.isna(s) or s <= d1 + pd.Timedelta(days=365)) and (e is None or pd.isna(e) or e >= d0 - pd.Timedelta(days=365)) for s, e in apx.get((mid, club), [])): return mid
            if len(cands) == 1: return next(iter(cands))      # exact full name, exactly one such manager: same person (no club evidence needed)
            k = "tm:" + norm(name)
            if k not in tm_keys:
                tm_keys[k] = c.execute(text("INSERT INTO managers(canonical_name, external_ids) VALUES (:n, CAST(:e AS jsonb)) RETURNING manager_id"), {"n": name, "e": json.dumps({"pkey": k})}).scalar_one()
            return tm_keys[k]
        A = A.sort_values(["club_id", "d"]).reset_index(drop=True)
        A["run"] = ((A.name != A.groupby("club_id").name.shift()) | (A.club_id != A.club_id.shift())).cumsum()
        spans = A.groupby("run").agg(club_id=("club_id", "first"), name=("name", "first"), s=("d", "min"), e=("d", "max"), n=("d", "size")).reset_index()
        spans["manager_id"] = [pick(r.name, int(r.club_id), r.s, r.e) for r in spans.itertuples()]
        for r in spans.itertuples():
            c.execute(text("INSERT INTO manager_aliases(manager_id,alias,source_id,match_method,review_status) VALUES (:m,:a,:s,'name_exact','auto') ON CONFLICT DO NOTHING"), {"m": int(r.manager_id), "a": r.name, "s": sid})
        # 4) rewrite derived rows for this source
        c.execute(text("""INSERT INTO manager_appointments(manager_id,club_id,start_date,start_precision,end_date,end_precision,role,source_id,source_record,confidence_level)
            VALUES (:m,:c,:s,'day',:e,'day','unknown',:sid,:rec,'MEDIUM') ON CONFLICT DO NOTHING"""),
            [dict(m=int(r.manager_id), c=int(r.club_id), s=r.s.date(), e=r.e.date(), sid=sid, rec=f"first/last observed league match ({r.n} matches), not contract dates") for r in spans.itertuples()])
        A = A.merge(spans[["run", "manager_id"]], on="run")
        apid = {(r.manager_id, r.club_id, r.start_date): r.appointment_id for r in c.execute(text("SELECT appointment_id, manager_id, club_id, start_date FROM manager_appointments WHERE source_id=:s"), {"s": sid})}
        smin = spans.set_index("run").s
        A["appt"] = [apid.get((int(r.manager_id), int(r.club_id), smin[r.run].date())) for r in A.itertuples()]
        keys = [dict(m=int(r.match_id), c=int(r.club_id)) for r in A.itertuples()]
        for i in range(0, len(keys), 5000): c.execute(text("DELETE FROM match_managers WHERE match_id=:m AND club_id=:c"), keys[i:i + 5000])
        out = [dict(m=int(r.match_id), c=int(r.club_id), g=int(r.manager_id), a=r.appt, s=sid) for r in A.itertuples()]
        for i in range(0, len(out), 5000):
            c.execute(text("INSERT INTO match_managers(match_id,club_id,manager_id,appointment_id,attribution_confidence,attribution_source,attribution_method) VALUES (:m,:c,:g,:a,'VERIFIED',:s,'source_match_record') ON CONFLICT DO NOTHING"), out[i:i + 5000])
        print(f"VERIFIED team-matches: {len(out)}; spells: {len(spans)}; managers matched to existing: {int((~spans.manager_id.isin(tm_keys.values())).sum())}; new (tm:) managers: {len(set(spans.manager_id) & set(tm_keys.values()))}")
        from processing.merge import apply_merges
        try: print(f"manual merges re-applied: {apply_merges(c)}")
        except Exception as e: print("manual merges not applied:", str(e)[:100])

if __name__ == "__main__": main()
