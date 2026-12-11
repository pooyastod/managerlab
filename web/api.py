"""JSON API for the dashboard (FastAPI). Reuses app/data.py and analytics/stats.py; no Streamlit needed.
Run: python3 -m uvicorn web.api:app --port 8504"""
import os, sys, pathlib, math, datetime as dt
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from web import _shim; _shim.install()
import numpy as np, pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import app.data as D
from analytics import stats as S

app = FastAPI(title="Manager Analytics")

@app.middleware("http")
async def no_cache(request, call_next):
    r = await call_next(request)
    if not request.url.path.startswith("/api"): r.headers["Cache-Control"] = "no-cache"
    return r
STATIC = pathlib.Path(__file__).resolve().parent / "static"
ORDER = ["VERIFIED", "HIGH", "MEDIUM", "LOW", "UNASSIGNED"]
RANK = {"UNASSIGNED": 0, "UNKNOWN": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "VERIFIED": 4}
PRESETS = {"high": ["VERIFIED", "HIGH"], "medium": ["VERIFIED", "HIGH", "MEDIUM"], "low": ["VERIFIED", "HIGH", "MEDIUM", "LOW"]}

def clean(o):
    if isinstance(o, dict): return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)): return [clean(v) for v in o]
    if isinstance(o, (np.integer,)): return int(o)
    if isinstance(o, (np.floating, float)): return None if (math.isnan(o) or math.isinf(o)) else float(o)
    if isinstance(o, (pd.Timestamp, dt.date, dt.datetime)): return None if pd.isna(o) else str(o)[:10]
    if o is pd.NaT or o is pd.NA: return None
    return o

from web import competitions as _comp
_comp.register(app, D, clean)
from web import research as _res
_res.register(app, D, clean)
from web import players as _pl
_pl.register(app, D, clean)
_cache = {}
def tm() -> pd.DataFrame:
    """Team-matches, one row per (match, club): best attribution kept; level UNASSIGNED when none."""
    if "tm" not in _cache:
        t = D.team_matches().copy()
        t["level"] = t.confidence.fillna("UNASSIGNED").replace({"UNKNOWN": "UNASSIGNED"})
        t["rk"] = t.level.map(RANK)
        t = t.sort_values(["match_id", "club_id", "rk"], ascending=[True, True, False]).drop_duplicates(["match_id", "club_id"])
        t = S.prep(t.assign(date=pd.to_datetime(t.date)))
        o = D.odds()
        if len(o):
            t = t.merge(o, on="match_id", how="left")
            pw = np.where(t.is_home, t.p_home, t.p_away)
            t["xpts"] = 3 * pw + t.p_draw                                             # expected points from the pre-match odds
            t = t.drop(columns=["p_home", "p_draw", "p_away"])
        _cache["tm"] = t
    return _cache["tm"]

def cup_tm() -> pd.DataFrame:
    """Cup and European team-matches, one row per (match, club), best attribution kept (same rules as tm())."""
    if "ctm" not in _cache:
        t = D.cup_team_matches().copy()
        if t.empty: _cache["ctm"] = t; return t
        t["level"] = t.confidence.fillna("UNASSIGNED").replace({"UNKNOWN": "UNASSIGNED"}); t["rk"] = t.level.map(RANK)
        t = t.sort_values(["match_id", "club_id", "rk"], ascending=[True, True, False]).drop_duplicates(["match_id", "club_id"])
        t["date"] = pd.to_datetime(t.date); t["res"] = np.where(t.gf > t.ga, "W", np.where(t.gf < t.ga, "L", "D"))
        _cache["ctm"] = t
    return _cache["ctm"]

def scope(df, country="All", tier="all", s0=None, s1=None):
    if country and country != "All": df = df[df.country == country]
    if tier == "top": df = df[df.tier == 1]
    elif tier == "lower": df = df[df.tier > 1]
    if s0: df = df[df.season >= int(s0)]
    if s1: df = df[df.season <= int(s1)]
    return df

def shares(df):
    n = len(df); c = df.level.value_counts()
    return {k: int(c.get(k, 0)) for k in ORDER}, n

@app.post("/api/refresh")
def refresh():
    _cache.clear(); _comp._cache.clear(); _res._cache.clear(); D.engine.clear() if hasattr(D.engine, "clear") else None
    for f in (D.matches, D.cup_matches, D.cup_team_matches, D.attributions, D.appointments, D.appointments_raw, D.managers, D.clubs, D.team_matches, D.trophies, D.finishes, D.odds):
        if hasattr(f, "clear"): f.clear()
    return {"ok": True}

@app.get("/api/meta")
def meta():
    t = tm()
    return clean({"countries": sorted(t.country.dropna().unique()), "seasons": [int(t.season.min()), int(t.season.max())]})

