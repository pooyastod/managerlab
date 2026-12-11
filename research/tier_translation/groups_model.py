"""Does each variable group improve the prediction of a new manager's first 19 games? Top-flight hires from 2012-13.
Train: hires before 2019-07; test: hires from 2019-07. Outcomes: y19 (vs rating expectation), y19_sq (vs squad-value baseline), y19_odds (vs bookmakers).
Gain = test weighted R2 of (baseline + group) minus baseline; 90% interval from a paired bootstrap over test hires (models fixed)."""
import numpy as np, pandas as pd, statsmodels.api as sm
from sklearn.linear_model import RidgeCV
from sklearn.ensemble import HistGradientBoostingRegressor
H = pd.read_csv("hires_model.csv", parse_dates=["start"]); H = H[(H.tier == 1) & (H.start >= "2012-07-01")]
V = pd.read_csv("hire_vars.csv"); D = H.merge(V, on="spell_id")
L = lambda x: np.log(x.clip(lower=1))
D["sq_log_value_market"] = L(D.sq_value_market_2025); D["sq_rank_pct"] = D.sq_value_rank / D.lg_clubs
D["tr_before_net_mv_rel_squad"] = D.tr_before_net_mv_market_2025 / D.sq_value_market_2025
for c in ("tr_before_arrivals", "tr_before_departures", "tr_before_paid_arrivals", "tr_after_arrivals", "tr_after_paid_arrivals", "club_prev_manager_games", "style_prev_games"): D[c + "_log"] = np.log1p(D[c])
D["lg_log_value_market"] = L(D.lg_value_market_2025); D["year_trend"] = np.log(D.inflation_football_to_2025)
for c in ("tr_before_net_spend_rel_squad", "tr_before_gross_spend_rel_squad", "tr_after_net_spend_rel_squad", "tr_after_gross_spend_rel_squad", "tr_before_net_mv_rel_squad"): D[c] = D[c].clip(-1.5, 1.5)
BASE = ["prior", "exp_games", "first_job", "step_up", "age_c", "mid_season", "bottom", "top", "pre_form", "strong_team",
        "prior x mid_season", "prior x bottom", "prior x strong_team", "exp x bottom", "exp x strong_team", "first_job x mid_season", "age x bottom", "step_up x strong_team"]
G = {"A squad at hire": ["sq_log_value_market", "sq_value_rel_league", "sq_rank_pct", "sq_value_share", "sq_top11_share", "sq_top3_share", "sq_depth_players", "sq_age_top25",
                         "sq_age_value_weighted", "sq_share_def", "sq_share_mid", "sq_share_att", "sq_star_rel", "sq_momentum_12m", "sq_foreign_share"],
     "B players used": ["used_players_10g", "used_age_minutes", "used_u21_minutes_share", "used_u23_minutes_share", "used_foreign_minutes_share", "used_new_signing_minutes_share", "used_minutes_concentration"],
     "C transfers before": ["tr_before_net_spend_rel_squad", "tr_before_gross_spend_rel_squad", "tr_before_net_mv_rel_squad", "tr_before_arrivals_log", "tr_before_departures_log", "tr_before_paid_arrivals_log"],
     "D league": ["lg_log_value_market", "lg_gini", "lg_growth_12m", "lg_strength_vs_epl", "year_trend"],
     "E club context": ["club_managers_3y", "club_prev_manager_games_log", "club_attendance_rel_league", "club_european_games", "club_promoted"],
     "F style and background": ["style_fit_back3", "style_fit_strikers", "style_age_gap", "style_mgr_u21_share", "style_mgr_back3", "style_mgr_formations_used", "mgr_foreign", "style_prev_games_log"]}
G_AFTER = {"C' transfers after hire (partly outcome)": ["tr_after_net_spend_rel_squad", "tr_after_gross_spend_rel_squad", "tr_after_arrivals_log", "tr_after_paid_arrivals_log"]}
tr = D[D.start < "2019-07-01"].copy(); te = D[D.start >= "2019-07-01"].copy()
def prep(cols):
    """median-impute from train, add missing flags, standardise from train"""
    Xa, Xb = tr[cols].copy(), te[cols].copy()
    for c in cols:
        if D[c].isna().any():
            Xa[c + "_na"] = Xa[c].isna().astype(float); Xb[c + "_na"] = Xb[c].isna().astype(float)
        m = Xa[c].median(); Xa[c] = Xa[c].fillna(m); Xb[c] = Xb[c].fillna(m)
    mu, sd = Xa.mean(), Xa.std().replace(0, 1)
    return (Xa - mu) / sd, (Xb - mu) / sd
