"""Players: search, player pages, club-season squads and a manager's players (signings, youth debuts, most used).
Reads the tables built by research/tier_translation/player_tables.py and value_tables.py (Transfermarkt export, research/tier_translation/out/).
Money is shown nominal and in 2025 football-market euros (football price index)."""
import difflib, math, pathlib, re, unicodedata
import numpy as np, pandas as pd
from fastapi import HTTPException

OUT = pathlib.Path(__file__).resolve().parent.parent / "research/tier_translation/out"
_cache = {}
FILES = {"profiles": ("players_profile.csv.gz", ["date_of_birth", "contract_expiration_date", "first_app", "last_app", "peak_date"]),
         "seasons": ("player_seasons.csv.gz", []), "managers": ("player_managers.csv.gz", ["first", "last"]),
         "signings": ("manager_signings.csv.gz", ["transfer_date"]), "debuts": ("manager_debuts.csv.gz", ["date"]),
         "values": ("player_values.csv.gz", ["date"]), "transfers": ("transfers_enriched.csv.gz", ["transfer_date"])}

OTHER = "Other team"  # a Transfermarkt team id missing from its clubs list: national sides at tournaments, small clubs in cup or qualifying games

def club_list(v):
    if not isinstance(v, str): return OTHER
    out = []
    for tok in v.split("|"):
        tok = OTHER if tok.strip().isdigit() else tok.strip()
        if tok and tok not in out: out.append(tok)
    return ", ".join(out)

def fold(v):
    """lower case without accents, so 'aguero' finds Agüero and 'muller' finds Müller"""
    v = unicodedata.normalize("NFKD", str(v or "")).replace("ß", "ss").replace("ø", "o").replace("Ø", "o").replace("ł", "l").replace("đ", "d").replace("ı", "i")
    return "".join(ch for ch in v if not unicodedata.combining(ch)).lower()

def label(y): return f"{int(y)}-{str(int(y) + 1)[2:]}"