@app.get("/api/overview")
def overview(country: str = "All", tier: str = "all", s0: int = 0, s1: int = 0, levels: str = "medium"):
    t = scope(tm(), country, tier, s0, s1); allowed = PRESETS.get(levels, PRESETS["medium"])
    counts, n = shares(t); assigned = sum(counts[k] for k in allowed)
    pct = lambda x: round(100 * x / n, 1) if n else 0
    # per season shares (scope without season filter so the chart keeps its history)
    base = scope(tm(), country, tier)
    g = base.groupby(["season", "level"]).size().unstack(fill_value=0).reindex(columns=ORDER, fill_value=0)
    tot = g.sum(axis=1)
    by_season = [dict(season=int(s), total=int(tot[s]), cover=round(100 * g.loc[s, allowed].sum() / tot[s], 1), verified=round(100 * g.loc[s, "VERIFIED"] / tot[s], 1), unassigned=round(100 * g.loc[s, "UNASSIGNED"] / tot[s], 1)) for s in g.index if tot[s]]
    # countries
    cc = scope(tm(), "All", tier, s0, s1)
    ctry = cc.groupby("country").apply(lambda x: pd.Series({"n": len(x), "cover": 100 * x.level.isin(allowed).mean()}), include_groups=False).sort_values("cover", ascending=False)
    countries = [dict(country=k, n=int(r.n), cover=round(r.cover, 1)) for k, r in ctry.iterrows()]
    # top managers
    a = t[t.level.isin(allowed) & t.manager_id.notna()]
    mg = D.managers().set_index("manager_id")
    top = a.groupby("manager_id").agg(matches=("match_id", "size"), ppg=("pts", "mean"), win=("res", lambda x: 100 * (x == "W").mean()), club=("club", lambda x: x.value_counts().index[0]), first=("date", "min"), last=("date", "max")).sort_values("matches", ascending=False).head(8)
    top_m = [dict(manager_id=int(i), name=mg.canonical_name.get(i), photo=(mg["image"].get(i) if "image" in mg else None), nationality=mg.nationality.get(i), club=r.club, matches=int(r.matches), ppg=round(r.ppg, 2), win=round(r.win, 1), first=str(r["first"])[:4], last=str(r["last"])[:4]) for i, r in top.iterrows()]
    # ages: age at the manager's first attributed match in the selection
    fa = a.groupby("manager_id").date.min().rename("first").reset_index().merge(mg[["date_of_birth", "nationality"]].reset_index(), on="manager_id")
    dob = pd.to_datetime(fa.date_of_birth, errors="coerce"); age = (fa["first"] - dob).dt.days / 365.25
    bins = [("Under 35", 0, 35), ("35-44", 35, 45), ("45-54", 45, 55), ("55 and over", 55, 200)]
    ages = [dict(label=l, n=int(((age >= lo) & (age < hi)).sum())) for l, lo, hi in bins]
    ages.append(dict(label="Unknown", n=int(age.isna().sum())))
    nat = fa.nationality.fillna("Unknown").str.split("/").str[0].value_counts().head(6)
    allm = D.managers()
    return clean(dict(
        total=n, counts=counts, assigned=assigned, cover=pct(assigned), verified=pct(counts["VERIFIED"]), unassigned=pct(counts["UNASSIGNED"]),
        by_season=by_season, countries=countries, top_managers=top_m, ages=ages, nationalities=[dict(label=k, n=int(v)) for k, v in nat.items()],
        managers=int(a.manager_id.nunique()), clubs=int(t.club_id.nunique()), matches=int(t.match_id.nunique()),
        profile=dict(dob=round(100 * fa.date_of_birth.notna().mean(), 1) if len(fa) else 0, nationality=round(100 * fa.nationality.notna().mean(), 1) if len(fa) else 0,
                     photo=round(100 * allm[allm.manager_id.isin(fa.manager_id)]["image"].notna().mean(), 1) if "image" in allm and len(fa) else 0)))

def _mgr_counts(levels):
    key = ("mgr_counts", levels)
    if key not in _cache:
        t = tm(); allowed = PRESETS.get(levels, PRESETS["medium"]); a = t[t.level.isin(allowed) & t.manager_id.notna()]
        cnt = a.groupby(["manager_id", "manager"]).agg(matches=("match_id", "size"), ppg=("pts", "mean"), first=("date", "min"), last=("date", "max")).reset_index()
        top = a.groupby(["manager_id", "club"]).size().reset_index(name="n").sort_values("n").drop_duplicates("manager_id", keep="last").set_index("manager_id").club
        cnt["club"] = cnt.manager_id.map(top)
        from web.players import fold
        cnt["search"] = cnt.manager.fillna("").map(fold)
        mg = D.managers().set_index("manager_id")
        cnt["nationality"] = cnt.manager_id.map(mg.nationality)
        cnt["photo"] = cnt.manager_id.map(mg["image"]) if "image" in mg else None
        _cache[key] = cnt.sort_values("matches", ascending=False)
    return _cache[key]

@app.get("/api/managers")
def managers(q: str = "", levels: str = "medium", limit: int = 60):
    from web.players import fold
    cnt = _mgr_counts(levels)
    for w in fold(q).split():  # accents ignored: "jurgen" finds Jürgen
        cnt = cnt[cnt.search.str.contains(w, regex=False)]
    cnt = cnt.head(limit)
    return clean([dict(manager_id=int(r.manager_id), name=r.manager, matches=int(r.matches), ppg=round(r.ppg, 2), club=r.club, first=str(r["first"])[:4], last=str(r["last"])[:4],
                       nationality=r.nationality, photo=r.photo) for _, r in cnt.iterrows()])

