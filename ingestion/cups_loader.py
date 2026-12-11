"""Load European club competitions and domestic cups from OpenFootball (CC0) files in data/raw/openfootball_europe/<comp>/<season>.txt.
Competitions: UEFA Champions League (2011-12+), Europa League (2020-21+), Conference League (2021-22+), FA Cup + EFL Cup (2018-19+), Coppa Italia (2020-21+).
Rules (nothing is invented):
  * every match in the files is loaded (clubs outside the five leagues with manager data simply show as unassigned);
  * clubs resolve by exact / normalised name inside the country given by the file's country tag (e.g. "(ENG)"), then by the reviewed MANUAL spelling map;
  * an unresolved club that closely resembles an existing club of its country (possible spelling variant) is NEVER created: the match is skipped and listed in
    data/processed/research/cup_unmatched_clubs.csv for review; other unresolved clubs (lower leagues, foreign clubs) are created as new clubs (WARN logged);
  * matches decided off the pitch ("[awarded]") are not loaded;
  * stored score = score after extra time (before any shoot-out); match_status says FT/AET and the shoot-out result;
  * managers are attributed from appointments with the same date-window logic as league matches. Idempotent.   Run: python -m ingestion.cups_loader"""
import pathlib, sys, csv, collections
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from processing.normalize_clubs import norm
from processing.manager_match_mapping import attribute
from ingestion.cup_parser import parse

RAW = ROOT / "data/raw/openfootball_europe"
COVERED = {"England", "Italy", "Spain", "France", "Germany"}
COMPS = {  # folder -> (name, country, type)
    "cl": ("UEFA Champions League", None, "continental"), "el": ("UEFA Europa League", None, "continental"), "conf": ("UEFA Conference League", None, "continental"),
    "facup": ("FA Cup", "England", "domestic_cup"), "eflcup": ("EFL Cup", "England", "league_cup"), "coppa": ("Coppa Italia", "Italy", "domestic_cup")}
DOMESTIC = {"facup": "England", "eflcup": "England", "coppa": "Italy"}
TAG = {"ENG": "England", "ITA": "Italy", "ESP": "Spain", "FRA": "France", "GER": "Germany", "SCO": "Scotland", "NED": "Netherlands", "BEL": "Belgium", "POR": "Portugal",
       "TUR": "Turkey", "GRE": "Greece", "WAL": "England", "NIR": "Northern Ireland", "SUI": "Switzerland", "AUT": "Austria", "UKR": "Ukraine", "RUS": "Russia", "SRB": "Serbia",
       "CRO": "Croatia", "DEN": "Denmark", "NOR": "Norway", "SWE": "Sweden", "CZE": "Czech Republic", "POL": "Poland", "ISR": "Israel", "CYP": "Cyprus", "AZE": "Azerbaijan",
       "KAZ": "Kazakhstan", "BUL": "Bulgaria", "ROU": "Romania", "HUN": "Hungary", "SVK": "Slovakia", "SVN": "Slovenia", "BLR": "Belarus", "MDA": "Moldova", "FIN": "Finland",
       "ISL": "Iceland", "IRL": "Republic of Ireland", "LUX": "Luxembourg", "MLT": "Malta", "ALB": "Albania", "BIH": "Bosnia and Herzegovina", "MKD": "North Macedonia",
       "KOS": "Kosovo", "MNE": "Montenegro", "LTU": "Lithuania", "LVA": "Latvia", "EST": "Estonia", "GEO": "Georgia", "ARM": "Armenia", "FRO": "Faroe Islands", "AND": "Andorra", "SMR": "San Marino", "LIE": "Liechtenstein", "GIB": "Gibraltar"}
# Different spelling of the same club (explicit, reviewable; stored as pending aliases).  Same map as the recent-seasons loader plus cup-file spellings.
sys.path.insert(0, str(ROOT))
try: from ingestion.openfootball_more_loader import MANUAL as _M
except Exception: _M = {}
MANUAL = dict(_M)
MANUAL.update({"Stade Rennais": "Stade Rennes", "1. FC Heidenheim 1846": "1. FC Heidenheim", "Stade Rennais FC": "Stade Rennes", "FC Sevilla": "FC Sevilla", "FC Internazionale Milano": "Inter", "Club Atlético de Madrid": "Atletico Madrid", "Sevilla FC": "FC Sevilla", "Real Madrid CF": "Real Madrid", "FC Barcelona": "FC Barcelona",
               "FC Bayern München": "Bayern Munich", "Borussia Dortmund": "Borussia Dortmund", "Paris Saint-Germain FC": "Paris SG", "Olympique de Marseille": "Olympique Marseille",
               "Olympique Lyonnais": "Olympique Lyon", "AS Monaco FC": "AS Monaco", "FC Schalke 04": "Schalke 04", "Eintracht Frankfurt": "Eintracht Frankfurt", "SSC Napoli": "SSC Napoli",
               "Juventus FC": "Juventus", "AS Roma": "AS Roma", "ACF Fiorentina": "ACF Fiorentina", "Villarreal CF": "Villarreal CF", "Valencia CF": "Valencia CF", "Real Sociedad de Fútbol": "Real Sociedad"})

