"""Research views: performance against expectation, one strength scale for every league and tier, points translation between leagues.
Reads the tables written by research/tier_translation/load_to_db.py: team_season_ratings, manager_spell_performance, manager_spell_components,
club_squad_values. Strength is in goals per game; on screen it is shown relative to the average Premier League side of the same season."""
import math, pathlib
import numpy as np, pandas as pd
from fastapi import HTTPException
from web import decision_design as DD

_cache = {}
_api = {}
SIGMA, TAU, K = 1.21, 0.178, 46          # per-match sd of points vs expectation; true sd between spells; shrinkage k = SIGMA^2 / TAU^2
TAU_C = 0.143                            # true sd of 'coaching' (results beyond the XI fielded), top flights 2012+
OUT = pathlib.Path(__file__).resolve().parent.parent / "research/tier_translation/out"
# ordered-logit map from expected goal difference (home view) to W/D/L, and home advantage per league (fitted in research/tier_translation)
OL = dict(b=1.2081887926854842, c1=-0.6097117207317775, c2=0.6628818252992428)
HA = {"Belgium": 0.413, "England": 0.342, "France": 0.435, "Germany": 0.426, "Greece": 0.492, "Italy": 0.381, "Netherlands": 0.470,
      "Portugal": 0.377, "Scotland": 0.237, "Spain": 0.448, "Turkey": 0.404}
LEAGUE = {("England", 1): "Premier League", ("England", 2): "Championship", ("England", 3): "League One", ("England", 4): "League Two",
          ("Scotland", 1): "Scottish Premiership", ("Scotland", 2): "Scottish Championship", ("Scotland", 3): "Scottish League One", ("Scotland", 4): "Scottish League Two",
          ("Germany", 1): "Bundesliga", ("Germany", 2): "2. Bundesliga", ("Spain", 1): "La Liga", ("Italy", 1): "Serie A", ("France", 1): "Ligue 1",
          ("Netherlands", 1): "Eredivisie", ("Portugal", 1): "Primeira Liga", ("Belgium", 1): "Belgian Pro League", ("Turkey", 1): "Süper Lig", ("Greece", 1): "Greek Super League"}
def lname(c, t): return LEAGUE.get((c, int(t)), f"{c} tier {int(t)}")
def label(y): return f"{y}-{str(y + 1)[2:]}"

def _sig(x): return 1 / (1 + math.exp(-x))
def _xpts_home(mu):
    pa = _sig(OL["c1"] - OL["b"] * mu); pad = _sig(OL["c2"] - OL["b"] * mu); return 3 * (1 - pad) + (pad - pa)
def _xpts_away(mu_home):
    pa = _sig(OL["c1"] - OL["b"] * mu_home); pad = _sig(OL["c2"] - OL["b"] * mu_home); return 3 * pa + (pad - pa)
def ppg_vs(r, field, ha):
    """expected points per game of a team of strength r playing every team of `field` home and away"""
    return float(np.mean([(_xpts_home(ha + r - o) + _xpts_away(ha + o - r)) / 2 for o in field]))
def strength_for(ppg, field, ha):
    lo, hi = -8.0, 8.0
    for _ in range(50):
        mid = (lo + hi) / 2
        if ppg_vs(mid, field, ha) < ppg: lo = mid
        else: hi = mid
    return (lo + hi) / 2

def post(op, n, tau=TAU):
    """empirical-Bayes posterior for a manager's true over-performance: mean and sd (normal prior at 0 with sd tau, match noise SIGMA)"""
    if not n: return 0.0, tau
    prec = n / SIGMA ** 2 + 1 / tau ** 2
    return float(op * (n / SIGMA ** 2) / prec), float(math.sqrt(1 / prec))

