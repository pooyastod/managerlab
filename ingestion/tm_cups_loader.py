"""Cup, European and super-cup matches 2012-13 onwards from the Transfermarkt datasets file already used for league managers
(dcaribou/transfermarkt-datasets, CC0-labelled, MANUAL download -> data/raw/transfermarkt/games.csv). Every game names the manager of each side.

What it adds
  * matches for competition seasons the OpenFootball cup files do not have (e.g. Europa League 2012-19, FA Cup 2012-17, DFB-Pokal, Copa del Rey,
    Scottish Cup, KNVB Cup, Greek Cup, Taca de Portugal, UEFA qualifying rounds, super cups);
  * for competition seasons OpenFootball already has, NO new matches: the Transfermarkt game is matched to the stored match and only its managers are added;
  * the manager of each side as VERIFIED (method source_match_record), like the league games.
Rules (nothing is invented)
  * clubs: Transfermarkt club id -> our club learned from games that are the same match in both sources (same competition/country, same day, same score,
    unique candidate, >=90% of the votes); then exact / normalised name in the club's country (country from Transfermarkt's club list or the cup's country);
    an unresolved name that closely resembles an existing club is NEVER created: the game is skipped and listed in data/processed/research/tm_cup_unmatched_clubs.csv;
  * managers: matched to an existing manager by name (preferring one with a spell at that club within a year); unknown names are NOT created
    (listed in tm_cup_unmatched_managers.csv), so the match simply has no VERIFIED manager for that side;
  * the file has no extra-time / shoot-out flags: match_status stays empty; a level one-leg tie is decided by who appears in the next round;
  * winners of super cups and of cups without a Wikipedia finals list come from the final when it was not drawn.
Idempotent (everything from this source is rebuilt). Run after cups_loader:  python -m ingestion.tm_cups_loader"""
import pathlib, sys, re, csv, collections
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from processing.normalize_clubs import norm
from analytics.names import person_key
from ingestion.cups_loader import build_index, resolve, FUZZY_CUT, attribute_cups, derive_finals

RAW = ROOT / "data/raw/transfermarkt"
OUT = ROOT / "data/processed/research"
# TM competition id -> (our competition name, type, country or None)
COMPS = {
    "CL": ("UEFA Champions League", "continental", None), "EL": ("UEFA Europa League", "continental", None), "UCOL": ("UEFA Conference League", "continental", None),
    "CLQ": ("UEFA Champions League qualifying", "continental", None), "ELQ": ("UEFA Europa League qualifying", "continental", None),
    "ECLQ": ("UEFA Conference League qualifying", "continental", None), "USC": ("UEFA Super Cup", "super_cup", None),
    "FAC": ("FA Cup", "domestic_cup", "England"), "CGB": ("EFL Cup", "league_cup", "England"), "GBCS": ("FA Community Shield", "super_cup", "England"),
    "CDR": ("Copa del Rey", "domestic_cup", "Spain"), "SUC": ("Supercopa de Espana", "super_cup", "Spain"),
    "CIT": ("Coppa Italia", "domestic_cup", "Italy"), "SCI": ("Supercoppa Italiana", "super_cup", "Italy"),
    "DFB": ("DFB-Pokal", "domestic_cup", "Germany"), "DFL": ("DFL-Supercup", "super_cup", "Germany"),
    "FRCH": ("Trophee des Champions", "super_cup", "France"),
    "SFA": ("Scottish Cup", "domestic_cup", "Scotland"),
    "NLP": ("KNVB Cup", "domestic_cup", "Netherlands"), "NLSC": ("Johan Cruyff Shield", "super_cup", "Netherlands"),
    "GRP": ("Greek Cup", "domestic_cup", "Greece"),
    "POCP": ("Taca de Portugal", "domestic_cup", "Portugal"), "POSU": ("Supertaca Candido de Oliveira", "super_cup", "Portugal"),
    "BESC": ("Belgian Super Cup", "super_cup", "Belgium")}