_FORM = {"fk", "sk", "nk", "ks", "kv", "rsc", "sc", "ac", "cd"}
def norm2(name):
    """Looser key for foreign/lower-league spellings: '&' = 'and', club-form prefixes (FK, SK, NK...) ignored. Used only as an extra exact key, never fuzzy."""
    return " ".join(t for t in norm(name.replace("&", " and ")).split() if t not in _FORM)

def build_index(clubs):
    """clubs: list of (club_id, name, country, [aliases]) -> {(country, norm): club_id} (ambiguous norms removed)."""
    idx = collections.defaultdict(set)
    for cid, name, country, aliases in clubs:
        for n in [name] + list(aliases): idx[(country, norm(n))].add(cid); idx[(country, "~" + norm2(n))].add(cid)
    return {k: next(iter(v)) for k, v in idx.items() if len(v) == 1}

def resolve(name, country, idx, canon_by_country):
    """-> (club_id|None, how). country may be None (domestic file: country known by the caller)."""
    n = norm(name)
    if (country, n) in idx: return idx[(country, n)], "normalized"
    if (country, "~" + norm2(name)) in idx and country not in COVERED: return idx[(country, "~" + norm2(name))], "normalized"
    t = MANUAL.get(name)
    if t and (country, norm(t)) in idx: return idx[(country, norm(t))], "manual"
    return None, "none"

FUZZY_CUT = 88