def register(app, D, clean):
    def table(name):
        if name not in _cache:
            try: _cache[name] = D.q(f"SELECT * FROM {name}")
            except Exception: _cache[name] = pd.DataFrame()
        return _cache[name]

    def ratings():
        if "ratings" not in _cache:
            r = table("team_season_ratings")
            if r.empty: _cache["ratings"] = r; return r
            r = r[r.tier.notna()].copy(); r["tier"] = r.tier.astype(int)
            epl = r[(r.country == "England") & (r.tier == 1)].groupby("season").strength.mean()
            r["rel"] = r.strength - r.season.map(epl)
            if "strength_expected_preseason" in r: r["rel_exp"] = r.strength_expected_preseason - r.season.map(epl)
            _cache["ratings"] = r
        return _cache["ratings"]

    def spells():
        if "spells" not in _cache:
            s = table("manager_spell_performance")
            if len(s):
                s = s[~s.interim_inside_spell.astype(bool)].copy()
                s["start"] = pd.to_datetime(s.start); s["end"] = pd.to_datetime(s["end"])
            _cache["spells"] = s
        return _cache["spells"]

    def careers():
        """career posterior per manager over all his (non stand-in) spells"""
        if "careers" not in _cache:
            s = spells()
            if s.empty: _cache["careers"] = s; return s
            g = s.assign(w=s.games * s.pts_above_exp_per_game).groupby("manager_id").agg(games=("games", "sum"), w=("w", "sum"), spells=("spell_id", "size"),
                    first=("start", "min"), last=("end", "max"), top=("tier", lambda t: int((t == 1).sum())))
            g["raw"] = g.w / g.games
            pm = [post(o, n) for o, n in zip(g.raw, g.games)]; g["est"] = [p[0] for p in pm]; g["sd"] = [p[1] for p in pm]
            c = table("manager_spell_components")
            if len(c):
                c = c[~c.interim.astype(bool)] if "interim" in c else c
                cg = c.assign(wc=c.n * c.coaching, wb=c.n * c.budget, ws=c.n * c.selection).groupby("manager_id").agg(c_games=("n", "sum"), wc=("wc", "sum"), wb=("wb", "sum"), ws=("ws", "sum"))
                cg["coaching_raw"] = cg.wc / cg.c_games; cg["budget"] = cg.wb / cg.c_games; cg["selection"] = cg.ws / cg.c_games
                pc = [post(o, n, TAU_C) for o, n in zip(cg.coaching_raw, cg.c_games)]; cg["coaching"] = [p[0] for p in pc]; cg["coaching_sd"] = [p[1] for p in pc]
                g = g.join(cg[["c_games", "coaching", "coaching_sd", "budget", "selection"]])
            _cache["careers"] = g
        return _cache["careers"]

    _api["careers"] = careers; _api["ratings"] = ratings; _api["spells"] = spells

    # ---------- club season ----------
    @app.get("/api/research/season/{cid}/{season}")
    def season(cid: int, season: int):
        r = ratings()
        if r.empty: return {"available": False}
        me = r[(r.club_id == cid) & (r.season == season)]
        if me.empty or "strength_expected_preseason" not in r or pd.isna(me.strength_expected_preseason.iloc[0]): return {"available": False}
        x = me.iloc[0]; lg = r[(r.country == x.country) & (r.tier == x.tier) & (r.season == season)]
        others_exp = lg.strength_expected_preseason.fillna(lg.strength)
        field = lg[lg.club_id != cid].strength.values
        exp_ppg = ppg_vs(x.strength_expected_preseason, field, HA.get(x.country, 0.38))
        fit_ppg = ppg_vs(x.strength, field, HA.get(x.country, 0.38))
        exp_rank = int((others_exp.values > x.strength_expected_preseason).sum()) + 1
        act_rank = int((lg.strength.values > x.strength).sum()) + 1
        return clean(dict(available=True, league=lname(x.country, x.tier), expected_ppg=round(exp_ppg, 2), strength_ppg=round(fit_ppg, 2), expected_rank=exp_rank, strength_rank=act_rank, clubs=int(len(lg)),
                          rel=round(x.rel, 3), rel_exp=round(x.rel_exp, 3), move=x.get("move")))

    # ---------- hiring simulator ----------
    # model: research/tier_translation/simulator.py -> out/simulator_model.json. Two views: 'rating' = points per game above the pre-season rating
    # expectation (what the club will see, including the resources a manager tends to bring), 'squad' = above the squad-value expectation
    # (money held fixed; top flights only). Differences between candidates are shrunk by the out-of-sample calibration slope.
    import json
    GROUPS = {"record": ["prior", "prior x mid_season", "prior x bottom", "prior x strong_team", "prior x lower_tier"],
              "experience": ["exp_games", "first_job", "step_up", "age_c", "exp x bottom", "exp x strong_team", "first_job x mid_season", "age x bottom", "step_up x strong_team", "step_up x lower_tier"],
              "path": ["level_gap", "years_out_c", "same_country", "prev_club_here", "level_gap x strong_team"]}
    def sim_model():
        if "sim" not in _cache:
            p = OUT / "simulator_model.json"
            _cache["sim"] = json.loads(p.read_text()) if p.exists() else None
        return _cache["sim"]

    def ext(name):
        """extended decision model inputs (research/tier_translation/decision_model.py, decision_context.py)"""
        if name not in _cache:
            p = OUT / {"model": "decision_model.json", "context": "decision_club_context.csv", "profiles": "decision_manager_profiles.csv"}[name]
            if not p.exists(): _cache[name] = None
            elif name == "model": _cache[name] = json.loads(p.read_text())
            elif name == "context":
                c = pd.read_csv(p)
                if "phase" not in c: c["phase"] = "pre"
                _cache[name] = c.set_index(["club_id", "season", "phase"])
            else: _cache[name] = pd.read_csv(p).drop_duplicates("manager_id").set_index("manager_id")
        return _cache[name]

    def asof_table(name):
        """per-match / per-window / per-game tables that let every candidate input be rebuilt as of any date (research/tier_translation/asof_tables.py)"""
        if name not in _cache:
            f = {"matches": ("asof_manager_matches.csv.gz", ["match_date"]), "windows": ("asof_manager_windows.csv.gz", ["spell_end", "w_end"]),
                 "level": ("asof_manager_spell_level.csv.gz", ["spell_end"]), "style": ("asof_manager_style.csv.gz", ["date"]),
                 "phase": ("club_phase_state.csv.gz", [])}[name]
            p = OUT / f[0]
            _cache[name] = pd.read_csv(p, parse_dates=f[1]) if p.exists() else None
            if name == "phase" and _cache[name] is not None: _cache[name] = _cache[name].set_index(["club_id", "season", "phase"])
        return _cache[name]

    def spell_ranges():
        if "spell_ranges" not in _cache:
            MM = asof_table("matches")
            _cache["spell_ranges"] = MM.groupby("spell_id").agg(manager_id=("manager_id", "first"), club_id=("club_id", "first"), start=("match_date", "min"), end=("match_date", "max")).reset_index()
        return _cache["spell_ranges"]

    def sim_settings():
        if "sim_settings" not in _cache:
            p = OUT / "similar_record.json"; _cache["sim_settings"] = json.loads(p.read_text()) if p.exists() else None
        return _cache["sim_settings"]

    def club_levels():
        """each club-season: strength against its league, and the league's level against the Premier League (goals per game, one scale)"""
        if "club_levels" not in _cache:
            r = ratings().copy(); lm = r.groupby(["country", "tier", "season"]).strength.transform("mean")
            epl = r[(r.country == "England") & (r.tier == 1)].groupby("season").strength.mean()
            r["club_rel"] = r.strength - lm; r["lg_rel"] = lm - r.season.map(epl)
            _cache["club_levels"] = r.set_index(["club_id", "season"])[["club_rel", "lg_rel"]]
        return _cache["club_levels"]

    def band_cuts():
        if "band_cuts" not in _cache:
            p = OUT / "band_thresholds.json"; _cache["band_cuts"] = json.loads(p.read_text()) if p.exists() else {}
        return _cache["band_cuts"]

    def bands():
        if "bands" not in _cache:
            p = OUT / "realistic_bands.json"; _cache["bands"] = json.loads(p.read_text()) if p.exists() else None
        return _cache["bands"]

    def candidates_asof(T):
        """every manager's record and profile from matches, windows and games strictly before T (no future information)"""
        key = ("cand", str(T.date()))
        if key in _cache: return _cache[key]
        MM = asof_table("matches"); MM = MM[MM.match_date < T]
        if MM.empty: _cache[key] = pd.DataFrame(); return _cache[key]
        G = MM.groupby("manager_id").agg(games=("op", "size"), opsum=("op", "sum"), first=("match_date", "min"), last=("match_date", "max"), best_tier=("tier", "min"))
        G["raw"] = G.opsum / G.games
        pm = [post(o, n) for o, n in zip(G.raw, G.games)]; G["est"] = [p[0] for p in pm]; G["sd"] = [p[1] for p in pm]
        lastrow = MM.sort_values("match_date").groupby("manager_id").tail(1).set_index("manager_id")
        G["last_club"] = lastrow.club_id; G["last_country"] = lastrow.country; G["last_tier"] = lastrow.tier; G["last_season"] = lastrow.season
        G["countries"] = MM.groupby("manager_id").country.agg(set); G["clubs"] = MM.groupby("manager_id").club_id.agg(set)
        # level he is used to: strength (one scale, goals per game) of his last club and of the strongest club he has managed, before T
        rs = ratings().set_index(["club_id", "season"]).strength
        cs_ = MM[["manager_id", "club_id", "season"]].drop_duplicates()
        cs_["strength"] = [rs.get((c, y), np.nan) for c, y in zip(cs_.club_id, cs_.season)]
        G["best_strength"] = cs_.groupby("manager_id").strength.max()
        G["last_strength"] = [rs.get((c, y), np.nan) for c, y in zip(G.last_club, G.last_season)]
        # where he is at T: a spell that started before T and runs past T (from the full match table, which only says he was still in the job)
        SR = spell_ranges(); cur = SR[(SR.start < T) & (SR.end >= T)].sort_values("start").groupby("manager_id").tail(1).set_index("manager_id")
        G["current_club"] = cur.club_id; G["current_season"] = np.where(T.month >= 7, T.year, T.year - 1)
        # result components (top flights 2012+) from spells that ended before T
        c = table("manager_spell_components")
        if len(c):
            c = c.copy(); c["end"] = pd.to_datetime(c["end"]); c = c[(c["end"] < T) & (~c.interim.astype(bool) if "interim" in c else True)]
            if len(c):
                cg = c.assign(wc=c.n * c.coaching, wb=c.n * c.budget).groupby("manager_id").agg(c_games=("n", "sum"), wc=("wc", "sum"), wb=("wb", "sum"))
                G["budget"] = cg.wb / cg.c_games
                G["coaching"] = pd.Series([post(o, n, TAU_C)[0] for o, n in zip(cg.wc / cg.c_games, cg.c_games)], index=cg.index)
        # money history and club level (completed spells only, as in training)
        Wn = asof_table("windows")
        if Wn is not None:
            w = Wn[(Wn.spell_end < T) & (Wn.w_end < T)].groupby("manager_id").agg(net=("net_rel", "sum"), gross=("gross_rel", "sum"), k=("net_rel", "size"))
            G["mgr_backing_hist"] = w.net / (w.k + 3); G["mgr_gross_hist"] = w.gross / (w.k + 3)
        Lv = asof_table("level")
        if Lv is not None:
            l = Lv[Lv.spell_end < T]; l = l.assign(w=l.lv_rel * l.n).groupby("manager_id").agg(w=("w", "sum"), n=("n", "sum"))
            G["mgr_club_level_hist"] = l.w / l.n
        St = asof_table("style")
        if St is not None:
            t = St[St.date < T].groupby("manager_id")
            G["style_prev_games_log"] = np.log1p(t.size()); G["style_mgr_back3"] = t.back3.mean(); G["style_mgr_two_strikers"] = t.two_strikers.mean()
            G["style_mgr_age_used"] = t.age_used.mean(); G["style_mgr_u21_share"] = t.u21_share.mean(); G["style_mgr_formations_used"] = t.formation.nunique()
        G["style_prev_games_log"] = G.get("style_prev_games_log", pd.Series(dtype=float)).reindex(G.index).fillna(0.0)
        _cache[key] = G
        return G

    SITUATIONS = {"pre": dict(mid_season=0, bottom=0, top=0), "top": dict(mid_season=1, bottom=0, top=1), "mid": dict(mid_season=1, bottom=0, top=0), "bottom": dict(mid_season=1, bottom=1, top=0)}
    @app.get("/api/research/hire")
    def hire(cid: int, season: int = 0, situation: str = "pre", view: str = "rating", min_games: int = 60, recent_years: int = 3, limit: int = 60, q: str = "", pool: str = "country",
             realism: str = "realistic", avail: str = "free_or_smaller", sort: str = "pred", max_age: int = 0, nat: str = "any", brief: str = "",
             mid_season: bool = False, bottom: bool = False):
        r = ratings(); M = sim_model()
        if r.empty or M is None or asof_table("matches") is None: return {"available": False}
        if situation not in SITUATIONS: situation = "bottom" if bottom else "mid" if mid_season else "pre"
        mine = r[r.club_id == cid].sort_values("season")
        if mine.empty: raise HTTPException(404, "No ratings for this club")
        if not season or season not in set(mine.season): season = int(mine.season.max())
        x = mine[mine.season == season].iloc[0]; tier = int(x.tier)
        if view == "squad" and tier != 1: view = "rating"
        target = "y19_sq" if view == "squad" else "y19"; mod = M["models"][target]; co = mod["coef"]
        cal = M["calibration"][target]["top_flight" if tier == 1 else "lower_tiers"]
        # decision date: 1 August (pre-season) or 1 December (mid-season); capped at the end of the data
        phase = "pre" if situation == "pre" else "mid"
        data_end = asof_table("matches").match_date.max() + pd.Timedelta(days=1)
        T = pd.Timestamp(f"{season}-08-01") if phase == "pre" else pd.Timestamp(f"{season}-12-01")
        capped = T > data_end
        if capped: T = data_end
        PH = asof_table("phase"); ph = None
        if PH is not None and (cid, season, phase) in PH.index and not capped: ph = PH.loc[(cid, season, phase)]
        pre_form = float(ph.pre_form) if ph is not None and pd.notna(ph.pre_form) else 0.0
        lg = r[(r.country == x.country) & (r.tier == x.tier) & (r.season == season)]
        e = lg.strength_expected_preseason.fillna(lg.strength)
        own = x.strength_expected_preseason if pd.notna(x.strength_expected_preseason) else x.strength
        sit = dict(SITUATIONS[situation], pre_form=pre_form, strong_team=float(own - e.mean()), lower_tier=int(tier > 1))
        situation_part = co.get("const", 0) + sum(co.get(k, 0) * v for k, v in sit.items())
        # candidates as of T: managed within `recent_years` before T, enough games before T; the club's own manager at T is left out
        G = candidates_asof(T)
        if G.empty: return {"available": False, "reason": f"No manager history before {T.date()}."}
        cand = G[(G.games >= min_games) & (G["last"] >= T - pd.Timedelta(days=365 * recent_years))].copy()
        incumbent = cand[((cand.last_club == cid) & (cand["last"] >= T - pd.Timedelta(days=60))) | (cand.current_club == cid)].index
        cand = cand.drop(incumbent)
        # A. realistic pool: the level of club he is used to (bands from real hires) and where he is at the decision date
        rs = r.set_index(["club_id", "season"]).strength
        own_ = float(x.strength_expected_preseason if pd.notna(x.strength_expected_preseason) else x.strength)
        cand["gap_last"] = cand.last_strength - own_; cand["gap_best"] = cand.best_strength - own_
        cur_s = pd.Series([rs.get((c, y), np.nan) if pd.notna(c) else np.nan for c, y in zip(cand.current_club, cand.current_season)], index=cand.index, dtype=float)
        cand["status"] = np.where(cand.current_club.isna(), "free", np.where(cur_s < own_, "smaller", "bigger"))
        cand.loc[cand.current_club.notna() & cur_s.isna(), "status"] = "smaller"          # at a club below the rated leagues
        mg = D.managers().set_index("manager_id"); cand["name"] = cand.index.map(mg.canonical_name)
        if q: cand = cand[cand.name.fillna("").str.contains(q, case=False, regex=False)]
        lvl = r.groupby(["country", "tier", "season"]).strength.mean(); lvl_rel = r.groupby(["country", "tier", "season"]).rel.mean()
        here = float(lvl.get((x.country, x.tier, season), np.nan)); here_rel = float(lvl_rel.get((x.country, x.tier, season), np.nan))
        def lv(tab, c, t, y): return tab.get((c, t, y), tab.get((c, t, y - 1), np.nan))
        ls_lvl = pd.Series([lv(lvl, c, t, y) for c, t, y in zip(cand.last_country, cand.last_tier, cand.last_season)], index=cand.index, dtype=float)
        ls_rel = pd.Series([lv(lvl_rel, c, t, y) for c, t, y in zip(cand.last_country, cand.last_tier, cand.last_season)], index=cand.index, dtype=float)
        if pool in ("near", "country") and not np.isnan(here_rel):
            keep = (ls_rel <= here_rel + 0.4) & (ls_rel >= here_rel - 0.8); cand = cand[keep]; ls_lvl = ls_lvl[keep]
        if pool == "country":
            keep = pd.Series([x.country in v for v in cand.countries], index=cand.index, dtype=bool); cand = cand[keep]; ls_lvl = ls_lvl[keep]
        n_before = len(cand); B = bands()
        if B is not None and realism in ("realistic", "strict"):
            b = B[realism]
            ok = cand.gap_last.between(b["last_lo"], b["last_hi"]) & ~(cand.gap_best > b["best_hi"])
            cand = cand[ok.fillna(True)]
        if avail == "free": cand = cand[cand.status == "free"]
        elif avail == "free_or_smaller": cand = cand[cand.status != "bigger"]
        # E. the club's brief: hard filters (age at the decision date, nationality)
        mgx = D.managers().set_index("manager_id")
        dob_ = pd.to_datetime(mgx.date_of_birth, errors="coerce") if "date_of_birth" in mgx else pd.Series(dtype="datetime64[ns]")
        cand["age"] = ((T - pd.to_datetime(cand.index.map(dob_))).days / 365.25) if len(dob_) else np.nan
        UK = {"England", "Scotland", "Wales", "Northern Ireland", "United Kingdom"}
        natv = cand.index.map(mgx.nationality) if "nationality" in mgx else pd.Index([None] * len(cand))
        cand["local"] = [(v == x.country) or (x.country in UK and v in UK) if isinstance(v, str) else False for v in natv]
        if max_age: cand = cand[~(cand.age > max_age)]
        if nat == "local": cand = cand[cand.local]
        n_filtered = n_before - len(cand)
        if cand.empty:
            return clean(dict(available=True, model="simulator", groups=list(GROUPS), context=None, context_phase=None, decision_date=str(T.date()), capped=bool(capped),
                              data_end=str(data_end.date()), state=None, incumbent=[], club=D.clubs().set_index("club_id").canonical_name.get(cid), league=lname(x.country, x.tier),
                              season=season, label=label(season), tier=tier, view=view, situation=situation, strong_team=round(sit["strong_team"], 3), baseline=round(situation_part, 3),
                              calibration=round(cal, 2), range80=round(1.2816 * mod["resid_sd_19"], 3), validation=None, validation_odds=None, candidates=0, rows=[],
                              realism=realism, avail=avail, filtered_out=int(n_filtered),
                              seasons=[int(v) for v in mine.season]))
        dob = pd.to_datetime(mg.date_of_birth, errors="coerce") if "date_of_birth" in mg else pd.Series(dtype="datetime64[ns]")
        F = pd.DataFrame(index=cand.index)
        F["prior"] = cand.est; F["exp_games"] = np.log1p(cand.games); F["first_job"] = 0.0
        F["step_up"] = (cand.best_tier > tier).astype(float)
        age = (T - pd.to_datetime(cand.index.map(dob))).days / 365.25 if len(dob) else pd.Series(np.nan, index=cand.index)
        F["age_c"] = ((pd.Series(np.asarray(age, float), index=cand.index) - 47) / 10).fillna(0.0)
        F["level_gap"] = (ls_lvl - here).fillna(0.0); F["level_gap_raw"] = F.level_gap
        F["years_out_c"] = ((T - cand["last"]).dt.days / 365.25).clip(0, 5)
        F["same_country"] = [float(x.country in v) for v in cand.countries]
        F["prev_club_here"] = [float(cid in v) for v in cand.clubs]
        for k, (lo_, hi_) in M.get("clip", {}).items(): F[k] = F[k].clip(lo_, hi_)
        for k, (a_, b_) in M["interactions"].items(): F[k] = F[a_] * (sit[b_] if b_ in sit else F[b_])
        contrib = {g: cal * sum(co.get(k, 0) * F[k] for k in ks if k in co) for g, ks in GROUPS.items()}
        cand["mgr_part"] = sum(contrib.values()) if len(cand) else []
        contrib = {g: v - float(v.mean()) for g, v in contrib.items()} if len(cand) else contrib
        cand["pred"] = situation_part + cand.mgr_part
        dprior = cal * (co.get("prior", 0) + sum(co.get(k, 0) * sit.get(b_, 0) for k, (a_, b_) in M["interactions"].items() if a_ == "prior"))
        cand["pred_sd"] = abs(dprior) * cand.sd
        V = M.get("validation_top_flights", {}); val, val_odds = V.get(f"{target}->{target}"), V.get(f"{target}->y19_odds")
        groups = list(GROUPS); model_name = "simulator"; context = None; ctx_phase = None
        # full decision model (top flights 2012+): club inputs at the decision date, candidate inputs rebuilt as of T
        EX, CTX = ext("model"), ext("context")
        if EX is not None and CTX is not None and tier == 1 and len(cand):
            ck = (cid, season, phase) if (cid, season, phase) in CTX.index else (cid, season, "pre") if (cid, season, "pre") in CTX.index else None
            if ck is not None:
                ctx_phase = ck[2]
                em = EX["models"][target]; row = CTX.loc[ck]
                raw = pd.DataFrame(index=cand.index)
                for c in DD.SIT: raw[c] = float(sit[c]) if c in sit else float(row[c]) if c in row and pd.notna(row[c]) else np.nan
                for c in ("prior", "exp_games", "first_job", "step_up", "age_c", "years_out_c", "same_country", "prev_club_here"): raw[c] = F[c].astype(float)
                raw["level_gap"] = F.level_gap_raw.astype(float)
                for c in DD.MGR:
                    if c in cand.columns and c not in raw: raw[c] = cand[c].astype(float)
                nat_ser = mg.nationality if "nationality" in mg else pd.Series(dtype=object)
                raw["mgr_foreign"] = [np.nan if (v is None or (isinstance(v, float) and np.isnan(v))) else float(v != x.country) for v in cand.index.map(nat_ser)]
                P = DD.predict(raw, em); Wc = DD.contributions(raw, em)
                r2 = raw.copy(); r2["prior"] = r2.prior + cand.sd; P2 = DD.predict(r2, em)
                situation_part = float(P.situation.iloc[0]); cand["mgr_part"] = P.manager.values; cand["pred"] = P.pred.values
                cand["pred_sd"] = (P2.pred - P.pred).abs().values
                contrib = {g: Wc[g] - float(Wc[g].mean()) for g in Wc.columns}; groups = list(Wc.columns)
                cal = em["calibration"]; mod = em; model_name = "extended"; val, val_odds = em["validation"].get(target), em["validation"].get("y19_odds")
                g_ = lambda c: None if c not in row or pd.isna(row[c]) else float(row[c])
                context = dict(as_of=str(row.get("as_of", ""))[:10], squad_value_m=(None if g_("sq_log_value_market") is None else round(math.exp(g_("sq_log_value_market")) / 1e6)),
                               squad_vs_league=g_("sq_value_rel_league"), squad_rank_pct=g_("sq_rank_pct"), age=g_("sq_age_top25"), net_spend_12m=g_("tr_before_net_spend_rel_squad"),
                               last_window_net=g_("win_last_net_rel"), u21_minutes=g_("used_u21_minutes_share"), new_signing_minutes=g_("used_new_signing_minutes_share"),
                               attendance_vs_league=g_("club_attendance_rel_league"), managers_3y=g_("club_managers_3y"), european_games=g_("club_european_games"),
                               league_value_m=(None if g_("lg_log_value_market") is None else round(math.exp(g_("lg_log_value_market")) / 1e6)))
        rng = 1.2816 * mod["resid_sd_19"]                      # 80% range of a single 19-game run around the expectation
        for g in contrib: cand[g] = contrib[g]
        # D. fit: his predicted part here minus his average predicted part at the league's other clubs (same season and situation)
        others = lg[lg.club_id != cid]
        if len(cand) and len(others):
            st_o = (others.strength_expected_preseason.fillna(others.strength) - e.mean()).values
            if model_name == "extended":
                rows_o = []
                for oc, so in zip(others.club_id, st_o):
                    ok_ = (oc, season, ctx_phase) if (oc, season, ctx_phase) in CTX.index else (oc, season, "pre") if (oc, season, "pre") in CTX.index else None
                    if ok_ is None: continue
                    ro = raw.copy(); orow = CTX.loc[ok_]
                    for c_ in DD.SIT:
                        if c_ in sit: continue
                        ro[c_] = float(orow[c_]) if c_ in orow and pd.notna(orow[c_]) else np.nan
                    ro["strong_team"] = so; ro["_club"] = oc; rows_o.append(ro)
                if rows_o:
                    RO = pd.concat(rows_o); PO = DD.predict(RO.drop(columns="_club"), em)
                    avg_o = pd.Series(PO.manager.values, index=RO.index).groupby(level=0).mean()
                    cand["fit"] = cand.mgr_part - avg_o
            else:
                acc = []
                for so in st_o:
                    sit_o = dict(sit, strong_team=float(so)); Fo = F.copy()
                    for k, (a_, b_) in M["interactions"].items(): Fo[k] = Fo[a_] * (sit_o[b_] if b_ in sit_o else Fo[b_])
                    acc.append(cal * sum(co.get(k, 0) * Fo[k] for ks in GROUPS.values() for k in ks if k in co))
                cand["fit"] = cand.mgr_part - pd.concat(acc, axis=1).mean(axis=1)
        # C. record at clubs like this one (descriptive: on later hires it did not predict beyond the overall record, see similar_record.py)
        SRj = sim_settings()
        if SRj and len(cand):
            CR = club_levels(); t_lg = CR.lg_rel.get((cid, season), np.nan)
            MMc = asof_table("matches"); MMc = MMc[MMc.manager_id.isin(cand.index) & (MMc.match_date < T)].join(CR, on=["club_id", "season"]).dropna(subset=["club_rel", "lg_rel"])
            if len(MMc) and pd.notna(t_lg):
                w = np.exp(-0.5 * (((MMc.club_rel - sit["strong_team"]) / SRj["h_club"]) ** 2 + ((MMc.lg_rel - t_lg) / SRj["h_league"]) ** 2))
                agg = pd.DataFrame({"m": MMc.manager_id, "w": w, "wo": w * MMc.op}).groupby("m").sum()
                cand["sim_record"] = agg.wo / (agg.w + SRj["k"]); cand["sim_games"] = agg.w
        # B. bands: cut-offs at the 20th and 80th percentile of the predicted part among real hires (only the top fifth beat the rest on later hires)
        bkey = f"extended:{target}" if model_name == "extended" else f"simulator:{target}:{'top_flight' if tier == 1 else 'lower_tiers'}"
        cut = band_cuts().get(bkey)
        if cut: cand["band"] = np.where(cand.mgr_part >= cut["hi"], "stands out", np.where(cand.mgr_part <= cut["lo"], "below typical", "typical"))
        else: cand["band"] = "typical"
        cand["band_rank"] = cand.band.map({"stands out": 0, "typical": 1, "below typical": 2})
        # E. brief match: weighted average of percentiles (within this list) of what the club asked for; missing attributes count as the middle
        BRIEF = {"youth": ("style_mgr_u21_share", 1, "gives minutes to under-21s"), "back3": ("style_mgr_back3", 1, "plays a back three"),
                 "back4": ("style_mgr_back3", -1, "plays a back four"), "twostr": ("style_mgr_two_strikers", 1, "plays two strikers"),
                 "exp": ("games", 1, "experience"), "record": ("est", 1, "track record"), "coaching": ("coaching", 1, "results beyond the XI"),
                 "budget": ("mgr_backing_hist", -1, "has needed little spending"), "young": ("age", -1, "younger")}
        wts = {}
        for part in brief.split(","):
            if ":" in part:
                k_, v_ = part.split(":", 1)
                if k_ in BRIEF and v_.strip().isdigit() and int(v_) > 0: wts[k_] = min(int(v_), 3)
        if wts and len(cand):
            score = 0.0; tops = {i: [] for i in cand.index}
            for k_, w_ in wts.items():
                col, sign, lab = BRIEF[k_]
                v = cand[col] if col in cand else pd.Series(np.nan, index=cand.index)
                pct = (sign * v).rank(pct=True).fillna(0.5)
                score = score + w_ * pct
                for i, pv in pct.items(): tops[i].append((w_ * (pv - 0.5), lab, pv, v.get(i)))
            cand["brief"] = 100 * score / sum(wts.values())
            ordn = lambda n: f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
            cand["brief_notes"] = pd.Series({i: [f"{lab} ({ordn(round(100 * pv))} percentile)" for _, lab, pv, val in sorted(t, reverse=True)[:2] if pd.notna(val)] for i, t in tops.items()})
        if sort == "brief" and "brief" in cand: cand = cand.sort_values("brief", ascending=False)
        elif sort == "fit" and "fit" in cand: cand = cand.sort_values("fit", ascending=False)
        else: cand = cand.sort_values(["band_rank", "pred"], ascending=[True, False])
        cn = D.clubs().set_index("club_id").canonical_name
        def num(v, d=3): return None if v is None or pd.isna(v) else round(float(v), d)
        rows = [dict(manager_id=int(i), name=c["name"], photo=(mg["image"].get(i) if "image" in mg else None), games=int(c.games), track=num(c.est),
                     coaching=num(c.get("coaching")), budget=num(c.get("budget")),
                     step_up=bool(F.step_up.get(i)), level_gap=num(F.level_gap_raw.get(i), 2), back_here=bool(F.prev_club_here.get(i)),
                     pred=num(c.pred), pred_lo=num(c.pred - 1.96 * c.pred_sd), pred_hi=num(c.pred + 1.96 * c.pred_sd), vs_avg=num(c.mgr_part - cand.mgr_part.mean()),
                     pts19=round(19 * float(c.pred), 1), pts19_lo=round(19 * (float(c.pred) - rng), 1), pts19_hi=round(19 * (float(c.pred) + rng), 1),
                     why={g: num(c[g]) for g in groups}, last=str(c["last"])[:10], first=str(c["first"])[:10], last_club=cn.get(c.last_club),
                     band=c.band, status=c.status, sim_record=num(c.get("sim_record")), fit=num(c.get("fit"), 4), age=num(c.get("age"), 1),
                     brief=num(c.get("brief"), 0), brief_notes=(c.get("brief_notes") if isinstance(c.get("brief_notes"), list) else None),
                     u21=num(c.get("style_mgr_u21_share"), 3), back3=num(c.get("style_mgr_back3"), 2), sim_games=(None if pd.isna(c.get("sim_games", np.nan)) else int(round(float(c.get("sim_games"))))), current_club=(cn.get(c.current_club) if pd.notna(c.current_club) else None), gap_last=num(c.gap_last, 2), gap_best=num(c.gap_best, 2),
                     last_league=lname(c.last_country, c.last_tier)) for i, c in cand.head(limit).iterrows()]
        state = None
        if ph is not None:
            state = dict(position=(None if pd.isna(ph.position) else int(ph.position)), clubs=int(ph.clubs), games_played=int(ph.games_played),
                         ppg=num(ph.ppg, 2), table_pct=num(ph.table_pct, 2), form=num(ph.pre_form, 2))
        band_counts = cand.band.value_counts().to_dict() if len(cand) else {}
        fit_sd = float(cand.fit.std()) if "fit" in cand and len(cand) > 1 else None
        return clean(dict(brief_weights=wts, max_age=max_age, nat=nat, sort=sort, fit_sd=fit_sd, band_counts=band_counts, band_cut=cut, realism=realism, avail=avail, filtered_out=int(n_filtered), bands_info=(bands() or {}).get(realism) if realism != "all" else None,
                          model=model_name, groups=groups, context=context, context_phase=ctx_phase, decision_date=str(T.date()), capped=bool(capped), data_end=str(data_end.date()),
                          state=state, incumbent=[mg.canonical_name.get(i) for i in incumbent],
                          available=True, club=cn.get(cid), league=lname(x.country, x.tier), season=season, label=label(season), tier=tier, view=view, situation=situation,
                          strong_team=round(sit["strong_team"], 3), baseline=round(situation_part, 3), calibration=round(cal, 2), range80=round(rng, 3),
                          validation=val, validation_odds=val_odds, candidates=int(len(cand)), rows=rows, seasons=[int(v) for v in mine.season]))

    @app.get("/api/research/status")
    def status():
        return {k: int(len(table(k))) for k in ("team_season_ratings", "manager_spell_performance", "manager_spell_components", "club_squad_values")}

    # ---------- manager ----------
    @app.get("/api/research/manager/{mid}")
    def manager(mid: int):
        s = spells()
        if s.empty: return {"available": False}
        mine = s[s.manager_id == mid].sort_values("start")
        if mine.empty: return {"available": True, "spells": [], "career": None}
        cn = D.clubs().set_index("club_id").canonical_name
        comp = table("manager_spell_components"); comp = comp.set_index("spell_id") if len(comp) else comp
        rows = []
        for r in mine.itertuples():
            est, sd = post(r.pts_above_exp_per_game, r.games)
            row = dict(spell_id=int(r.spell_id), club_id=int(r.club_id), club=cn.get(r.club_id, str(r.club_id)), league=lname(r.country, r.tier), tier=int(r.tier),
                       start=r.start, end=r.end, games=int(r.games), ppg=round(r.ppg, 2), expected=round(r.expected_ppg, 2), raw=round(r.pts_above_exp_per_game, 3),
                       est=round(est, 3), lo=round(est - 1.96 * sd, 3), hi=round(est + 1.96 * sd, 3))
            if len(comp) and r.spell_id in comp.index:
                c = comp.loc[r.spell_id]; row.update(budget=round(c.budget, 3), selection=round(c.selection, 3), coaching=round(c.coaching, 3))
            rows.append(row)
        C = careers(); me = C.loc[mid]
        ranked = C[C.games >= 100]; pct = None
        if mid in ranked.index: pct = round(100 * (ranked.est < me.est).mean())
        career = dict(games=int(me.games), raw=round(me.raw, 3), est=round(me.est, 3), lo=round(me.est - 1.96 * me.sd, 3), hi=round(me.est + 1.96 * me.sd, 3), percentile=pct, ranked=int(len(ranked)))
        if "coaching" in C and pd.notna(me.get("coaching")):
            career.update(c_games=int(me.c_games), coaching=round(me.coaching, 3), coaching_lo=round(me.coaching - 1.96 * me.coaching_sd, 3), coaching_hi=round(me.coaching + 1.96 * me.coaching_sd, 3),
                          budget=round(me.budget, 3), selection=round(me.selection, 3))
        return clean(dict(available=True, spells=rows, career=career))

    # ---------- club ----------
    @app.get("/api/research/club/{cid}")
    def club(cid: int):
        r = ratings()
        if r.empty: return {"available": False}
        mine = r[r.club_id == cid].sort_values("season")
        sq = table("club_squad_values"); sq = sq[sq.club_id == cid].set_index("season") if len(sq) else sq
        lg = r.groupby(["country", "tier", "season"]).rel.agg(["mean", "max", "min"])
        out = []
        for x in mine.itertuples():
            L = lg.loc[(x.country, x.tier, x.season)]
            out.append(dict(season=int(x.season), label=label(int(x.season)), league=lname(x.country, x.tier), tier=int(x.tier), rel=round(x.rel, 3),
                            rel_exp=None if pd.isna(getattr(x, "rel_exp", np.nan)) else round(x.rel_exp, 3), league_mean=round(L["mean"], 3), league_max=round(L["max"], 3), league_min=round(L["min"], 3),
                            squad_value=(None if len(sq) == 0 or x.season not in sq.index else float(sq.loc[x.season].squad_value_eur))))
        return clean(dict(available=True, seasons=out))

    # ---------- leagues ----------
    @app.get("/api/research/leagues")
    def leagues(s0: int = 2012, s1: int = 2026):
        r = ratings()
        if r.empty: return {"available": False}
        lv = r.groupby(["country", "tier", "season"]).rel.mean().reset_index()
        w = lv[(lv.season >= s0) & (lv.season <= s1)]
        summ = w.groupby(["country", "tier"]).rel.agg(["mean", "size"]).reset_index().sort_values("mean", ascending=False)
        series = {}
        for (c, t), g in lv.groupby(["country", "tier"]): series[lname(c, t)] = [dict(season=int(a), rel=round(b, 3)) for a, b in zip(g.season, g.rel)]
        return clean(dict(available=True, s0=s0, s1=s1, seasons=[int(r.season.min()), int(r.season.max())],
                          leagues=[dict(league=lname(x.country, x.tier), country=x.country, tier=int(x.tier), rel=round(x["mean"], 3), seasons=int(x["size"])) for _, x in summ.iterrows()],
                          series=series))

    @app.get("/api/research/translate")
    def translate(country: str, tier: int, season: int, ppg: float, show: str = "main"):
        """what a points rate in one league-season is worth in the others. Ranges come from the noise of one season's results
        (points per game over a season of n games have sd of about 1.3 / sqrt(n)); links between countries rest on European games only."""
        r = ratings()
        if r.empty: return {"available": False}
        if not 0 <= ppg <= 3: raise HTTPException(400, "Points per game must be between 0 and 3")
        cur = r[r.season == season]
        src = cur[(cur.country == country) & (cur.tier == tier)]
        if len(src) < 8: raise HTTPException(404, f"No ratings for {lname(country, tier)} in {label(season)}")
        ha0 = HA.get(country, 0.38)
        games = 38 if (country == "Scotland" and tier == 1) else 36 if country == "Scotland" else 2 * (len(src) - 1)
        se = 1.3 / math.sqrt(games); z = 1.2816                       # 80% range of a season's points per game around the side's true rate
        strength = strength_for(ppg, src.strength.values, ha0)
        s_lo = strength_for(max(0.0, ppg - z * se), src.strength.values, ha0); s_hi = strength_for(min(3.0, ppg + z * se), src.strength.values, ha0)
        epl = cur[(cur.country == "England") & (cur.tier == 1)].strength.mean()
        rel_all = r.assign(rel_=r.strength - r.season.map(r[(r.country == "England") & (r.tier == 1)].groupby("season").strength.mean()))
        span = rel_all.groupby(["country", "tier"]).rel_.agg(["min", "max"])
        res = []
        for (c, t), g in cur.groupby(["country", "tier"]):
            if len(g) < 8: continue
            same = (c == country and int(t) == tier)
            link = "same league" if same else "promotion, relegation and cups" if c == country else "European games" if (int(t) == 1 and tier == 1) else "European games, then promotion"
            strong = link in ("same league", "promotion, relegation and cups")
            if show == "main" and not (strong or link == "European games" or int(t) == 1): continue
            ha = HA.get(c, 0.38)
            p = ppg_vs(strength, g.strength.values, ha); p_lo = ppg_vs(s_lo, g.strength.values, ha); p_hi = ppg_vs(s_hi, g.strength.values, ha)
            above = int((g.strength.values > strength).sum())
            rank = "above every club" if above == 0 else "below every club" if above == len(g) else f"{above + 1}"
            mn, mx = span.loc[(c, t), "min"], span.loc[(c, t), "max"]
            beyond = "stronger than any club seen in this league" if strength - epl > mx else "weaker than any club seen in this league" if strength - epl < mn else None
            res.append(dict(league=lname(c, t), country=c, tier=int(t), ppg=round(p, 2), ppg_lo=round(p_lo, 2), ppg_hi=round(p_hi, 2), position=rank, clubs=int(len(g)),
                            same=same, link=link, strong_link=strong, beyond=beyond))
        res.sort(key=lambda x: -x["ppg"])
        return clean(dict(available=True, source=lname(country, tier), season=season, label=label(season), ppg=ppg, strength_rel=round(strength - epl, 3),
                          strength_rel_lo=round(s_lo - epl, 3), strength_rel_hi=round(s_hi - epl, 3), games=games, se=round(se, 3), show=show, results=res))

    @app.get("/api/research/translate/options")
    def translate_options():
        r = ratings()
        if r.empty: return {"available": False}
        g = r.groupby(["country", "tier"]).season.agg(["min", "max"]).reset_index()
        return clean(dict(available=True, leagues=[dict(country=x.country, tier=int(x.tier), league=lname(x.country, x.tier), first=int(x["min"]), last=int(x["max"])) for _, x in g.iterrows()]))

    # ---------- rankings ----------
    @app.get("/api/research/rankings")
    def rankings(measure: str = "total", min_games: int = 100, active: bool = False, top: bool = False, limit: int = 100):
        C = careers()
        if C.empty: return {"available": False}
        mg = D.managers().set_index("manager_id")
        x = C.copy()
        if measure == "coaching":
            if "coaching" not in x: return {"available": False}
            x = x[x.c_games.fillna(0) >= min_games]; key, sdk = "coaching", "coaching_sd"
        else:
            x = x[x.games >= min_games]; key, sdk = "est", "sd"
        if active: x = x[x["last"] >= x["last"].max() - pd.Timedelta(days=200)]
        if top: x = x[x.top > 0]
        x = x.sort_values(key, ascending=False)
        n = len(x); x = x.head(limit)
        cn = D.clubs().set_index("club_id").canonical_name; s = spells()
        lastclub = s.sort_values("end").groupby("manager_id").club_id.last()
        rows = [dict(manager_id=int(i), name=mg.canonical_name.get(i), photo=(mg["image"].get(i) if "image" in mg else None), games=int(r.games if measure != "coaching" else r.c_games),
                     est=round(r[key], 3), lo=round(r[key] - 1.96 * r[sdk], 3), hi=round(r[key] + 1.96 * r[sdk], 3), raw=round(r.raw, 3), first=str(r["first"])[:4], last=str(r["last"])[:4],
                     club=cn.get(lastclub.get(i)), budget=(None if measure != "coaching" else round(r.budget, 3)), selection=(None if measure != "coaching" else round(r.selection, 3)))
                for i, r in x.iterrows()]
        return clean(dict(available=True, measure=measure, total=n, rows=rows))

    @app.post("/api/research/refresh")
    def refresh():
        _cache.clear(); return {"ok": True}
