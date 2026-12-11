"""Extended hiring decision model: everything we have (squad, players used, money incl. transfer windows, league, club, style, manager money
history) for top-flight hires 2012+. Ridge regression on standardised features (all variables kept, shrunk), checked on later hires.
Compares with the current simulator, adds blocks one at a time, and writes out/decision_model.json for the app."""
import json, sys, pathlib, numpy as np, pandas as pd, statsmodels.api as sm, warnings; warnings.filterwarnings("ignore")
from sklearn.linear_model import Ridge
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]) if len(pathlib.Path(__file__).resolve().parents) > 2 else ".")
for p in ("/home/claude/proj/fmap", str(pathlib.Path(__file__).resolve().parents[2])):
    if p not in sys.path: sys.path.insert(0, p)
from web import decision_design as DD

D = DD.prepare(pd.read_csv("decision_data.csv", parse_dates=["start"]))
SIM_SIT = ["mid_season", "bottom", "top", "pre_form", "strong_team"]
SIM_MGR = ["prior", "exp_games", "first_job", "step_up", "age_c", "level_gap", "years_out_c", "same_country", "prev_club_here"]
SIM_INT = ["prior x mid_season", "prior x bottom", "prior x strong_team", "exp x bottom", "exp x strong_team", "first_job x mid_season", "age x bottom", "step_up x strong_team", "level_gap x strong_team"]
NEW_SIT = [c for c in DD.SIT if c not in SIM_SIT]
NEW_MGR = [c for c in DD.MGR if c not in SIM_MGR]
NEW_INT = [c for c in DD.INTER if c not in SIM_INT]
BLOCKS = {"simulator (ridge)": SIM_SIT + SIM_MGR + SIM_INT,
          "+ club situation (squad, players, money, windows, league, club)": SIM_SIT + SIM_MGR + SIM_INT + NEW_SIT,
          "+ manager money and style history": SIM_SIT + SIM_MGR + SIM_INT + NEW_SIT + NEW_MGR,
          "everything (+ new manager x club terms)": SIM_SIT + SIM_MGR + SIM_INT + NEW_SIT + NEW_MGR + NEW_INT}
ALPHAS = np.logspace(0, 4, 17)

def wr2(y, p, w): return 1 - np.average((y - p) ** 2, weights=w) / np.average((y - np.average(y, weights=w)) ** 2, weights=w)

def pick_alpha(X, y, w, start, alphas=ALPHAS):
    """alpha by time-ordered validation inside the training rows (fit on the first 70%, score on the last 30%)"""
    o = start.rank(pct=True).values > 0.7; best = None
    for a in alphas:
        m = Ridge(alpha=a).fit(X[~o], y[~o], sample_weight=w[~o]); sc = wr2(y[o], m.predict(X[o]), w[o])
        if best is None or sc > best[0]: best = (sc, a)
    return best[1]

def fit(tr, y, cols, alpha=None, mscale=None):
    """two stages on one standardised design: (1) the club's expected result from club-situation columns; (2) what a candidate adds, fitted on
    out-of-fold residuals of stage 1 with manager columns and manager x club terms. Each stage has its own ridge penalty."""
    eng = DD.engineer(tr)[cols]; st = DD.fit_stats(eng); X = DD.to_matrix(eng, st)
    mc = DD.manager_columns(X.columns); sc_ = [c for c in X.columns if c not in mc]
    yy = tr[y].values; w = tr.n19.values
    a1 = alpha[0] if alpha else pick_alpha(X[sc_], yy, w, tr.start)
    # out-of-fold stage-1 predictions (5 folds by time) so stage 2 does not learn from stage 1's in-sample fit
    fold = pd.qcut(tr.start.rank(method="first"), 5, labels=False).values; oof = np.zeros(len(tr))
    for k in range(5):
        m1 = Ridge(alpha=a1).fit(X[sc_][fold != k], yy[fold != k], sample_weight=w[fold != k]); oof[fold == k] = m1.predict(X[sc_][fold == k])
    m1 = Ridge(alpha=a1).fit(X[sc_], yy, sample_weight=w)
    res = yy - oof; rc = res - np.average(res, weights=w)
    # proven manager terms (the simulator's) get a lighter penalty than the new ones: scaled up by s (penalty / s^2)
    proven = [c for c in mc if c in SIM_MGR + SIM_INT or (c.endswith("_na") and c[:-3] in SIM_MGR + SIM_INT)]
    def stage2(a, s_, rows=None):
        Xm = X[mc].copy(); Xm[proven] = Xm[proven] * s_
        idx = np.ones(len(Xm), bool) if rows is None else rows
        m = Ridge(alpha=a, fit_intercept=False).fit(Xm[idx], rc[idx], sample_weight=w[idx]); c = pd.Series(m.coef_, index=mc); c[proven] = c[proven] * s_
        return c
    if alpha: a2, s2 = alpha[1], alpha[2]
    else:
        o = tr.start.rank(pct=True).values > 0.7; best = None
        for a in ALPHAS:
            for s_ in (100,):          # proven terms effectively unpenalised (decided before looking at the test years); only the new terms' penalty is tuned
                c = stage2(a, s_, ~o); sc = wr2(rc[o], X[mc][o].values @ c.values, w[o])
                if best is None or sc > best[0]: best = (sc, a, s_)
        a2, s2 = best[1], best[2]
    c2 = stage2(a2, s2)
    coef = pd.concat([pd.Series(m1.coef_, index=sc_), c2])
    return dict(coef=coef.to_dict(), intercept=float(m1.intercept_ + np.average(res, weights=w)), stats=st, alpha=[float(a1), float(a2), float(s2)], calibration=1.0, cols=cols)