LEAGUES = {"GB1": "England", "ES1": "Spain", "FR1": "France", "IT1": "Italy", "L1": "Germany", "NL1": "Netherlands", "BE1": "Belgium", "PO1": "Portugal",
           "SC1": "Scotland", "GR1": "Greece", "TR1": "Turkey", "RU1": "Russia", "UKR1": "Ukraine", "DK1": "Denmark"}
WIKI_LISTS = {"UEFA Champions League", "UEFA Europa League", "UEFA Conference League", "FA Cup", "EFL Cup", "DFB-Pokal", "Coppa Italia", "Copa del Rey", "Coupe de France"}
ORD = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "5th": 5, "6th": 6}
SRC = ("transfermarkt_cups", "https://github.com/dcaribou/transfermarkt-datasets", "CC0 (as labelled by the dataset); underlying data from Transfermarkt. Manually downloaded games.csv. "
       "Cup, European and super-cup games 2012-13 onwards with the manager of each side. No extra-time or shoot-out flags.")


GEN = {"fc", "afc", "cf", "sc", "ac", "as", "ss", "us", "ssd", "asd", "usd", "sv", "fk", "sk", "nk", "ks", "kv", "rsc", "cd", "ud", "sd", "ca", "cp", "fbc", "calcio", "club",
       "football", "futbol", "pae", "ao", "ps", "aps", "gs", "pas", "vv", "bv", "tsv", "vfb", "vfl", "ssv", "spvgg", "sg", "acd", "ssc", "acr", "pfc", "cs", "cfc", "the",
       "de", "di", "of", "fsv", "ck", "rkav", "1fc", "citta", "fussballclub"}
SUFFIX_OK = {"united", "city", "athletic", "rovers", "rangers", "albion", "town", "county", "wanderers"}
EN_LOCAL = {"munich": "munchen", "cologne": "koln", "nuremberg": "nurnberg", "hanover": "hannover"}
# names that resemble an existing club but are a different club (reviewed): created as their own club
DISTINCT = {"Carshalton Athletic", "FC United of Manchester", "SS Matelica Calcio", "Hibernians FC", "Brora Rangers FC", "University of Stirling FC", "Ajax Amateurs",
            "Salamanca CF UDS", "Anagennisi Artas", "HZVV Hoogeveen"}
# same club, different spelling (reviewed)
MANUAL_TM = {"Queen of the South FC": "Queen of Sth", "Greenock Morton FC": "Morton", "MVV Maastricht": "MVV", "Queen's Park FC": "Queens Park",
             "Albion Rovers FC": "Albion Rvs", "Albacete Balompié": "Albacete", "Gimnàstic de Tarragona": "Gimnastic", "Cray Valley Paper Mills": "Cray Valley PM",
             "Naval 1º de Maio": "Naval", "União de Leiria": "Leiria", "FC Flora Tallinn": "FC Flora", "FK Zalgiris Vilnius": "FK Žalgiris",
             "SSD San Nicolò Notaresco": "SN Notaresco", "TSV 1860 Munich": "1860 Munchen"}

def _prep(name):
    n = re.sub(r"\(.*?\)", " ", str(name)).replace("ß", "ss").replace("&", " and ")
    return re.sub(r"\b1\.\s*FC\b", "1. FC", n)

def core(name):
    """Name without club-form words, years and brackets ('AO Kavala' -> 'kavala', 'Hereford United (- 2014)' -> 'hereford united'). Only used for EXACT comparison."""
    toks = [EN_LOCAL.get(t, t) for t in norm(_prep(name)).split()]
    return " ".join(t for t in toks if t not in GEN and not t.isdigit())


SHOOTOUT_NOTE = "score may include penalty shoot-out goals (Transfermarkt)"

def may_include_shootout(round_c, round_raw, hs, as_):
    """Transfermarkt adds shoot-out goals to the score and does not say which games had one. A shoot-out is impossible in group / league-phase games and
    first legs, and its winner always has >=3 and leads by 1-3; any other score is certainly the real one."""
    if round_c.startswith(("Group", "League")) or re.search(r"1st\s+leg", str(round_raw), re.I): return False
    hi, lo = max(hs, as_), min(hs, as_)
    return hs != as_ and hi >= 3 and hi - lo <= 3