@app.get("/api/manager/{mid}")
def manager(mid: int, levels: str = "medium"):
    mg = D.managers(); r = mg[mg.manager_id == mid]
    if r.empty: raise HTTPException(404, "No such manager")
    r = r.iloc[0]; allowed = PRESETS.get(levels, PRESETS["medium"])
    d = tm(); d = d[(d.manager_id == mid) & d.level.isin(allowed)]
    s = S.summarize(d) if len(d) else dict(matches=0)
    by_club = S.grouped(d, ["club"]) if len(d) else pd.DataFrame()
    by_season = S.grouped(d, ["season"]) if len(d) else pd.DataFrame()
    ap = D.appointments().query("manager_id == @mid").sort_values("start_date")
    cups = []; ct = cup_tm()
    if len(ct):
        c = ct[(ct.manager_id == mid) & ct.level.isin(allowed)]
        for comp, g in c.groupby("competition"):
            w, dr, l = int((g.res == "W").sum()), int((g.res == "D").sum()), int((g.res == "L").sum())
            cups.append(dict(competition=comp, matches=len(g), wins=w, draws=dr, losses=l, win=round(100 * w / len(g), 1), first=int(g.season.min()), last=int(g.season.max()), seasons=int(g.season.nunique())))
        cups.sort(key=lambda x: -x["matches"])
    tr = D.trophies(); tr = tr[tr.manager_id == mid].sort_values("season")
    trophies = [dict(season=int(x.season), club=x.club, competition=("League title" if str(x.achievement).startswith("League champion") else x.competition), country=x.country) for x in tr.itertuples()]
    dob = pd.to_datetime(r.date_of_birth, errors="coerce")
    age = int((d.date.min() - dob).days // 365.25) if len(d) and pd.notna(dob) else None
    return clean(dict(
        info=dict(manager_id=mid, name=r.canonical_name, dob=r.date_of_birth, nationality=r.nationality, wikidata=r.wikidata_id, photo=r.get("image"), photo_page=r.get("image_page"), age_at_first=age, age_today=_age(r.date_of_birth, pd.Timestamp.today())),
        cups=cups, trophies=trophies, stats=s, reliability=S.reliability(s) if len(d) else "No attributed matches at this level.",
        by_club=by_club.sort_values("matches", ascending=False).to_dict("records") if len(by_club) else [],
        by_season=by_season.sort_values("season").to_dict("records") if len(by_season) else [],
        club_seasons=[dict(club_id=int(k[0]), club=k[1], season=int(k[2]), matches=len(g), ppg=round(g.pts.mean(), 2)) for k, g in d.groupby(["club_id", "club", "season"])][::-1] if len(d) else [],
        appointments=[dict(club=x.club, start=x.start_date, end=x.end_date, start_prec=getattr(x, "start_precision", None), end_prec=getattr(x, "end_precision", None), role=x.role, confidence=x.confidence, source=x.source, age_start=_age(r.date_of_birth, x.start_date), age_end=_age(r.date_of_birth, x.end_date)) for x in ap.itertuples()], dob_approx=_approx(mid)))


# ---------- club season page ----------
def _progression(country, tier, season, club_id):
    """League position after each of the club's matches (k-th match of every club, so the table is comparable). Same points rules as the derived tables."""
    m = D.matches(); m = m[(m.country == country) & (m.tier == tier) & (m.season == season)].drop_duplicates(["date", "home_id", "away_id"])
    if m.empty: return [], 0, False
    wp = S.win_points(country, season)
    long = pd.concat([m.assign(team=m.home_id, gf=m.hs, ga=m.as_), m.assign(team=m.away_id, gf=m.as_, ga=m.hs)]).sort_values(["team", "date"])
    long["pts"] = np.where(long.gf > long.ga, wp, np.where(long.gf == long.ga, 1, 0)); long["gd"] = long.gf - long.ga
    long["k"] = long.groupby("team").cumcount() + 1
    for c in ("pts", "gd", "gf"): long["c" + c] = long.groupby("team")[c].cumsum()
    mine = long[long.team == club_id]
    if mine.empty: return [], 0, False
    n = long.team.nunique(); played = long.groupby("team").size(); complete = bool((played == 2 * (n - 1)).all())
    out = []
    for g in range(1, int(mine.k.max()) + 1):
        snap = long[long.k <= g].sort_values("k").groupby("team").last()
        snap = snap.sort_values(["cpts", "cgd", "cgf"], ascending=False).reset_index()
        pos = int(snap.index[snap.team == club_id][0]) + 1
        r = mine[mine.k == g].iloc[0]
        out.append(dict(g=g, date=str(r.date)[:10], position=pos, points=int(r.cpts), gd=int(r.cgd), result=("W" if r.gf > r.ga else "D" if r.gf == r.ga else "L"), score=f"{int(r.gf)}-{int(r.ga)}", opponent=None))
    return out, n, complete

def _since_table(country, tier, season, club_id, since, until=None):
    """League table built only from matches on/after `since` (the new manager's first match): where the club ranks on points earned from then on."""
    m = D.matches(); m = m[(m.country == country) & (m.tier == tier) & (m.season == season) & (m.date >= pd.Timestamp(since)) & (m.date <= pd.Timestamp(until if until is not None else '2100-01-01'))].drop_duplicates(["date", "home_id", "away_id"])
    if m.empty: return None
    wp = S.win_points(country, season)
    long = pd.concat([m.assign(team=m.home_id, gf=m.hs, ga=m.as_), m.assign(team=m.away_id, gf=m.as_, ga=m.hs)])
    long["pts"] = np.where(long.gf > long.ga, wp, np.where(long.gf == long.ga, 1, 0)); long["gd"] = long.gf - long.ga
    t = long.groupby("team").agg(played=("pts", "size"), pts=("pts", "sum"), gd=("gd", "sum"), gf=("gf", "sum")).reset_index()
    t["ppg"] = t.pts / t.played
    t = t.sort_values(["ppg", "gd", "gf"], ascending=False).reset_index(drop=True); t["pos"] = t.index + 1
    me = t[t.team == club_id]
    if me.empty: return None
    cn = D.clubs().set_index("club_id").canonical_name
    r = me.iloc[0]
    return dict(since=str(pd.Timestamp(since))[:10], until=str(pd.Timestamp(until))[:10] if until is not None else None, position=int(r.pos), n_clubs=int(len(t)), played=int(r.played), points=int(r.pts), ppg=round(float(r.ppg), 2), gd=int(r.gd),
                table=[dict(pos=int(x.pos), club=cn.get(x.team, str(x.team)), me=bool(x.team == club_id), played=int(x.played), points=int(x.pts), gd=int(x.gd)) for x in t.itertuples()])

@app.get("/api/club/{cid}/season/{season}")
def club_season(cid: int, season: int, levels: str = "medium"):
    c = D.clubs(); r = c[c.club_id == cid]
    if r.empty: raise HTTPException(404, "No such club")
    r = r.iloc[0]; allowed = PRESETS.get(levels, PRESETS["medium"])
    t = tm(); lg = t[(t.club_id == cid) & (t.season == season)].sort_values("date")
    cup = cup_tm(); cp = cup[(cup.club_id == cid) & (cup.season == season)].sort_values("date") if len(cup) else cup
    if lg.empty and (cp is None or len(cp) == 0): raise HTTPException(404, "No matches for this club in that season")
    mgr_name = lambda row: row.manager if isinstance(row.manager, str) and row.level in allowed else None
    league = None; prog = []; changes = []
    if len(lg):
        tier, country = int(lg.tier.iloc[0]), lg.country.iloc[0]
        prog, n_clubs, complete = _progression(country, tier, season, cid)
        w, dr, l = int((lg.res == "W").sum()), int((lg.res == "D").sum()), int((lg.res == "L").sum())
        fin = None
        try:
            F = D.finishes(); F = F[(F.club_id == cid) & (F.season == season)]
            if len(F): x = F.iloc[0]; fin = dict(position=int(x.position), n_clubs=int(x.n_clubs), points=int(x.points), movement=("promoted" if x.promoted is True else "relegated" if x.relegated is True else ""), pyramid=None if pd.isna(x.pyramid_rank) else int(x.pyramid_rank))
        except Exception: pass
        league = dict(tier=tier, country=country, matches=len(lg), wins=w, draws=dr, losses=l, gf=int(lg.gf.sum()), ga=int(lg.ga.sum()), points=int(lg.pts.sum()), ppg=round(lg.pts.mean(), 2), final=fin, n_clubs=n_clubs, complete=complete, **S.odds_summary(lg))
        for i, (_, row) in enumerate(lg.iterrows()):
            if i < len(prog): prog[i]["opponent"] = row.opponent; prog[i]["home"] = bool(row.is_home); prog[i]["manager"] = mgr_name(row)
        prev = None
        for p_ in prog:                                              # a change = a different named manager than the last named one (gaps in coverage are not changes)
            cur = p_.get("manager")
            if cur is None: continue
            if prev is not None and cur != prev: changes.append(dict(g=p_["g"], date=p_["date"], to=cur, frm=prev))
            prev = cur
    mgrs = []
    allm = pd.concat([lg.assign(comp=lg.competition if len(lg) else None), cp.assign(comp=cp.competition)]) if len(cp) else lg
    a = allm[allm.level.isin(allowed) & allm.manager_id.notna()] if len(allm) else allm
    for mid, g in (a.groupby("manager_id") if len(a) else []):
        gl = g[g.index.isin(lg.index)] if len(lg) else g.iloc[0:0]
        mgrs.append(dict(manager_id=int(mid), name=g.manager.iloc[0], first=str(g.date.min())[:10], last=str(g.date.max())[:10], matches=len(g), league_matches=len(gl), ppg=round(gl.pts.mean(), 2) if len(gl) else None,
                         wins=int((g.res == "W").sum()), draws=int((g.res == "D").sum()), losses=int((g.res == "L").sum()), **(S.odds_summary(gl) if len(gl) else {})))
    mgrs.sort(key=lambda m: m["first"])
    if league and changes:                                          # managers who arrived mid-season: rank on points earned from their first league match only
        for m in mgrs:
            if m["name"] in {c_["to"] for c_ in changes} and m["league_matches"]:
                mine_ = lg[(lg.manager_id == m["manager_id"]) & lg.level.isin(allowed)]
                m["since"] = _since_table(league["country"], league["tier"], season, cid, mine_.date.min(), mine_.date.max())   # only this manager's own spell
    comps = []
    if len(cp):
        for comp, g in cp.groupby("competition"):
            rounds = list(dict.fromkeys(g.sort_values("date")["round"].dropna()))
            cid_ = int(g.comp_id.iloc[0]) if "comp_id" in g and g.comp_id.notna().any() else None
            lad = app.state.club_ladder(cid_, season, cid) if cid_ is not None else None
            comps.append(dict(comp_id=cid_, ladder=lad, competition=comp, matches=len(g), wins=int((g.res == "W").sum()), draws=int((g.res == "D").sum()), losses=int((g.res == "L").sum()), rounds=rounds, last_round=rounds[-1] if rounds else None,
                              gf=int(g.gf.sum()), ga=int(g.ga.sum())))
    games = []
    for df, kind in ((lg, "league"), (cp, "cup")):
        for _, x in (df.iterrows() if len(df) else []):
            games.append(dict(date=str(x.date)[:10], competition=x.competition, round=x.get("round") if kind == "cup" else None, opponent=x.opponent, home=bool(x.is_home), gf=int(x.gf), ga=int(x.ga), res=x.res, manager=mgr_name(x), status=x.get("match_status") if kind == "cup" else None))
    games.sort(key=lambda x: x["date"])
    trophies = []
    try:
        tr = D.trophies(); tr = tr[(tr.club_id == cid) & (tr.season == season)]
        trophies = [dict(competition=("League title" if str(x.achievement).startswith("League champion") else x.competition), manager=x.manager) for x in tr.itertuples()]
    except Exception: pass
    yrs = sorted(set(t[t.club_id == cid].season) | (set(cup[cup.club_id == cid].season) if len(cup) else set()))
    return clean(dict(info=dict(club_id=cid, name=r.canonical_name, country=r.country, season=season, label=f"{season}-{str(season + 1)[2:]}", prev=max([y for y in yrs if y < season], default=None), next=min([y for y in yrs if y > season], default=None)),
                      league=league, progression=prog, changes=changes, managers=mgrs, competitions=comps, games=games, trophies=trophies))

def _club_table():
    if "club_table" not in _cache:
        from web.players import fold
        c = D.clubs(); n = tm().groupby("club_id").size()
        c = c[c.club_id.isin(n.index)].assign(n=lambda x: x.club_id.map(n))
        c["search"] = c.canonical_name.fillna("").map(fold)
        _cache["club_table"] = c
    return _cache["club_table"]

@app.get("/api/clubs")
def clubs(country: str = "", q: str = "", sort: str = "matches", limit: int = 300):
    from web.players import fold
    c = _club_table()
    if country: c = c[c.country == country]
    for w in fold(q).split(): c = c[c.search.str.contains(w, regex=False)]  # accents ignored
    c = (c.sort_values("canonical_name") if sort == "name" else c.sort_values(["n", "canonical_name"], ascending=[False, True])).head(limit)
    return clean([dict(club_id=int(r.club_id), name=r.canonical_name, country=r.country, matches=int(r.n)) for r in c.itertuples()])

@app.get("/api/club/{cid}")
def club(cid: int, levels: str = "medium"):
    c = D.clubs(); r = c[c.club_id == cid]
    if r.empty: raise HTTPException(404, "No such club")
    r = r.iloc[0]; allowed = PRESETS.get(levels, PRESETS["medium"]); t = tm(); mine = t[t.club_id == cid]
    seasons = []
    for (season, tier), g in mine.groupby(["season", "tier"]):
        w, dr, l = (g.res == "W").sum(), (g.res == "D").sum(), (g.res == "L").sum()
        seasons.append(dict(season=int(season), tier=int(tier), played=len(g), wins=int(w), draws=int(dr), losses=int(l), points=int(g.pts.sum()), ppg=round(g.pts.mean(), 2), cover=round(100 * g.level.isin(allowed).mean(), 1)))
    a = mine[mine.level.isin(allowed) & mine.manager_id.notna()]
    mgr = []; mdob = D.managers().set_index("manager_id").date_of_birth.to_dict()
    if len(a):
        gm = S.grouped(a, ["manager_id", "manager"])
        for x in gm.itertuples():
            g = a[a.manager_id == x.manager_id]; mgr.append(dict(manager_id=int(x.manager_id), name=x.manager, matches=int(x.matches), ppg=round(x.ppg, 2), win=round(x.win_pct, 1), first=str(g.date.min())[:10], last=str(g.date.max())[:10], age=_age(mdob.get(int(x.manager_id)), g.date.min()), approx=_approx(int(x.manager_id))))
        mgr.sort(key=lambda m: (m["first"], m["last"]), reverse=True)
    counts, n = shares(mine)
    try:
        F = D.finishes(); F = F[F.club_id == cid].sort_values("season")
        fin = [dict(season=int(x.season), tier=int(x.tier), position=int(x.position), n_clubs=int(x.n_clubs), wins=int(x.wins), draws=int(x.draws), losses=int(x.losses), gf=int(x.goals_for), ga=int(x.goals_against), pyramid=x.pyramid_rank, points=int(x.points), played=int(x.played),
                    movement=("promoted" if x.promoted is True else "relegated" if x.relegated is True else ""), tie=bool(x.tie_unresolved)) for x in F.itertuples()]
    except Exception:
        fin = []
    return clean(dict(finishes=fin, info=dict(club_id=cid, name=r.canonical_name, country=r.country, founded=r.founded_year), seasons=sorted(seasons, key=lambda x: x["season"]), managers=mgr, counts=counts, total=n))



# ---------- ages ----------
def _prec():
    if "prec" not in _cache:
        try: _cache["prec"] = D.q("SELECT manager_id, dob_precision FROM managers").set_index("manager_id").dob_precision.to_dict()
        except Exception: _cache["prec"] = {}
    return _cache["prec"]
def _age(dob, when):
    try:
        if pd.isna(dob) or pd.isna(when): return None
        return int((pd.Timestamp(when) - pd.Timestamp(dob)).days // 365.25)
    except Exception: return None
def _approx(mid): return _prec().get(mid) in ("year", "month")

# ---------- manager finder ----------
def mtable(levels):
    key = ("mt", levels)
    if key in _cache: return _cache[key]
    allowed = PRESETS.get(levels, PRESETS["medium"]); t = tm(); a = t[t.level.isin(allowed) & t.manager_id.notna()].sort_values("date")
    g = a.groupby("manager_id")
    m = g.agg(matches=("match_id", "size"), ppg=("pts", "mean"), win=("res", lambda x: 100 * (x == "W").mean()), first=("date", "min"), last=("date", "max"), clubs=("club_id", "nunique"))
    if "xpts" in a:                                                                   # points vs the pre-match odds, matches with odds only
        o = a[a.xpts.notna()].groupby("manager_id"); m["odds_matches"] = o.size(); m["vs_odds"] = o.pts.mean() - o.xpts.mean()
        m["odds_matches"] = m.odds_matches.fillna(0).astype(int)
    else: m["odds_matches"] = 0; m["vs_odds"] = np.nan
    m["last_club"] = g.club.last(); m["last_country"] = g.country.last(); m["top"] = g.tier.apply(lambda x: int((x == 1).sum()))
    m["club_names"] = g.club.apply(lambda x: "|".join(sorted(set(x.str.lower())))); m["countries"] = g.country.apply(lambda x: "|".join(sorted(set(x.dropna()))))
    # longest spell at one club (appointment start to end; unknown end -> last attributed match at that club) and league titles won during it
    lastat = a.groupby(["manager_id", "club_id"]).date.max().to_dict(); sp = {}
    try:
        ap = D.appointments(); ap = ap[ap.role.fillna("") != "assistant"]
        tr = D.trophies(); tr = tr[tr.manager_id.notna()]; tby = {k: g for k, g in tr.groupby(["manager_id", "club_id"])}
        for r in ap.itertuples():
            if pd.isna(r.start_date): continue
            end = r.end_date if pd.notna(r.end_date) else lastat.get((r.manager_id, r.club_id))
            if end is None or pd.isna(end) or end < r.start_date: continue
            days = (end - r.start_date).days
            if days > sp.get(r.manager_id, (-1,))[0]: sp[r.manager_id] = (days, r.club, r.start_date, end, r.club_id)
    except Exception: tby = {}
    def _tname(x): return "League title" if str(x.achievement).startswith("League champion") else (getattr(x, "competition", None) or "Cup")
    def _titles(mid, club_id, st, en):
        g = tby.get((mid, club_id)); 
        if g is None: return []
        return sorted((int(x.season), _tname(x)) for x in g.itertuples() if st <= pd.Timestamp(int(x.season) + 1, 6, 30) and en >= pd.Timestamp(int(x.season), 8, 1))
    m["spell_years"] = [round(sp[i][0] / 365.25, 1) if i in sp else None for i in m.index]
    m["spell_club"] = [sp[i][1] if i in sp else None for i in m.index]
    m["spell_from"] = [str(sp[i][2])[:4] if i in sp else None for i in m.index]; m["spell_to"] = [str(sp[i][3])[:4] if i in sp else None for i in m.index]
    m["title_seasons"] = [_titles(i, sp[i][4], sp[i][2], sp[i][3]) if i in sp else [] for i in m.index]; m["titles"] = m.title_seasons.apply(len)
    m["title_text"] = m.title_seasons.apply(lambda L: "; ".join(f"{y}-{str(y + 1)[2:]} {n}" for y, n in L))
    mg = D.managers().set_index("manager_id"); m = m.join(mg[["canonical_name", "date_of_birth", "nationality"] + (["image"] if "image" in mg else [])])
    dob = pd.to_datetime(m.date_of_birth, errors="coerce")
    m["age_first"] = ((m["first"] - dob).dt.days // 365.25); m["age_last"] = ((m["last"] - dob).dt.days // 365.25)
    m["age_now"] = ((pd.Timestamp.today().normalize() - dob).dt.days // 365.25); m["approx"] = [_approx(i) for i in m.index]
    try:                                                                              # points per game above pre-season expectation, shrunk (research/tier_translation)
        ce = _res._api["careers"]()
        if len(ce): m = m.join(ce[["est", "sd"]].rename(columns={"est": "exp_est", "sd": "exp_sd"}))
    except Exception: pass
    if "exp_est" not in m: m["exp_est"] = np.nan
    m = m.reset_index(); _cache[key] = m; return m

def nz(v): return None if v is None or pd.isna(v) else int(round(float(v)))

def pstats():
    """player-based measures per manager (research/tier_translation/manager_player_stats.py); empty if the file is missing"""
    if "pstats" not in _cache:
        f = pathlib.Path(__file__).resolve().parent.parent / "research/tier_translation/out/manager_player_stats.csv"
        _cache["pstats"] = pd.read_csv(f) if f.exists() else pd.DataFrame(columns=["manager_id"])
    return _cache["pstats"]

PCOLS = ["paid_signings", "fees", "fees_market_2025", "sign_n", "sign_value_add", "sign_up_share", "debuts", "games_2012", "debuts_per38", "u21_share", "age_used", "style_games"]

@app.get("/api/finder")
def finder(q: str = "", ppg_min: float = 0, ppg_max: float = 3, matches_min: int = 1, last_from: int = 0, last_to: int = 0, age_min: int = 0, age_max: int = 0, age_basis: str = "first",
           nationality: str = "", club: str = "", country: str = "", top: bool = False, active: bool = False, has_dob: bool = False, sort: str = "matches", dir: str = "desc", limit: int = 300, levels: str = "medium", spell_min: float = 0, titles_min: int = 0, vs_odds_min: float = -9, odds_min: int = 0, exp_min: float = -9,
           signings_min: int = 0, value_add_min: float = -999, debuts_min: int = 0, debut_rate_min: float = 0, u21_min: float = 0, age_used_min: float = 0, age_used_max: float = 0):
    m = mtable(levels).copy(); n_all = len(m)
    m = m.merge(pstats().reindex(columns=["manager_id"] + PCOLS), on="manager_id", how="left")
    m = m[(m.ppg >= ppg_min) & (m.ppg <= ppg_max) & (m.matches >= matches_min)]
    if q: m = m[m.canonical_name.str.contains(q, case=False, na=False, regex=False)]
    if last_from: m = m[m["last"].dt.year >= last_from]
    if last_to: m = m[m["last"].dt.year <= last_to]
    if active: m = m[m["last"] >= tm().date.max() - pd.Timedelta(days=200)]
    col = {"last": "age_last", "now": "age_now"}.get(age_basis, "age_first")
    if age_min: m = m[m[col] >= age_min]
    if age_max: m = m[m[col] <= age_max]
    if has_dob: m = m[m.date_of_birth.notna()]
    if nationality: m = m[m.nationality.fillna("").str.contains(nationality, case=False, regex=False)]
    if club: m = m[m.club_names.str.contains(club.lower(), regex=False)]
    if country: m = m[m.countries.str.contains(country, regex=False)]
    if top: m = m[m.top > 0]
    if spell_min: m = m[m.spell_years.fillna(0) >= spell_min]
    if titles_min: m = m[m.titles >= titles_min]
    if odds_min: m = m[m.odds_matches >= odds_min]
    if vs_odds_min > -9: m = m[m.vs_odds.fillna(-99) >= vs_odds_min]
    if exp_min > -9: m = m[m.exp_est.fillna(-99) >= exp_min]
    if signings_min: m = m[m.paid_signings.fillna(0) >= signings_min]
    if value_add_min > -999: m = m[(m.sign_n.fillna(0) >= 5) & (np.expm1(m.sign_value_add.fillna(-9)) * 100 >= value_add_min)]  # percent above typical, 5+ signings
    if debuts_min: m = m[m.debuts.fillna(0) >= debuts_min]
    if debut_rate_min: m = m[(m.games_2012.fillna(0) >= 38) & (m.debuts_per38.fillna(0) >= debut_rate_min)]
    if u21_min: m = m[(m.style_games.fillna(0) >= 20) & (m.u21_share.fillna(0) * 100 >= u21_min)]
    if age_used_min: m = m[(m.style_games.fillna(0) >= 20) & (m.age_used >= age_used_min)]
    if age_used_max: m = m[(m.style_games.fillna(0) >= 20) & (m.age_used <= age_used_max)]
    key = {"matches": "matches", "ppg": "ppg", "win": "win", "last": "last", "first": "first", "age": col, "name": "canonical_name", "spell": "spell_years", "titles": "titles", "odds": "vs_odds", "exp": "exp_est",
           "signings": "paid_signings", "fees": "fees_market_2025", "value_add": "sign_value_add", "debuts": "debuts", "debut_rate": "debuts_per38", "u21": "u21_share", "age_used": "age_used"}.get(sort, "matches")
    m = m.sort_values(key, ascending=(dir == "asc"), na_position="last")
    rows = [dict(manager_id=int(r.manager_id), name=r.canonical_name, photo=getattr(r, "image", None), nationality=r.nationality, matches=int(r.matches), ppg=round(r.ppg, 2), win=round(r.win, 1), first=str(r.first)[:10], last=str(r.last)[:10], clubs=int(r.clubs),
                 last_club=r.last_club, last_country=r.last_country, top=int(r.top), age_first=r.age_first, age_last=r.age_last, age_now=r.age_now, born=(str(r.date_of_birth)[:10] if pd.notna(r.date_of_birth) else None), approx=bool(r.approx), spell_years=r.spell_years, spell_club=r.spell_club, spell_from=r.spell_from, spell_to=r.spell_to, titles=int(r.titles), title_text=r.title_text, odds_matches=int(r.odds_matches), vs_odds=(None if pd.isna(r.vs_odds) else round(float(r.vs_odds), 2)), exp_est=(None if pd.isna(r.exp_est) else round(float(r.exp_est), 2)),
                 paid_signings=nz(r.paid_signings), fees_market_2025=nz(r.fees_market_2025), sign_n=nz(r.sign_n),
                 value_add=(None if pd.isna(r.sign_value_add) or (r.sign_n or 0) < 5 else round(float(np.expm1(r.sign_value_add)) * 100, 1)),
                 debuts=nz(r.debuts), debuts_per38=(None if pd.isna(r.debuts_per38) or (r.games_2012 or 0) < 38 else round(float(r.debuts_per38), 2)),
                 u21_share=(None if pd.isna(r.u21_share) or (r.style_games or 0) < 20 else round(float(r.u21_share) * 100, 1)),
                 age_used=(None if pd.isna(r.age_used) or (r.style_games or 0) < 20 else round(float(r.age_used), 1))) for r in m.head(limit).itertuples()]
    return clean(dict(total=len(m), of=n_all, shown=len(rows), rows=rows))

# ---------- admin jobs: long data tasks run on this machine (it has the database and internet); whitelisted modules,
# only when the app was started with FMAP_ADMIN=1 (dev_web.command sets it; start_web.command does not) ----------
JOBS = {"backup_db": "processing.backup_db", "fetch_wiki_seasons": "ingestion.fetch_wiki_seasons", "fetch_wiki_html": "ingestion.fetch_wiki_seasons", "replace_lma": "processing.replace_lma", "debug_club_attr": "processing.debug_club_attr",
        "export_ratings": "research/export_for_ratings.py", "load_tier_translation": "research/tier_translation/load_to_db.py"}
JOBDIR = ROOT / "data/processed/jobs"

def _admin():
    if os.environ.get("FMAP_ADMIN") != "1": raise HTTPException(404, "not found")

@app.post("/api/admin/job")
def job_start(name: str, args: str = ""):
    import subprocess, sys as _sys
    _admin()
    if name not in JOBS: raise HTTPException(404, "unknown job")
    st = job_status(name)
    if st["running"]: return st
    JOBDIR.mkdir(parents=True, exist_ok=True)
    log = open(JOBDIR / f"{name}.log", "w")
    target = [JOBS[name]] if JOBS[name].endswith(".py") else ["-m", JOBS[name]]
    p = subprocess.Popen([_sys.executable, "-u"] + target + args.split(), cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    (JOBDIR / f"{name}.pid").write_text(str(p.pid))
    return job_status(name)

@app.post("/api/admin/job/stop")
def job_stop(name: str):
    import os as _os, signal
    _admin()
    if name not in JOBS: raise HTTPException(404, "unknown job")
    pid_f = JOBDIR / f"{name}.pid"
    try: _os.killpg(int(pid_f.read_text()), signal.SIGTERM)
    except Exception as e: return {"stopped": False, "error": str(e)}
    return {"stopped": True}

@app.get("/api/admin/job")
def job_status(name: str, tail: int = 40):
    import os as _os
    _admin()
    if name not in JOBS: raise HTTPException(404, "unknown job")
    pid_f, log_f = JOBDIR / f"{name}.pid", JOBDIR / f"{name}.log"
    running = False
    if pid_f.exists():
        try:
            pid = int(pid_f.read_text()); _os.kill(pid, 0)
            try: running = _os.waitpid(pid, _os.WNOHANG) == (0, 0)
            except ChildProcessError: running = True
        except (OSError, ValueError): running = False
    lines = log_f.read_text(errors="replace").splitlines()[-tail:] if log_f.exists() else []
    return {"name": name, "running": running, "log": lines}

@app.get("/")
def index(): return FileResponse(STATIC / "index.html")
app.mount("/static", StaticFiles(directory=STATIC), name="static")

# ---------- warm-up: load the big tables in the background at start, so the first visitor to each page does not wait ----------
def _warm():
    import logging
    try:
        from fastapi.testclient import TestClient
    except Exception:
        return
    c = TestClient(app)
    def get(u):
        try:
            r = c.get(u); return r.json() if r.status_code == 200 else None
        except Exception as e:
            logging.getLogger("uvicorn").warning("warm-up %s failed: %s", u, e)
    get("/api/meta"); get("/api/overview")
    for u in ("/api/managers", "/api/finder?matches_min=20", "/api/clubs", "/api/competitions", "/api/research/leagues", "/api/research/rankings", "/api/research/translate/options"):
        get(u)
    p = get("/api/players?limit=1")
    if p and p.get("rows"): get(f"/api/player/{p['rows'][0]['player_id']}")
    cl = get("/api/clubs?country=England")
    if cl: get(f"/api/research/hire?cid={cl[0]['club_id']}")
    m = get("/api/managers")
    if m: get(f"/api/manager/{m[0]['manager_id']}/players")

@app.on_event("startup")
def _start_warm():
    import os, threading
    if os.environ.get("FMAP_NO_WARMUP"): return
    threading.Thread(target=_warm, daemon=True, name="warm-up").start()