def wr2(y, p, w): return 1 - np.average((y - p) ** 2, weights=w) / np.average((y - np.average(y, weights=w)) ** 2, weights=w)
rng = np.random.default_rng(0); B = 2000
rows = []
for y in ("y19", "y19_sq", "y19_odds"):
    a, b = tr[tr[y].notna()], te[te[y].notna()]
    ia, ib = tr[y].notna().values, te[y].notna().values
    preds = {}
    for name, cols in [("baseline", BASE)] + [(g, BASE + c) for g, c in {**G, **G_AFTER}.items()] + [("all pre-hire groups", BASE + sum(G.values(), []))]:
        Xa, Xb = prep(cols); Xa, Xb = Xa[ia], Xb[ib]
        r = RidgeCV(alphas=np.logspace(-1, 4, 30)).fit(Xa, a[y], sample_weight=a.n19)
        gb = HistGradientBoostingRegressor(max_depth=3, learning_rate=0.03, max_iter=300, min_samples_leaf=60, l2_regularization=1.0, random_state=0)
        gb.fit(a[cols], a[y], sample_weight=a.n19)
        preds[name] = (r.predict(Xb), gb.predict(b[cols]))
    yb, wb = b[y].values, b.n19.values
    idx = rng.integers(0, len(yb), size=(B, len(yb)))
    for name, (pl, pg) in preds.items():
        for model, p, p0 in (("ridge", pl, preds["baseline"][0]), ("trees", pg, preds["baseline"][1])):
            r2 = wr2(yb, p, wb); g = r2 - wr2(yb, p0, wb)
            boots = [wr2(yb[i], p[i], wb[i]) - wr2(yb[i], p0[i], wb[i]) for i in idx[:B]]
            rows.append(dict(outcome=y, group=name, model=model, test_r2=r2, gain=g, gain_lo=np.percentile(boots, 5), gain_hi=np.percentile(boots, 95), n_train=len(a), n_test=len(b)))
R = pd.DataFrame(rows); R.to_csv("out/group_gains.csv", index=False)
pd.set_option("display.width", 200)
print(R.pivot_table(index="group", columns=["outcome", "model"], values="gain").round(4).to_string())
print(R[R.group != "baseline"].assign(ci=lambda r: r.gain_lo.round(3).astype(str) + " to " + r.gain_hi.round(3).astype(str))[["outcome","model","group","gain","ci"]].round(4).to_string(index=False))
print(R[R.group == "baseline"][["outcome", "model", "test_r2", "n_train", "n_test"]].round(4).to_string())
# which single variables carry the signal: full-sample WLS, baseline + one group at a time, manager-clustered SEs, standardised effects (goal difference per game per 1 SD)
coef = []
for y in ("y19", "y19_sq", "y19_odds"):
    d = D[D[y].notna()]
    for g, cols in {**G, **G_AFTER}.items():
        for c in cols:   # one variable at a time next to the baseline: readable effects, no collinearity between related measures
            X = d[BASE].copy(); X[c] = (d[c].fillna(d[c].median()) - d[c].mean()) / (d[c].std() or 1)
            f = sm.WLS(d[y], sm.add_constant(X), weights=d.n19).fit(cov_type="cluster", cov_kwds={"groups": d.manager_id})
            coef.append(dict(outcome=y, group=g, var=c, effect_per_sd=f.params[c], se=f.bse[c], p=f.pvalues[c]))
C = pd.DataFrame(coef); C.to_csv("out/group_coefs.csv", index=False)
from statsmodels.stats.multitest import multipletests
C["q_fdr"] = C.groupby("outcome").p.transform(lambda p: multipletests(p, method="fdr_bh")[1]); C.to_csv("out/group_coefs.csv", index=False)
print(C[C.p < 0.05].round(4).sort_values(["outcome", "p"]).to_string(index=False))