def canon_round(comp, season, r):
    """Transfermarkt round label -> the labels the rest of the app uses ('Round 3', 'Round of 16', 'Quarterfinals', 'Group A', 'League phase', ...)."""
    s = str(r or "").strip(); l = s.lower()
    l = re.sub(r"\s*(1st|2nd)\s+leg$", "", l); l = re.sub(r"\s+(replay|deciders)$", "", l)
    m = re.fullmatch(r"group\s+([a-l])", l)
    if m: return f"Group {m.group(1).upper()}"
    if l == "group stage": return "League phase" if comp in ("CL", "EL", "UCOL") and season >= 2024 else "Group stage"
    if l in ("last 16", "round of 16"): return "Round of 16"
    if l in ("last 32", "round of 32"): return "Round of 32"
    if l in ("quarter-finals", "quarter-final", "quarterfinals"): return "Quarterfinals"
    if l in ("semi-finals", "semi-final", "semifinals"): return "Semifinals"
    if l == "final": return "Final"
    Q = comp in ("CLQ", "ELQ", "ECLQ")                                                # qualifying: 'Qualifying Round' (and the 4th round in 2015/2017) = play-off round,
    if Q and (l in ("qualifying round",) or l.startswith("4th round")): return "Playoffs"   # 'intermediate stage' = the small preliminary round
    if Q and l.startswith("intermediate stage"): return "Preliminary round"
    if comp == "EL" and l == "second round": return "Round of 32"
    if l.startswith("intermediate stage"):
        if comp == "EL" and season <= 2020: return "Round of 32"
        return "Playoffs" if comp in ("CL", "EL", "UCOL", "CLQ", "ELQ", "ECLQ") else "Round of 32"
    if l in ("qualifying round", "qualification round", "first preliminary round", "preliminary round"): return "Preliminary round"
    if re.fullmatch(r"\d\.vorrunde", l) or "preliminary" in l: return "Preliminary round"     # KNVB / Scottish Cup preliminary rounds come before Round 1
    m = re.fullmatch(r"(first|second|third|fourth|fifth|sixth|1st|2nd|3rd|4th|5th|6th) round", l)
    if m:
        n = ORD.get(m.group(1)) or int(m.group(1))
        if comp in ("FAC", "SFA") and n == 5: return "Round of 16"          # FA Cup / Scottish Cup: 5th round = last 16, 6th = quarter-finals
        if comp == "FAC" and n == 6: return "Quarterfinals"
        return f"Round {n}"
    return s


def _votes(pairs, min_votes):
    """pairs: iterable of (tm_id, our_id) -> {tm_id: our_id} where one club got >=90% of >=min_votes votes."""
    v = collections.defaultdict(collections.Counter)
    for t, o in pairs: v[t][o] += 1
    out = {}
    for t, cnt in v.items():
        o, n = cnt.most_common(1)[0]
        if n >= min_votes and n / sum(cnt.values()) >= 0.9: out[t] = o
    return out