def score(model, d):
    """situation and manager parts with the model's own columns"""
    cols = model["cols"]; st = model["stats"]; co = pd.Series(model["coef"])
    X = DD.to_matrix(DD.engineer(d)[cols], st)[co.index]; Xn = DD.to_matrix(DD.engineer(DD.neutral(d, st))[cols], st)[co.index]
    full = model["intercept"] + X.values @ co.values; sit = model["intercept"] + Xn.values @ co.values
    return full, sit, full - sit

tr = D[D.start < "2019-07-01"]; te = D[D.start >= "2019-07-01"]
rows = []; fifths = []
for target in ("y19", "y19_sq"):
    for name, cols in BLOCKS.items():
        a = tr[tr[target].notna()]; mod = fit(a, target, cols)
        for y in ("y19", "y19_sq", "y19_odds"):
            t = te[te[y].notna()]; full, sit, mp = score(mod, t)
            g = sm.WLS(t[y].values, sm.add_constant(pd.DataFrame({"sit": sit, "mgr": mp})), weights=t.n19.values).fit(cov_type="cluster", cov_kwds={"groups": t.manager_id.values})
            q = pd.qcut(pd.Series(mp).rank(method="first"), 5, labels=False).values; res = t[y].values - sit
            gq = pd.DataFrame({"q": q, "r": res, "w": t.n19.values}).groupby("q").apply(lambda x: np.average(x.r, weights=x.w), include_groups=False)
            rows.append(dict(trained_on=target, model=name, n_features=len(cols), alpha_club=mod["alpha"][0], alpha_manager=mod["alpha"][1], proven_scale=mod["alpha"][2], outcome=y, test_r2=wr2(t[y].values, full, t.n19.values) if y == target else np.nan,
                             mgr_slope=g.params["mgr"], mgr_lo=g.conf_int().loc["mgr", 0], mgr_hi=g.conf_int().loc["mgr", 1], mgr_p=g.pvalues["mgr"],
                             sd_manager_part=float(np.std(mp)), top_minus_bottom_fifth=float(gq.iloc[-1] - gq.iloc[0])))
            fifths.append(pd.DataFrame({"trained_on": target, "model": name, "outcome": y, "fifth": range(1, 6), "realised_vs_situation": gq.values}))
R = pd.DataFrame(rows); R.to_csv("out/decision_validation.csv", index=False); pd.concat(fifths).to_csv("out/decision_fifths.csv", index=False)
pd.set_option("display.width", 250)
print(R.round(3).to_string(index=False))

# final models on all hires; calibration = out-of-sample slope of the full model on its own outcome (capped at 1)
FULL = BLOCKS["everything (+ new manager x club terms)"]; OUT = {}
for target in ("y19", "y19_sq"):
    r = R[(R.trained_on == target) & (R.model == "everything (+ new manager x club terms)") & (R.outcome == target)].iloc[0]
    alpha = [float(r.alpha_club), float(r.alpha_manager), float(r.proven_scale)]; d = D[D[target].notna()]
    mod = fit(d, target, FULL, alpha=alpha); mod["calibration"] = float(min(1.0, max(0.0, r.mgr_slope)))
    full, sit, mp = score(dict(mod, calibration=1.0), d); res = d[target].values - full; m19 = d.n19.values >= 19
    mod["resid_sd_19"] = float(np.sqrt(np.average(res[m19] ** 2, weights=d.n19.values[m19])))
    mod["validation"] = {o: dict(slope=float(x.mgr_slope), lo=float(x.mgr_lo), hi=float(x.mgr_hi), top_minus_bottom_fifth=float(x.top_minus_bottom_fifth))
                         for o, x in R[(R.trained_on == target) & (R.model == "everything (+ new manager x club terms)")].set_index("outcome").iterrows()}
    mod["n"] = int(len(d)); OUT[target] = mod
    co = pd.Series(mod["coef"]); top = co.abs().sort_values(ascending=False).head(25)
    print(f"\n{target}: alphas {alpha}, calibration {mod['calibration']:.2f}, resid sd {mod['resid_sd_19']:.3f}"); print(co[top.index].round(4).to_string())
json.dump(dict(models=OUT, sit=DD.SIT, mgr=DD.MGR, groups=DD.GROUPS, note="points per game above expectation, first 19 games; standardised ridge coefficients; see web/decision_design.py"),
          open("out/decision_model.json", "w"), indent=1, default=float)