def register(app, D, clean):
    def t(name):
        if name not in _cache:
            f, dates = FILES[name]; p = OUT / f
            if not p.exists(): p = OUT.parent / f
            _cache[name] = pd.read_csv(p, parse_dates=dates, low_memory=False) if p.exists() else None
            if name == "profiles" and _cache[name] is not None:
                P = _cache[name]; today = pd.Timestamp.today()
                P["age"] = ((today - P.date_of_birth).dt.days / 365.25).round(1)
                P["search"] = P.name.fillna("").map(fold)
                # retired players: Transfermarkt's "current club" can be stale, so use the club of their last season in the data
                S = t("seasons")
                if S is not None:
                    last = S[S.club_id.notna()].sort_values(["season", "minutes"]).groupby("player_id").tail(1).set_index("player_id")
                    old = P.last_app < P.last_app.max() - pd.Timedelta(days=400)
                    lc, lid = P.player_id.map(last.club), P.player_id.map(last.club_id)
                    P.loc[old & lc.notna(), "current_club"] = lc; P.loc[old & lid.notna(), "current_our_club_id"] = lid
                _cache[name] = P.set_index("player_id", drop=False)
        return _cache[name]

    def num(v, d=2):
        return None if v is None or (isinstance(v, float) and math.isnan(v)) or pd.isna(v) else round(float(v), d)

    def mname():
        if "mname" not in _cache: _cache["mname"] = D.managers().set_index("manager_id").canonical_name
        return _cache["mname"]

    @app.get("/api/players")
    def players(q: str = "", position: str = "", nat: str = "", club: str = "", age_min: float = 0, age_max: float = 0, value_min: float = 0, active: bool = False,
                sort: str = "value", dir: str = "desc", limit: int = 60, offset: int = 0):
        P = t("profiles")
        if P is None: return {"available": False}
        m = P[P.apps.fillna(0) > 0]  # profiles with no game in the data (only a Transfermarkt page) are left out of the list
        close = []; exact = m.index
        if "tokens" not in _cache: _cache["tokens"] = sorted({w for n in P.search for w in n.split() if len(w) > 2})
        for w in fold(q).split():
            hit = m[m.search.str.contains(w, regex=False)]; exact = exact.intersection(hit.index)
            if len(hit) < 3 and len(w) > 3:  # likely a typo: add the closest name parts ("roony" finds Rooney, "haland" Haaland)
                near = [x for x in difflib.get_close_matches(w, _cache["tokens"], n=6, cutoff=0.75) if x != w]
                if near:
                    extra = m[m.search.str.contains("|".join(r"\b" + re.escape(x) + r"\b" for x in near), regex=True)]
                    close += [x for x in near if extra.search.str.contains(r"\b" + re.escape(x) + r"\b", regex=True).any()]
                    hit = m[m.index.isin(hit.index) | m.index.isin(extra.index)]
            m = hit
        if position: m = m[(m.position == position) | (m.sub_position == position)]
        if nat: m = m[m.country_of_citizenship.fillna("").str.contains(nat, case=False, regex=False)]
        if club: m = m[m.current_club.fillna("").str.contains(club, case=False, regex=False)]
        if age_min: m = m[m.age >= age_min]
        if age_max: m = m[m.age <= age_max]
        if value_min: m = m[m.market_value_in_eur.fillna(0) >= value_min * 1e6]
        if active: m = m[m.last_app >= m.last_app.max() - pd.Timedelta(days=400)]
        key = {"value": "market_value_in_eur", "peak": "peak_value_market_2025", "apps": "apps", "goals": "goals", "age": "age", "name": "name"}.get(sort, "market_value_in_eur")
        if q.strip():
            # name search: names where every word starts a name part, or a close spelling, come first; then plain substrings ("haland" -> Haaland before Michalandreas)
            starts = m.search.map(lambda n: all(re.search(r"\b" + re.escape(w), n) for w in fold(q).split()))
            tier = np.where(starts | ~m.index.isin(exact), 0, 1)
            if sort == "value": key = "highest_market_value_in_eur"  # rank by career peak so retired stars come first (nominal: ordering only)
            m = m.assign(_tier=tier).sort_values(["_tier", key], ascending=[True, dir == "asc"], na_position="last")
        else:
            m = m.sort_values(key, ascending=(dir == "asc"), na_position="last")
        rows = [dict(player_id=int(r.player_id), name=r.name, position=r.position, sub_position=r.sub_position, nationality=r.country_of_citizenship, age=num(r.age, 1),
                     club=r.current_club, club_id=(None if pd.isna(r.current_our_club_id) else int(r.current_our_club_id)), value=num(r.market_value_in_eur, 0),
                     peak_market_2025=num(r.peak_value_market_2025, 0), peak=num(r.highest_market_value_in_eur, 0), peak_year=(None if pd.isna(r.peak_date) else int(r.peak_date.year)), apps=(None if pd.isna(r.apps) else int(r.apps)), goals=(None if pd.isna(r.goals) else int(r.goals)),
                     last_app=(None if pd.isna(r.last_app) else str(r.last_app)[:10])) for r in m.iloc[offset:offset + limit].itertuples()]
        return clean(dict(available=True, total=int(len(m)), rows=rows, close_to=close,
                          positions=sorted({p for p in P.sub_position.dropna().unique()} | {p for p in P.position.dropna().unique() if p != "Missing"})))

    @app.get("/api/player/{pid}")
    def player(pid: int):
        P = t("profiles")
        if P is None: return {"available": False}
        if pid not in P.index: raise HTTPException(404, "No such player")
        r = P.loc[pid]
        V = t("values"); v = V[V.player_id == pid].sort_values("date")
        T = t("transfers"); tr = T[(T.player_id == pid) & ~T.future_dated.astype(bool)].sort_values("transfer_date", ascending=False)
        S = t("seasons"); s = S[S.player_id == pid].sort_values(["season", "minutes"], ascending=[False, False])
        PM = t("managers"); pm = PM[PM.player_id == pid].sort_values("minutes", ascending=False)
        mn = mname()
        cn = D.clubs().set_index("club_id").canonical_name
        return clean(dict(available=True,
            info=dict(player_id=pid, name=r["name"], position=r.position, sub_position=r.sub_position, foot=r.foot, height=num(r.height_in_cm, 0), nationality=r.country_of_citizenship,
                      born=str(r.date_of_birth)[:10] if pd.notna(r.date_of_birth) else None, birthplace=r.country_of_birth, age=num(r.age, 1), caps=num(r.international_caps, 0),
                      club=r.current_club, club_id=(None if pd.isna(r.current_our_club_id) else int(r.current_our_club_id)),
                      contract=str(r.contract_expiration_date)[:10] if pd.notna(r.contract_expiration_date) else None,
                      value=num(r.market_value_in_eur, 0), peak=num(r.highest_market_value_in_eur, 0), peak_market_2025=num(r.peak_value_market_2025, 0),
                      peak_date=str(r.peak_date)[:10] if pd.notna(r.peak_date) else None, apps=num(r.apps, 0), goals=num(r.goals, 0), assists=num(r.assists, 0), minutes=num(r.minutes, 0),
                      first_app=str(r.first_app)[:10] if pd.notna(r.first_app) else None, last_app=str(r.last_app)[:10] if pd.notna(r.last_app) else None),
            values=[dict(date=str(x.date)[:10], value=num(x.market_value_in_eur, 0), market_2025=num(x.value_market_2025, 0)) for x in v.itertuples()],
            transfers=[dict(date=str(x.transfer_date)[:10], season=x.transfer_season, from_club=x.from_club_name, to_club=x.to_club_name,
                            from_id=(None if pd.isna(x.from_our_club_id) else int(x.from_our_club_id)), to_id=(None if pd.isna(x.to_our_club_id) else int(x.to_our_club_id)),
                            fee=num(x.transfer_fee, 0), fee_known=bool(x.fee_known), fee_market_2025=num(x.fee_market_2025, 0), value=num(x.market_value_in_eur, 0)) for x in tr.itertuples()],
            seasons=[dict(season=int(x.season), label=label(x.season), club=x.club if isinstance(x.club, str) else (cn.get(x.club_id) or OTHER), club_id=(None if pd.isna(x.club_id) else int(x.club_id)),
                          apps=int(x.apps), starts=int(x.starts), minutes=int(x.minutes), goals=int(x.goals), assists=int(x.assists), league_apps=int(x.league_apps), league_minutes=int(x.league_minutes),
                          cup_apps=int(x.cup_apps), europe_apps=int(x.europe_apps), age=num(x.age, 1), value=num(x.value, 0)) for x in s.itertuples()],
            managers=[dict(manager_id=int(x.manager_id), name=mn.get(x.manager_id), games=int(x.games), starts=int(x.starts), minutes=int(x.minutes), goals=int(x.goals), assists=int(x.assists),
                           first=str(x.first)[:10], last=str(x.last)[:10], clubs=club_list(x.clubs)) for x in pm.itertuples()]))

    @app.get("/api/club/{cid}/season/{season}/squad")
    def squad(cid: int, season: int):
        S = t("seasons"); P = t("profiles")
        if S is None or P is None: return {"available": False}
        s = S[(S.club_id == cid) & (S.season == season)].sort_values("minutes", ascending=False)
        T = t("transfers"); m = T.transfer_date.dt.month
        ws = np.where(m >= 6, T.transfer_date.dt.year, T.transfer_date.dt.year - 1)
        tin = T[(T.to_our_club_id == cid) & (ws == season) & ~T.future_dated.astype(bool)]; tout = T[(T.from_our_club_id == cid) & (ws == season) & ~T.future_dated.astype(bool)]
        def row(x):
            p = P.loc[x.player_id] if x.player_id in P.index else None
            return dict(player_id=int(x.player_id), name=(p["name"] if p is not None else None), position=(p.sub_position if p is not None else None), age=num(x.age, 1),
                        apps=int(x.apps), starts=int(x.starts), minutes=int(x.minutes), goals=int(x.goals), assists=int(x.assists), league_apps=int(x.league_apps), value=num(x.value, 0))
        mv = lambda d: [dict(player_id=int(x.player_id), name=x.player_name, date=str(x.transfer_date)[:10], club=(x.from_club_name if d == "in" else x.to_club_name),
                             fee=num(x.transfer_fee, 0), fee_known=bool(x.fee_known), value=num(x.market_value_in_eur, 0)) for x in (tin if d == "in" else tout).sort_values("transfer_date").itertuples()]
        return clean(dict(available=True, season=season, label=label(season), players=[row(x) for x in s.itertuples()], arrivals=mv("in"), departures=mv("out"),
                          spent=num(tin.transfer_fee.sum(), 0), received=num(tout.transfer_fee.sum(), 0)))

    @app.get("/api/manager/{mid}/players")
    def manager_players(mid: int, limit: int = 25):
        PM = t("managers"); P = t("profiles")
        if PM is None or P is None: return {"available": False}
        used = PM[PM.manager_id == mid].sort_values("minutes", ascending=False)
        Sg = t("signings"); sg = Sg[Sg.manager_id == mid].sort_values("transfer_date", ascending=False)
        Db = t("debuts"); db = Db[Db.manager_id == mid].sort_values("date", ascending=False)
        nm = lambda pid: P.name.get(pid) if pid in P.index else None
        paid = sg[sg.transfer_fee.fillna(0) > 0]
        summ = dict(players=int(len(used)), signings=int(len(sg)), paid_signings=int(len(paid)), fees=num(paid.transfer_fee.sum(), 0), fees_market_2025=num(paid.fee_market_2025.sum(), 0),
                    median_growth_1y=num(sg.growth_1y.dropna().median(), 3), growth_n=int(sg.growth_1y.notna().sum()), debuts=int(len(db)))
        return clean(dict(available=True, summary=summ,
            most_used=[dict(player_id=int(x.player_id), name=nm(x.player_id), games=int(x.games), starts=int(x.starts), minutes=int(x.minutes), goals=int(x.goals), assists=int(x.assists),
                            first=str(x.first)[:10], last=str(x.last)[:10], clubs=club_list(x.clubs)) for x in used.head(limit).itertuples()],
            signings=[dict(player_id=int(x.player_id), name=x.player_name, date=str(x.transfer_date)[:10], season=int(x.season), from_club=x.from_club_name, to_club=x.to_club_name,
                           fee=num(x.transfer_fee, 0), fee_known=bool(x.fee_known), fee_market_2025=num(x.fee_market_2025, 0), value=num(x.market_value_in_eur, 0),
                           value_1y=num(x.value_1y, 0), growth_1y=num(x.growth_1y, 3)) for x in sg.itertuples()],
            debuts=[dict(player_id=int(x.player_id), name=nm(x.player_id), date=str(x.date)[:10], club=x.club, club_id=(None if pd.isna(x.club_id) else int(x.club_id)), age=num(x.age, 1),
                         peak_market_2025=num(P.peak_value_market_2025.get(x.player_id), 0) if x.player_id in P.index else None) for x in db.itertuples()]))
