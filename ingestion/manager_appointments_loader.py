"""Managers + appointments (all countries) -> PostgreSQL, then match attribution. Derived tables are rebuilt each run.
Club identity: exact normalized name inside the club's own country, plus reviewed aliases in data/reference/club_alias_decisions.csv (by Wikidata club QID).
LMA (England only, private/research licence) + Wikidata (all countries, CC0). Also stores date of birth / nationality from Wikidata (precision not captured by the query).
Run (after the match loaders):  python -m ingestion.manager_appointments_loader"""
import pathlib, sys, json
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from database.connection import engine
from processing.normalize_clubs import norm
from processing.build_appointments import build
from processing.manager_match_mapping import attribute
from processing.decisions import apply_all, purge_assistants
from processing.open_end import with_floors

SOURCES = {"lma": ("lma_english_football_managers", "https://github.com/iainharlow/English-Football-Managers",
                   "No licence file; scraped from leaguemanagers.com (LMA). Private/research use only. Snapshot ends ~Mar 2015; known errors upstream; some dates are placeholders (1 Jun/Jul/Aug)."),
           "wikidata": ("wikidata", "https://query.wikidata.org/", "CC0. Crowd-sourced; ~half of start dates are year-precision; end dates often missing. Date of birth precision not captured.")}

def main():
    with engine.begin() as c:
        sid = {}
        for k, (n, u, notes) in SOURCES.items():
            c.execute(text("""INSERT INTO data_sources(source_name,source_url,license,collection_date,reliability_notes)
                SELECT :n,:u,:l,CURRENT_DATE,:r WHERE NOT EXISTS (SELECT 1 FROM data_sources WHERE source_name=:n)"""),
                {"n": n, "u": u, "l": "CC0" if k == "wikidata" else "see notes", "r": notes})
            sid[k] = c.execute(text("SELECT source_id FROM data_sources WHERE source_name=:n"), {"n": n}).scalar_one()
        clubs = pd.read_sql(text("SELECT club_id, canonical_name, country FROM clubs"), c)
        countries = {k: {norm(n): int(i) for i, n in zip(g.club_id, g.canonical_name)} for k, g in clubs.groupby('country')}
        cid = {(r.country, r.canonical_name): int(r.club_id) for r in clubs.itertuples()}
        ap_file = ROOT / "data/reference/club_alias_decisions.csv"
        aliases = {}
        if ap_file.exists():
            for r in pd.read_csv(ap_file).itertuples():
                if (r.country, r.canonical_name) in cid: aliases[r.wikidata_qid] = cid[(r.country, r.canonical_name)]
        A, unresolved = build(str(ROOT / "data/raw"), None, countries, aliases)
        c.execute(text("DELETE FROM ingestion_log WHERE message='LMA club not in England 1990+ match data'"))
        for u in unresolved[:200]:
            c.execute(text("INSERT INTO ingestion_log(source_id,level,message,record_ref) VALUES (:s,'INFO','LMA club not in England 1990+ match data',:r)"), {"s": sid['lma'], "r": u})
        have = {r.k: r.manager_id for r in c.execute(text("SELECT manager_id, external_ids->>'pkey' AS k FROM managers WHERE external_ids->>'pkey' IS NOT NULL"))}
        # a Wikidata id may already sit on a record with another key (attached later by manager_qids, or kept by a merge): reuse that record
        for q, mid in c.execute(text("SELECT wikidata_id, manager_id FROM managers WHERE wikidata_id IS NOT NULL")).fetchall():
            have.setdefault(q, mid)
        pmap = {}
        for pk, g in A.groupby('pkey'):
            if pk not in have:
                have[pk] = c.execute(text("INSERT INTO managers(canonical_name, wikidata_id, external_ids) VALUES (:n,:q,CAST(:e AS jsonb)) RETURNING manager_id"),
                                     {"n": g.name.mode().iat[0], "q": pk if str(pk).startswith('Q') else None, "e": json.dumps({"pkey": pk})}).scalar_one()
            pmap[pk] = have[pk]
            for alias in set(g.name):
                c.execute(text("INSERT INTO manager_aliases(manager_id,alias,source_id,match_method,review_status) VALUES (:m,:a,:s,'name+club+date','auto') ON CONFLICT DO NOTHING"),
                          {"m": have[pk], "a": alias, "s": sid[g.src.iat[0]]})
            # biographical facts: only from Wikidata; a person with conflicting birth dates gets none (no guess)
            dobs = pd.to_datetime(g.get('dob'), errors='coerce', utc=True).dropna().dt.date.unique() if 'dob' in g else []
            nats = sorted({x for x in g.get('nat', []) if isinstance(x, str)}) if 'nat' in g else []
            if len(dobs) == 1 or nats:
                c.execute(text("UPDATE managers SET date_of_birth=COALESCE(:d,date_of_birth), dob_precision=CASE WHEN :d IS NULL THEN dob_precision ELSE 'unknown' END, nationality=COALESCE(:n,nationality) WHERE manager_id=:m"),
                          {"d": dobs[0] if len(dobs) == 1 else None, "n": "/".join(nats) or None, "m": have[pk]})
        c.execute(text("DELETE FROM match_managers"))
        c.execute(text("DELETE FROM manager_appointments WHERE source_id IN (:a,:b)"), {"a": sid['lma'], "b": sid['wikidata']})
        recs = [{"m": pmap[r.pkey], "c": int(r.club), "sd": r.start.date(), "sp": r.sp, "ed": None if pd.isna(r.end) else r.end.date(), "ep": r.ep, "role": r.role,
                 "s": sid[r.src], "rec": (r.qid or r.name) + ("|end_inferred_from_successor" if r.end_inferred else ""), "conf": r.conf} for r in A.itertuples()]
        for i in range(0, len(recs), 2000):
            c.execute(text("""INSERT INTO manager_appointments(manager_id,club_id,start_date,start_precision,end_date,end_precision,role,source_id,source_record,confidence_level)
                VALUES (:m,:c,:sd,:sp,:ed,:ep,:role,:s,:rec,:conf) ON CONFLICT (manager_id,club_id,start_date,source_id) DO NOTHING"""), recs[i:i + 2000])
        try:
            from processing.apply_review import load_manual_appointments
            print(f"manual appointments: clubs touched {len(load_manual_appointments(c))}")
        except Exception as e: print("manual appointments not loaded:", str(e)[:100])
        try:
            from processing.load_wiki_lists import load as load_wiki
            print(f"wikipedia manager lists: clubs touched {len(load_wiki(c))}")
        except Exception as e: print("wikipedia manager lists not loaded:", str(e)[:100])
        try:
            from processing.load_wiki_seasons import load as load_seasons
            print(f"wikipedia season articles: clubs touched {len(load_seasons(c))}")
        except Exception as e: print("wikipedia season articles not loaded:", str(e)[:100])
        try: print(f"manual decisions re-applied: {apply_all(c)}; assistants removed (appointments, managers): {purge_assistants(c)}")
        except Exception as e: print("manual decisions not applied:", str(e)[:100])
        ap_all = pd.read_sql(text("""SELECT appointment_id, manager_id, club_id, start_date AS start, end_date AS "end", start_precision AS start_prec, end_precision AS end_prec, role, confidence_level AS conf, source_id
                                     FROM manager_appointments WHERE role <> 'assistant' AND (source_id IN (:a, :b) OR source_id IN (SELECT source_id FROM data_sources WHERE source_name IN ('manual_review','wikipedia_manager_lists','wikipedia_season_articles')))"""), c, params={"a": sid['lma'], "b": sid['wikidata']}, parse_dates=['start', 'end'])
        ap_all = with_floors(c, ap_all, ROOT / "data/processed/research/open_end_review.csv")
        print(f"appointments: {len(ap_all)}; managers with appointments: {ap_all.manager_id.nunique()}; open-ended spells given a floor: {int(ap_all.end_floor.notna().sum())}")
        print(f"{'country':12}{'team-matches':>13}{'HIGH':>8}{'MEDIUM':>8}{'LOW':>8}{'unassigned':>12}")
        for country in sorted(countries):
            ids = set(clubs[clubs.country == country].club_id.astype(int))
            ap = ap_all[ap_all.club_id.isin(ids)]
            m = pd.read_sql(text("SELECT m.match_id, m.match_date AS date, m.home_team_id AS h, m.away_team_id AS a FROM matches m JOIN competitions k USING(competition_id) WHERE k.country=:c"), c, params={"c": country}, parse_dates=['date'])
            if m.empty: continue
            rows = pd.concat([m.rename(columns={'h': 'club_id'})[['match_id', 'date', 'club_id']], m.rename(columns={'a': 'club_id'})[['match_id', 'date', 'club_id']]])
            res = attribute(rows, ap.drop(columns='source_id')) if len(ap) else rows.iloc[0:0].assign(confidence=[], appointment_id=[], manager_id=[], method=[])
            res = res[res.confidence != 'UNKNOWN'].merge(ap[['appointment_id', 'source_id']], on='appointment_id', how='left').drop_duplicates(['match_id', 'club_id', 'manager_id'])
            out = [{"m": int(r.match_id), "c": int(r.club_id), "g": int(r.manager_id), "a": int(r.appointment_id), "conf": r.confidence, "s": int(r.source_id), "meth": r.method} for r in res.itertuples()]
            for i in range(0, len(out), 5000):
                c.execute(text("INSERT INTO match_managers(match_id,club_id,manager_id,appointment_id,attribution_confidence,attribution_source,attribution_method) VALUES (:m,:c,:g,:a,:conf,:s,:meth)"), out[i:i + 5000])
            best = res.assign(r=res.confidence.map({'LOW': 1, 'MEDIUM': 2, 'HIGH': 3})).groupby(['match_id', 'club_id']).r.max().map({1: 'LOW', 2: 'MEDIUM', 3: 'HIGH'}).value_counts() if len(res) else pd.Series(dtype=int)
            tot = len(rows); g = lambda k: best.get(k, 0) / tot
            print(f"{country:12}{tot:>13}{g('HIGH'):>8.2f}{g('MEDIUM'):>8.2f}{g('LOW'):>8.2f}{1 - best.sum() / tot:>12.2f}")

if __name__ == "__main__": main()