def main(eng=None):
    from rapidfuzz import fuzz, process
    if eng is None:
        from database.connection import engine as eng
    if not (RAW / "games.csv").exists(): print("data/raw/transfermarkt/games.csv not found - skipping (manual download)"); return
    G = pd.read_csv(RAW / "games.csv", parse_dates=["date"])
    TC = pd.read_csv(RAW / "clubs.csv") if (RAW / "clubs.csv").exists() else pd.DataFrame(columns=["club_id", "domestic_competition_id"])
    tm_country = {int(r.club_id): LEAGUES.get(r.domestic_competition_id) for r in TC.itertuples() if LEAGUES.get(r.domestic_competition_id)}
    lg = G[G.competition_id.isin(LEAGUES) & G.competition_type.eq("domestic_league")]
    cg = G[G.competition_id.isin(COMPS)].copy()
    cg = cg[cg.home_club_goals.notna() & cg.away_club_goals.notna() & cg.home_club_id.notna() & cg.away_club_id.notna()]
    cg["round_c"] = [canon_round(c, int(s), r) for c, s, r in zip(cg.competition_id, cg.season, cg["round"])]
    stats = collections.Counter(); unmatched_clubs = collections.Counter(); unmatched_mgr = collections.Counter()
    with eng.begin() as c:
        c.execute(text("INSERT INTO data_sources(source_name,source_url,license,collection_date,reliability_notes) SELECT :n,:u,'CC0 (labelled)',CURRENT_DATE,:r WHERE NOT EXISTS (SELECT 1 FROM data_sources WHERE source_name=:n)"),
                  {"n": SRC[0], "u": SRC[1], "r": SRC[2]})
        sid = c.execute(text("SELECT source_id FROM data_sources WHERE source_name=:n"), {"n": SRC[0]}).scalar_one()
        for ix in ("CREATE INDEX IF NOT EXISTS matches_canonical_match_id_idx ON matches(canonical_match_id)",          # FK checks when matches are deleted
                   "CREATE INDEX IF NOT EXISTS match_scores_by_source_match_id_idx ON match_scores_by_source(match_id)",
                   "CREATE INDEX IF NOT EXISTS match_managers_club_id_idx ON match_managers(club_id)",
                   "CREATE INDEX IF NOT EXISTS club_aliases_club_id_idx ON club_aliases(club_id)"):
            c.execute(text(ix))
        # clean everything this source wrote before (VERIFIED rows on OpenFootball matches, its own matches and trophies)
        c.execute(text("DELETE FROM match_managers WHERE attribution_source=:s OR match_id IN (SELECT match_id FROM matches WHERE source_id=:s)"), {"s": sid})
        c.execute(text("DELETE FROM trophies WHERE source_id=:s"), {"s": sid})
        c.execute(text("DELETE FROM matches WHERE source_id=:s"), {"s": sid})
        mine = {r[0] for r in c.execute(text("SELECT club_id FROM club_aliases WHERE source_id=:s AND match_method='created'"), {"s": sid})}
        if mine:                                                                     # clubs this loader created earlier and nothing else uses
            used = {r[0] for q in ("SELECT DISTINCT home_team_id FROM matches", "SELECT DISTINCT away_team_id FROM matches", "SELECT DISTINCT club_id FROM manager_appointments",
                                   "SELECT DISTINCT club_id FROM trophies", "SELECT DISTINCT club_id FROM standings") for r in c.execute(text(q))}
            drop = sorted(mine - used)
            for i in range(0, len(drop), 1000):
                c.execute(text("DELETE FROM club_aliases WHERE club_id = ANY(:ids)"), {"ids": drop[i:i + 1000]})
                c.execute(text("DELETE FROM clubs WHERE club_id = ANY(:ids)"), {"ids": drop[i:i + 1000]})
        c.execute(text("DELETE FROM club_aliases WHERE source_id=:s"), {"s": sid})
        c.execute(text("ALTER TABLE competitions DROP CONSTRAINT IF EXISTS competitions_competition_type_check"))
        c.execute(text("""ALTER TABLE competitions ADD CONSTRAINT competitions_competition_type_check CHECK (competition_type IN
            ('league','domestic_cup','league_cup','continental','international','friendly','playoff','super_cup'))"""))
        comp_id = {}
        for code, (nm, typ, ctry) in COMPS.items():
            r = c.execute(text("SELECT competition_id FROM competitions WHERE competition_name=:n"), {"n": nm}).first()
            comp_id[code] = r[0] if r else c.execute(text("INSERT INTO competitions(competition_name,country,competition_type) VALUES (:n,:c,:t) RETURNING competition_id"), {"n": nm, "c": ctry, "t": typ}).scalar_one()
        # ---- 1) learn Transfermarkt club id -> our club id from games that exist in both sources
        lm = pd.read_sql(text("""SELECT m.match_date d, k.country, m.home_team_id h, m.away_team_id a, m.home_score hs, m.away_score aws FROM matches m JOIN competitions k USING(competition_id)
                                 WHERE k.competition_type='league' AND k.historical_division_level=1 AND m.match_date >= '2012-07-01'"""), c, parse_dates=["d"])
        idx = collections.defaultdict(list)
        for r in lm.itertuples(): idx[(r.country, r.d, r.hs, r.aws)].append(r)
        pairs = []
        for r in lg.itertuples():
            cand = idx.get((LEAGUES[r.competition_id], r.date, r.home_club_goals, r.away_club_goals), [])
            if len(cand) == 1: pairs += [(int(r.home_club_id), cand[0].h), (int(r.away_club_id), cand[0].a)]
        cmap = _votes(pairs, 5)
        om = pd.read_sql(text("""SELECT m.match_id, m.competition_id, s.start_year season, m.match_date d, m.home_team_id h, m.away_team_id a, m.home_score hs, m.away_score aws
                                 FROM matches m JOIN seasons s USING(season_id) JOIN data_sources ds ON ds.source_id=m.source_id WHERE ds.source_name='openfootball_cups'"""), c, parse_dates=["d"])
        oidx = collections.defaultdict(list)
        for r in om.itertuples(): oidx[(r.competition_id, r.d, r.hs, r.aws)].append(r)
        pairs = []
        for r in cg.itertuples():
            cand = oidx.get((comp_id[r.competition_id], r.date, r.home_club_goals, r.away_club_goals), [])
            if len(cand) == 1: pairs += [(int(r.home_club_id), cand[0].h), (int(r.away_club_id), cand[0].a)]
        for k, v in _votes(pairs, 2).items(): cmap.setdefault(k, v)
        # same competition and day, one side already mapped: the other side is the opponent of that club in the stored match (shoot-out goals make scores differ)
        oday = collections.defaultdict(list)
        for r in om.itertuples():
            for dd in (-1, 0, 1): oday[(r.competition_id, r.d + pd.Timedelta(days=dd))].append(r)
        for _ in range(2):
            pairs = []
            for r in cg.itertuples():
                cand = oday.get((comp_id[r.competition_id], r.date), [])
                th, ta = int(r.home_club_id), int(r.away_club_id)
                if th in cmap and ta not in cmap:
                    hit = [x for x in cand if x.h == cmap[th]]
                    if len(hit) == 1: pairs.append((ta, hit[0].a))
                elif ta in cmap and th not in cmap:
                    hit = [x for x in cand if x.a == cmap[ta]]
                    if len(hit) == 1: pairs.append((th, hit[0].h))
            for k, v in _votes(pairs, 1).items(): cmap.setdefault(k, v)
        stats["clubs mapped from shared games"] = len(cmap)
        # ---- 2) the rest by name (exact / normalised inside the country; never fuzzy)
        al = collections.defaultdict(list)
        for r in c.execute(text("SELECT club_id, alias FROM club_aliases")): al[r.club_id].append(r.alias)
        rows = list(c.execute(text("SELECT club_id, canonical_name, country FROM clubs")))
        cidx = build_index([(r.club_id, r.canonical_name, r.country, al.get(r.club_id, [])) for r in rows])
        names = collections.defaultdict(dict)
        for r in rows: names[r.country][r.club_id] = norm(r.canonical_name)
        tm_names = {}
        for r in cg.itertuples():
            for t, n in ((r.home_club_id, r.home_club_name), (r.away_club_id, r.away_club_name)):
                if isinstance(n, str): tm_names.setdefault(int(t), n)
        cores = collections.defaultdict(lambda: collections.defaultdict(set))       # country -> core name -> club ids
        for r in rows:
            for n in [r.canonical_name] + al.get(r.club_id, []): cores[r.country][core(n)].add(r.club_id)
        owned = collections.defaultdict(set)                                         # our club -> TM ids already mapped to it
        for t, o in cmap.items(): owned[o].add(t)
        created = 0
        def by_core(name, ctry, t):
            """Exact core-name match in the country (or across all countries when unknown); a club already tied to another Transfermarkt id is never reused."""
            k = core(name)
            if not k: return None
            pools = [cores[ctry]] if ctry else list(cores.values())
            hits = {i for p in pools for i in p.get(k, set())}
            if not hits and ctry:                                                     # 'Raith Rovers' -> 'Raith': existing core + a plain suffix word
                toks = k.split()
                for j in range(len(toks) - 1, 0, -1):
                    if set(toks[j:]) <= SUFFIX_OK: hits |= cores[ctry].get(" ".join(toks[:j]), set())
                for key, ids in cores[ctry].items():                                  # 'Hayes & Yeading' -> 'Hayes & Yeading United'
                    if key.startswith(k + " ") and set(key[len(k) + 1:].split()) <= SUFFIX_OK: hits |= ids
            hits = {i for i in hits if not (owned[i] - {t})}
            return next(iter(hits)) if len(hits) == 1 else None
        def club_for(t, comp):
            nonlocal created
            if t in cmap: return cmap[t]
            name = tm_names.get(t)
            if not name: return None
            ctry = COMPS[comp][2] if COMPS[comp][1] in ("domestic_cup", "league_cup") else tm_country.get(t)
            cid = None
            for target in (MANUAL_TM.get(name), name):                              # exact stored name (reviewed spelling first), unique
                if target and cid is None:
                    ex = {r.club_id for r in rows if r.canonical_name == target and (ctry is None or r.country == ctry)}
                    if len(ex) == 1 and not (owned[next(iter(ex))] - {t}): cid = next(iter(ex))
            if cid is None and ctry: cid, _ = resolve(name, ctry, cidx, None)
            if cid is None: cid = by_core(name, ctry, t)
            if cid is None and name not in DISTINCT:
                pool = names[ctry] if ctry else {i: n for d in names.values() for i, n in d.items()}
                best = process.extractOne(norm(name), pool, scorer=fuzz.token_sort_ratio) if pool else None
                if best and best[1] >= (FUZZY_CUT if ctry else FUZZY_CUT + 4): unmatched_clubs[(ctry or "?", name, pool[best[2]])] += 1; cmap[t] = None; return None
            if cid is None:
                ctry = ctry or "Unknown"
                cid = c.execute(text("INSERT INTO clubs(canonical_name,country) VALUES (:n,:c) RETURNING club_id"), {"n": name, "c": ctry}).scalar_one()
                c.execute(text("INSERT INTO club_aliases(club_id,alias,source_id,match_method,review_status) VALUES (:i,:a,:s,'created','auto') ON CONFLICT DO NOTHING"), {"i": cid, "a": name, "s": sid})
                names[ctry][cid] = norm(name); cores[ctry][core(name)].add(cid); cidx[(ctry, norm(name))] = cid; created += 1
            else:
                c.execute(text("INSERT INTO club_aliases(club_id,alias,source_id,match_method,review_status) VALUES (:i,:a,:s,'normalized','auto') ON CONFLICT DO NOTHING"), {"i": cid, "a": name, "s": sid})
            cmap[t] = cid; owned[cid].add(t); return cid
        # ---- 3) matches: attach to OpenFootball where that competition season exists there, otherwise insert
        have = {(r.competition_id, r.season) for r in om.itertuples()}
        byteams = collections.defaultdict(list)
        for r in om.itertuples(): byteams[(r.competition_id, r.h, r.a)].append(r)
        seasons = {}
        link = []                      # (match_id, our club id, manager name, date)
        for r in cg.sort_values("date").itertuples():
            comp = comp_id[r.competition_id]; y = int(r.season)
            h, a = club_for(int(r.home_club_id), r.competition_id), club_for(int(r.away_club_id), r.competition_id)
            if h is None or a is None: stats["skipped: club needs review"] += 1; continue
            stored = None
            if (comp, y) in have:
                near = [x for x in byteams.get((comp, h, a), []) if abs((x.d - r.date).days) <= 1]
                same = [x for x in near if x.hs == r.home_club_goals and x.aws == r.away_club_goals]
                hit = same if len(same) == 1 else near                                # Transfermarkt adds shoot-out goals: same teams + day is enough
                if len(hit) == 1: stored = int(hit[0].match_id); stats["matched to stored match"] += 1
                elif len(hit) > 1: stats["several stored matches, skipped"] += 1; continue
                elif byteams.get((comp, h, a)) or byteams.get((comp, a, h)):
                    stats["teams met in this season but on another day, skipped"] += 1; continue
                elif any(abs((x.d - r.date).days) <= 1 and (x.h in (h, a) or x.a in (h, a)) for x in oday.get((comp, r.date), [])):
                    stats["a club already has a stored match that day, skipped (club names differ)"] += 1; continue
                else: stats["missing from OpenFootball, added"] += 1
            if stored is not None: mid = stored
            else:
                if y not in seasons:
                    seasons[y] = c.execute(text("INSERT INTO seasons(season_name,start_year,end_year) VALUES (:n,:a,:b) ON CONFLICT (season_name) DO UPDATE SET season_name=EXCLUDED.season_name RETURNING season_id"),
                                           {"n": f"{y}-{str(y + 1)[2:]}", "a": y, "b": y + 1}).scalar_one()
                hs, as_ = int(r.home_club_goals), int(r.away_club_goals)
                st = SHOOTOUT_NOTE if may_include_shootout(r.round_c, r.round, hs, as_) else None
                mid = c.execute(text("""INSERT INTO matches(match_date,competition_id,season_id,round,home_team_id,away_team_id,home_score,away_score,match_status,source_id,source_key)
                    VALUES (:d,:c,:s,:rd,:h,:a,:hs,:as_,:st,:sid,:k) ON CONFLICT (source_id,source_key) DO NOTHING RETURNING match_id"""),
                    {"d": r.date.date(), "c": comp, "s": seasons[y], "rd": r.round_c, "h": h, "a": a, "hs": hs, "as_": as_, "st": st, "sid": sid, "k": f"tm|{r.game_id}"}).scalar()
                stats["scores that may include a shoot-out"] += st is not None
                if mid is None: continue
                stats["new matches"] += 1
            for club, mgr in ((h, r.home_club_manager_name), (a, r.away_club_manager_name)):
                if isinstance(mgr, str) and mgr.strip(): link.append((mid, club, mgr.strip(), r.date))
        stats["clubs created"] = created
        # ---- 4) date-window attribution for the new matches (same rules as every other match), then VERIFIED managers from the file
        attribute_cups(c, sid)
        ex = pd.read_sql(text("SELECT manager_id, canonical_name n FROM managers UNION SELECT manager_id, alias FROM manager_aliases"), c)
        by_name = collections.defaultdict(set)
        for r in ex.itertuples(): by_name[person_key(r.n)].add(int(r.manager_id))
        ap = pd.read_sql(text("SELECT manager_id, club_id, start_date s, end_date e FROM manager_appointments WHERE role <> 'assistant'"), c, parse_dates=["s", "e"])
        apx = collections.defaultdict(list)
        for r in ap.itertuples(): apx[(int(r.manager_id), int(r.club_id))].append((r.s, r.e))
        yr = pd.Timedelta(days=365); month = pd.Timedelta(days=30)
        busy = collections.defaultdict(list)                                         # manager -> (date, club) of named / definite league matches
        for r in c.execute(text("""SELECT mm.manager_id, m.match_date, mm.club_id FROM match_managers mm JOIN matches m USING(match_id) JOIN competitions k USING(competition_id)
                                   WHERE k.competition_type='league' AND mm.attribution_confidence IN ('VERIFIED','HIGH','MEDIUM')""")):
            busy[int(r.manager_id)].append((pd.Timestamp(r.match_date), int(r.club_id)))
        def elsewhere(mid, club, d):
            return any(abs((dd - d).days) <= 30 and cc != club for dd, cc in busy.get(mid, []))
        dob = {int(m): pd.Timestamp(b) for m, b in c.execute(text("SELECT manager_id, date_of_birth FROM managers WHERE date_of_birth IS NOT NULL"))}
        span = {}                                                                     # manager -> (first, last) known activity (appointments + definite matches)
        for (m, _), v in apx.items():
            for s_, e_ in v:
                for t in (s_, e_):
                    if pd.notna(t): f, l = span.get(m, (t, t)); span[m] = (min(f, t), max(l, t))
        for m, v in busy.items():
            for t, _ in v: f, l = span.get(m, (t, t)); span[m] = (min(f, t), max(l, t))
        def wrong_era(mid, d):
            """name-only match to someone who was too young/old, or whose known career is 10+ years away (e.g. a 1970s manager for a 2016 match)"""
            b = dob.get(mid)
            if b is not None and not (25 <= (d - b).days / 365.25 <= 78): return True
            f, l = span.get(mid, (None, None))
            return f is not None and (d > l + 10 * yr or d < f - 10 * yr)
        def pick(name, club, d):
            cands = by_name.get(person_key(name), set())
            near = [m for m in cands if any((pd.isna(s) or s <= d + yr) and (pd.isna(e) or e >= d - yr) for s, e in apx.get((m, club), []))]
            if len(near) == 1: return near[0]
            if len(cands) == 1:                                                       # name only: never someone managing another club that month, or from another era
                g = next(iter(cands))
                if not elsewhere(g, club, d) and not wrong_era(g, d): return g
            return None
        out = []
        for mid, club, name, d in link:
            g = pick(name, club, d)
            if g is None: unmatched_mgr[name] += 1; continue
            out.append(dict(m=mid, c=club, g=g, s=sid))
        pairs = [dict(m=o["m"], c=o["c"]) for o in out]                               # the named manager replaces the date-window guess for that side
        for i in range(0, len(pairs), 5000):
            c.execute(text("DELETE FROM match_managers WHERE match_id=:m AND club_id=:c AND attribution_confidence <> 'VERIFIED'"), pairs[i:i + 5000])
        for i in range(0, len(out), 5000):
            c.execute(text("""INSERT INTO match_managers(match_id,club_id,manager_id,appointment_id,attribution_confidence,attribution_source,attribution_method)
                VALUES (:m,:c,:g,NULL,'VERIFIED',:s,'source_match_record') ON CONFLICT DO NOTHING"""), out[i:i + 5000])
        stats["VERIFIED team-matches"] = len(out); stats["team-matches with an unknown manager name"] = sum(unmatched_mgr.values())
        # ---- 5) winners from the final for competitions without a Wikipedia finals list (super cups, other domestic cups); drawn finals are left out
        fin = pd.read_sql(text("""SELECT m.match_id, m.competition_id, m.season_id, m.match_date, m.home_team_id h, m.away_team_id a, m.home_score hs, m.away_score aws, k.competition_name
            FROM matches m JOIN competitions k USING(competition_id) WHERE m.source_id=:s AND m.round='Final'"""), c, params={"s": sid}, parse_dates=["match_date"])
        n = 0
        for (comp, sea), g in fin.groupby(["competition_id", "season_id"]):
            if g.competition_name.iloc[0] in WIKI_LISTS or len(g) != 1: continue
            r = g.iloc[0]
            if r.hs == r.aws: stats["finals drawn (winner not in the file)"] += 1; continue
            win = int(r.h if r.hs > r.aws else r.a)
            mg = [x[0] for x in c.execute(text("SELECT DISTINCT manager_id FROM match_managers WHERE match_id=:m AND club_id=:k AND attribution_confidence IN ('VERIFIED','HIGH','MEDIUM')"), {"m": int(r.match_id), "k": win})]
            c.execute(text("INSERT INTO trophies(manager_id,club_id,competition_id,season_id,achievement,source_id) VALUES (:g,:k,:c,:s,'Winner (final in match data)',:sid)"),
                      {"g": mg[0] if len(mg) == 1 else None, "k": win, "c": int(comp), "s": int(sea), "sid": sid}); n += 1
        stats["trophies from finals"] = n
        derive_finals(c)                                                              # OpenFootball finals: manager credit can now use the named managers
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "tm_cup_unmatched_clubs.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["country", "name_in_transfermarkt", "closest_existing_club", "games"])
        for (ctry, nm, close), k in sorted(unmatched_clubs.items(), key=lambda x: -x[1]): w.writerow([ctry, nm, close, k])
    with open(OUT / "tm_cup_unmatched_managers.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["manager_name_in_transfermarkt", "team_matches"])
        for nm, k in unmatched_mgr.most_common(): w.writerow([nm, k])
    print(dict(stats))

if __name__ == "__main__": main()
