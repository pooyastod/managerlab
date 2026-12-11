"""Feature design for the extended hiring decision model (top flights, 2012+). Shared by research/tier_translation/decision_model.py
(fitting, validation) and web/research.py (scoring candidates), so both build exactly the same columns.
Raw inputs: one row per (club situation, candidate). Situation columns describe the club at the decision date; manager columns describe the
candidate from spells that ended before it. Interactions and fit/gap terms depend on both and count as manager terms."""
import numpy as np, pandas as pd

SIT = ["mid_season", "bottom", "top", "pre_form", "strong_team",
       # A squad at the decision date
       "sq_log_value_market", "sq_value_rel_league", "sq_rank_pct", "sq_top11_share", "sq_top3_share", "sq_depth_players", "sq_age_top25", "sq_age_value_weighted",
       "sq_share_def", "sq_share_mid", "sq_share_att", "sq_star_rel", "sq_momentum_12m", "sq_foreign_share",
       # B players used in the last 10 league games
       "used_players_10g", "used_age_minutes", "used_u21_minutes_share", "used_foreign_minutes_share", "used_new_signing_minutes_share", "used_minutes_concentration",
       # C money: last 12 months and last completed window
       "tr_before_net_spend_rel_squad", "tr_before_gross_spend_rel_squad", "tr_before_net_mv_rel_squad", "tr_before_arrivals_log", "tr_before_departures_log", "tr_before_paid_arrivals_log",
       "win_last_net_rel", "win_last_gross_rel", "win_in_window", "win_last_is_summer",
       # D league
       "lg_log_value_market", "lg_gini", "lg_growth_12m", "lg_strength_vs_epl", "year_trend",
       # E club
       "club_managers_3y", "club_prev_manager_games_log", "club_attendance_rel_league", "club_european_games", "club_promoted",
       # club style in its last 10 games
       "style_club_back3", "style_club_two_strikers", "style_club_age_used"]
MGR = ["prior", "exp_games", "first_job", "step_up", "age_c", "level_gap", "years_out_c", "same_country", "prev_club_here",
       "mgr_backing_hist", "mgr_gross_hist", "mgr_club_level_hist", "style_mgr_back3", "style_mgr_two_strikers", "style_mgr_u21_share", "style_mgr_age_used",
       "style_mgr_formations_used", "style_prev_games_log", "mgr_foreign"]
# manager x situation terms: (name, function of the raw frame)
INTER = {
    "prior x mid_season": lambda d: d.prior * d.mid_season, "prior x bottom": lambda d: d.prior * d.bottom, "prior x strong_team": lambda d: d.prior * d.strong_team,
    "exp x bottom": lambda d: d.exp_games * d.bottom, "exp x strong_team": lambda d: d.exp_games * d.strong_team, "first_job x mid_season": lambda d: d.first_job * d.mid_season,
    "age x bottom": lambda d: d.age_c * d.bottom, "step_up x strong_team": lambda d: d.step_up * d.strong_team, "level_gap x strong_team": lambda d: d.level_gap * d.strong_team,
    "prior x squad value": lambda d: d.prior * d.sq_value_rel_league, "prior x net spend before": lambda d: d.prior * d.tr_before_net_spend_rel_squad,
    "prior x club turnover": lambda d: d.prior * d.club_managers_3y, "prior x European games": lambda d: d.prior * d.club_european_games,
    "prior x league strength": lambda d: d.prior * d.lg_strength_vs_epl,
    "club level gap": lambda d: d.mgr_club_level_hist - d.sq_value_rel_league, "club level gap abs": lambda d: (d.mgr_club_level_hist - d.sq_value_rel_league).abs(),
    "backing x squad value": lambda d: d.mgr_backing_hist * d.sq_value_rel_league,
    "back-3 fit": lambda d: 1 - (d.style_mgr_back3 - d.style_club_back3).abs(), "two-striker fit": lambda d: 1 - (d.style_mgr_two_strikers - d.style_club_two_strikers).abs(),
    "age-profile gap abs": lambda d: (d.style_mgr_age_used - d.style_club_age_used).abs(), "youth match": lambda d: d.style_mgr_u21_share * d.used_u21_minutes_share,
    "foreign x league strength": lambda d: d.mgr_foreign * d.lg_strength_vs_epl}