def main(eng=None):
    from rapidfuzz import fuzz, process
    if eng is None:
        from database.connection import engine as eng
    unmatched = collections.Counter(); stats = collections.Counter()
    with eng.begin() as c:
        c.execute(text("""INSERT INTO data_sources(source_name,source_url,license,collection_date,reliability_notes)
            SELECT 'openfootball_cups','https://github.com/openfootball','CC0 1.0',CURRENT_DATE,'Cup and European matches; only from the seasons the source has (UCL 2011-12+, UEL 2020-21+, UECL 2021-22+, FA Cup/EFL Cup 2018-19+, Coppa Italia 2020-21+). Stored score = after extra time, before shoot-out.'
            WHERE NOT EXISTS (SELECT 1 FROM data_sources WHERE source_name='openfootball_cups')"""))
        sid = c.execute(text("SELECT source_id FROM data_sources WHERE source_name='openfootball_cups'")).scalar_one()
        created = {r[0] for r in c.execute(text("SELECT club_id FROM club_aliases WHERE source_id=:s AND match_method='created'"), {"s": sid})}   # clubs this loader made earlier (no manager data)
        al = collections.defaultdict(list)
        for r in c.execute(text("SELECT club_id, alias FROM club_aliases")): al[r.club_id].append(r.alias)
        rows = list(c.execute(text("SELECT club_id, canonical_name, country FROM clubs")))
        idx = build_index([(r.club_id, r.canonical_name, r.country, al.get(r.club_id, [])) for r in rows])
        names = collections.defaultdict(dict)
        for r in rows: names[r.country][r.club_id] = norm(r.canonical_name)
        comp_id = {}
        for key, (nm, ctry, typ) in COMPS.items():
            r = c.execute(text("SELECT competition_id FROM competitions WHERE competition_name=:n"), {"n": nm}).first()
            comp_id[key] = r[0] if r else c.execute(text("INSERT INTO competitions(competition_name,country,competition_type) VALUES (:n,:c,:t) RETURNING competition_id"), {"n": nm, "c": ctry, "t": typ}).scalar_one()
        new_ids = []
        for key in COMPS:
            for f in sorted((RAW / key).glob("*.txt")):
                y = int(f.stem[:4]); sname = f"{y}-{str(y + 1)[2:]}"
                sea = c.execute(text("INSERT INTO seasons(season_name,start_year,end_year) VALUES (:n,:a,:b) ON CONFLICT (season_name) DO UPDATE SET season_name=EXCLUDED.season_name RETURNING season_id"), {"n": sname, "a": y, "b": y + 1}).scalar_one()
                parsed, bad = parse(f.read_text(), y); n_new = 0
                for r in parsed:
                    if r["note"]: stats["awarded, not loaded"] += 1; continue
                    ids, ok = [], True
                    for nm, tg in ((r["home"], r["home_tag"]), (r["away"], r["away_tag"])):
                        ctry = DOMESTIC.get(key) or TAG.get(tg) or tg or "Unknown"
                        cid, how = resolve(nm, ctry, idx, None)
                        ids.append((nm, ctry, cid, how))
                    out = []
                    for nm, ctry, cid, how in ids:
                        if cid is None:
                            best = process.extractOne(norm(nm), names[ctry], scorer=fuzz.token_sort_ratio) if names.get(ctry) else None
                            if best and best[1] >= FUZZY_CUT: unmatched[(ctry, nm, names[ctry][best[2]])] += 1; ok = False; break
                            cid = c.execute(text("INSERT INTO clubs(canonical_name,country) VALUES (:n,:c) RETURNING club_id"), {"n": nm, "c": ctry}).scalar_one()
                            idx[(ctry, norm(nm))] = cid; idx[(ctry, "~" + norm2(nm))] = cid; names[ctry][cid] = norm(nm); new_ids.append(cid); created.add(cid)
                            c.execute(text("INSERT INTO club_aliases(club_id,alias,source_id,match_method,review_status) VALUES (:i,:a,:s,'created','auto') ON CONFLICT DO NOTHING"), {"i": cid, "a": nm, "s": sid})
                            c.execute(text("INSERT INTO ingestion_log(source_id,level,message,record_ref) VALUES (:s,'WARN','new club created from cup file (no match)',:r)"), {"s": sid, "r": f"{ctry}:{nm}"})
                        if how in ("manual", "normalized") and cid not in created:
                            c.execute(text("INSERT INTO club_aliases(club_id,alias,source_id,match_method,review_status) VALUES (:i,:a,:s,:m,:r) ON CONFLICT DO NOTHING"),
                                      {"i": cid, "a": nm, "s": sid, "m": how, "r": "pending" if how == "manual" else "auto"})
                        out.append(cid)
                    if not ok: stats["skipped: club needs review"] += 1; continue
                    status = ("AET" if r["aet"] else "FT") + (f", pens {r['pens'][0]}-{r['pens'][1]}" if r["pens"] else "")
                    ht = r["ht"] or (None, None)
                    n_new += c.execute(text("""INSERT INTO matches(match_date,competition_id,season_id,round,home_team_id,away_team_id,home_score,away_score,ht_home,ht_away,match_status,source_id,source_key)
                        VALUES (:d,:c,:s,:rd,:h,:a,:hs,:as_,:h1,:h2,:st,:sid,:k) ON CONFLICT (source_id,source_key) DO NOTHING"""),
                        {"d": r["date"], "c": comp_id[key], "s": sea, "rd": r["round"], "h": out[0], "a": out[1], "hs": r["hs"], "as_": r["as_"], "h1": ht[0], "h2": ht[1], "st": status, "sid": sid,
                         "k": f"{key}|{r['date']}|{r['home']}|{r['away']}|{r['round']}"}).rowcount
                stats["matches parsed"] += len(parsed); stats["new matches"] += n_new
                print(f"{COMPS[key][0]} {sname}: parsed {len(parsed)}, new {n_new}" + (f", unreadable lines {len(bad)}" if bad else ""))
        attribute_cups(c, sid)
        derive_finals(c)
    out = ROOT / "data/processed/research"; out.mkdir(parents=True, exist_ok=True)
    with open(out / "cup_unmatched_clubs.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["country", "name_in_cup_file", "closest_existing_club", "times"])
        for (ctry, nm, close), k in sorted(unmatched.items(), key=lambda x: -x[1]): w.writerow([ctry, nm, close, k])
    print(dict(stats), "| names needing review:", len(unmatched))

def attribute_cups(c, sid):
    """Manager per cup match from appointments (same rules as league matches; assistants never count). Rebuilt for this source only."""
    m = pd.read_sql(text("SELECT match_id, match_date AS date, home_team_id h, away_team_id a FROM matches WHERE source_id=:s"), c, params={"s": sid}, parse_dates=["date"])
    if m.empty: return
    c.execute(text("DELETE FROM match_managers WHERE match_id IN (SELECT match_id FROM matches WHERE source_id=:s)"), {"s": sid})
    ap = pd.read_sql(text("""SELECT appointment_id, manager_id, club_id, start_date AS start, end_date AS "end", start_precision AS start_prec, end_precision AS end_prec, role, confidence_level AS conf, source_id
        FROM manager_appointments WHERE role <> 'assistant' AND source_id IN (SELECT source_id FROM data_sources WHERE source_name IN ('lma_english_football_managers','wikidata','manual_review','wikipedia_manager_lists','wikipedia_season_articles'))"""), c, parse_dates=["start", "end"])
    from processing.open_end import with_floors
    ap = with_floors(c, ap)
    rows = pd.concat([m.rename(columns={"h": "club_id"})[["match_id", "date", "club_id"]], m.rename(columns={"a": "club_id"})[["match_id", "date", "club_id"]]])
    rows = rows[rows.club_id.isin(set(ap.club_id))]
    if rows.empty or ap.empty: return
    res = attribute(rows, ap.drop(columns="source_id"))
    res = res[res.confidence != "UNKNOWN"].merge(ap[["appointment_id", "source_id"]], on="appointment_id", how="left").drop_duplicates(["match_id", "club_id", "manager_id"])
    out = [dict(m=int(r.match_id), c=int(r.club_id), g=int(r.manager_id), a=int(r.appointment_id), conf=r.confidence, s=int(r.source_id), meth=r.method) for r in res.itertuples()]
    for i in range(0, len(out), 5000):
        c.execute(text("INSERT INTO match_managers(match_id,club_id,manager_id,appointment_id,attribution_confidence,attribution_source,attribution_method) VALUES (:m,:c,:g,:a,:conf,:s,:meth)"), out[i:i + 5000])
    print(f"cup team-matches with a manager: {res.groupby(['match_id','club_id']).ngroups} of {len(rows)}")

def derive_finals(c):
    """Cup winners computed from the stored final: the club that won it (score after extra time, else the shoot-out). Rebuilt each run; manager only when attribution
    for that club on that day is a single HIGH/MEDIUM/VERIFIED person (otherwise NULL, never guessed). Seasons without match data are covered by cup_winners.py."""
    c.execute(text("""INSERT INTO data_sources(source_name,source_url,license,collection_date,reliability_notes)
        SELECT 'derived_cup_finals','(computed in this project from openfootball_cups)','n/a',CURRENT_DATE,'Winner of the stored final match.'
        WHERE NOT EXISTS (SELECT 1 FROM data_sources WHERE source_name='derived_cup_finals')"""))
    dsid = c.execute(text("SELECT source_id FROM data_sources WHERE source_name='derived_cup_finals'")).scalar_one()
    c.execute(text("DELETE FROM trophies WHERE source_id=:s"), {"s": dsid})
    m = pd.read_sql(text("""SELECT m.match_id, m.competition_id, m.season_id, m.match_date, m.round, m.home_team_id h, m.away_team_id a, m.home_score hs, m.away_score aws, m.match_status st
        FROM matches m JOIN competitions k USING(competition_id) JOIN data_sources d ON d.source_id=m.source_id WHERE d.source_name='openfootball_cups'"""), c, parse_dates=["match_date"])
    fin = m[m["round"].str.contains(r"(?:^|, )Final$", regex=True, na=False)]
    n = 0
    for (comp, sea), g in fin.groupby(["competition_id", "season_id"]):
        r = g.sort_values("match_date").iloc[-1]
        if r.hs != r.aws: win = r.h if r.hs > r.aws else r.a
        else:
            import re
            pm = re.search(r"pens (\d+)-(\d+)", r.st or "")
            if not pm: continue
            win = r.h if int(pm.group(1)) > int(pm.group(2)) else r.a
        mg = c.execute(text("SELECT manager_id FROM match_managers WHERE match_id=:m AND club_id=:k AND attribution_confidence IN ('VERIFIED','HIGH','MEDIUM')"), {"m": int(r.match_id), "k": int(win)}).fetchall()
        c.execute(text("INSERT INTO trophies(manager_id,club_id,competition_id,season_id,achievement,source_id) VALUES (:g,:k,:c,:s,'Winner (final in match data)',:sid)"),
                  {"g": mg[0][0] if len(mg) == 1 else None, "k": int(win), "c": int(comp), "s": int(sea), "sid": dsid}); n += 1
    print(f"cup/European winners derived from stored finals: {n}")

if __name__ == "__main__": main()