GROUPS = {"record": ["prior", "prior x mid_season", "prior x bottom", "prior x strong_team", "prior x squad value", "prior x net spend before", "prior x club turnover",
                     "prior x European games", "prior x league strength"],
          "experience": ["exp_games", "first_job", "step_up", "age_c", "exp x bottom", "exp x strong_team", "first_job x mid_season", "age x bottom", "step_up x strong_team"],
          "career path": ["level_gap", "years_out_c", "same_country", "prev_club_here", "level_gap x strong_team", "mgr_foreign", "foreign x league strength"],
          "money and club level": ["mgr_backing_hist", "mgr_gross_hist", "mgr_club_level_hist", "club level gap", "club level gap abs", "backing x squad value"],
          "style fit": ["style_mgr_back3", "style_mgr_two_strikers", "style_mgr_u21_share", "style_mgr_age_used", "style_mgr_formations_used", "style_prev_games_log",
                        "back-3 fit", "two-striker fit", "age-profile gap abs", "youth match"]}
CLIP = {"level_gap": (-1.04, 1.05), "years_out_c": (0, 5)}

def prepare(D):
    """derived raw columns from hire_vars-style columns (same transforms for hires and club contexts)"""
    D = D.copy(); L = lambda x: np.log(x.clip(lower=1))
    D["sq_log_value_market"] = L(D.sq_value_market_2025); D["sq_rank_pct"] = D.sq_value_rank / D.lg_clubs
    D["tr_before_net_mv_rel_squad"] = D.tr_before_net_mv_market_2025 / D.sq_value_market_2025
    for c in ("tr_before_arrivals", "tr_before_departures", "tr_before_paid_arrivals", "club_prev_manager_games", "style_prev_games"):
        if c in D: D[c + "_log"] = np.log1p(D[c])
    D["lg_log_value_market"] = L(D.lg_value_market_2025); D["year_trend"] = np.log(D.inflation_football_to_2025)
    for c in ("tr_before_net_spend_rel_squad", "tr_before_gross_spend_rel_squad", "tr_before_net_mv_rel_squad", "win_last_net_rel", "win_last_gross_rel"):
        if c in D: D[c] = D[c].clip(-1.5, 1.5)
    return D

def engineer(raw):
    """raw frame (SIT + MGR columns, NaN allowed) -> engineered frame with interactions; NaN preserved"""
    d = raw.copy()
    for c in SIT + MGR:
        if c not in d: d[c] = np.nan
    for c, (lo, hi) in CLIP.items(): d[c] = d[c].clip(lo, hi)
    for k, f in INTER.items(): d[k] = f(d)
    return d[SIT + MGR + list(INTER)]

def fit_stats(eng):
    """medians for imputing, and mean/sd after imputing (+ missing flags for columns that have gaps)"""
    med = eng.median(); na_cols = [c for c in eng.columns if eng[c].isna().any()]
    X = to_matrix(eng, dict(median=med.to_dict(), na_cols=na_cols, mean={}, sd={}), standardise=False)
    return dict(median={k: (None if pd.isna(v) else float(v)) for k, v in med.items()}, na_cols=na_cols, mean=X.mean().to_dict(), sd=X.std().replace(0, 1).to_dict())

def to_matrix(eng, st, standardise=True):
    X = eng.copy()
    for c in st["na_cols"]: X[c + "_na"] = eng[c].isna().astype(float)
    for c in eng.columns: X[c] = X[c].fillna(st["median"].get(c) if st["median"].get(c) is not None else 0.0)
    if standardise: X = (X - pd.Series(st["mean"])) / pd.Series(st["sd"])
    return X

def manager_columns(cols):
    sit = set(SIT) | {c + "_na" for c in SIT}
    return [c for c in cols if c not in sit]

def neutral(raw, st):
    """same situations, every manager feature at the training median (no missing flags): the 'neutral candidate'"""
    n = raw.copy()
    for c in MGR: n[c] = st["median"].get(c)
    return n

def contributions(raw, model):
    """per-row contribution of each manager group (standardised coefficient x (x - neutral x)), calibrated; reasons shown in the app"""
    st = model["stats"]; co = pd.Series(model["coef"])
    X = to_matrix(engineer(raw), st); Xn = to_matrix(engineer(neutral(raw, st)), st)
    diff = (X - Xn)[co.index] * co
    out = {}
    for g, cols in GROUPS.items():
        cc = [c for c in diff.columns if c in cols or (c.endswith("_na") and c[:-3] in cols)]
        out[g] = model["calibration"] * diff[cc].sum(axis=1)
    return pd.DataFrame(out)

def predict(raw, model):
    """situation part (neutral candidate), manager part (calibrated) and total"""
    st = model["stats"]; co = pd.Series(model["coef"])
    X = to_matrix(engineer(raw), st)[co.index]; Xn = to_matrix(engineer(neutral(raw, st)), st)[co.index]
    full = model["intercept"] + X.values @ co.values; sit = model["intercept"] + Xn.values @ co.values
    mgr = model["calibration"] * (full - sit)
    return pd.DataFrame({"situation": sit, "manager": mgr, "pred": sit + mgr}, index=raw.index)
