import numpy as np, pandas as pd, statsmodels.api as sm
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.inspection import permutation_importance
H = pd.read_csv("hires.csv", parse_dates=["start"])
H = H[~H.interim.astype(bool) & (H.n19 >= 10) & (H.start >= "1996-07-01")].copy()
H["exp_games"] = np.log1p(H.prev_w); H["first_job"] = (H.prev_w == 0).astype(int)
H["step_up"] = ((H.prev_tier_best > H.tier) | (H.prev_w == 0)).astype(int)        # never managed at this level before
H["age"] = H.age.fillna(H.age.median()); H["age_c"] = (H.age - 47) / 10
H["bottom"] = ((H.table_pct >= 0.8) & (H.mid_season == 1)).astype(int)            # bottom fifth of the table at a mid-season hire
H["top"] = ((H.table_pct <= 0.3) & (H.mid_season == 1)).astype(int)
H["pre_form"] = H.pre_form.fillna(0); H["lower_tier"] = (H.tier > 1).astype(int)
H["strong_team"] = H.s_exp_rel                                                     # pre-season expected strength vs league mean
H["prior"] = H.prior_x
base = ["prior","exp_games","first_job","step_up","age_c","mid_season","bottom","top","pre_form","strong_team","lower_tier"]
inter = {"prior x mid_season":("prior","mid_season"), "prior x bottom":("prior","bottom"), "prior x strong_team":("prior","strong_team"), "prior x lower_tier":("prior","lower_tier"),
         "exp x bottom":("exp_games","bottom"), "exp x strong_team":("exp_games","strong_team"), "first_job x mid_season":("first_job","mid_season"),
         "age x bottom":("age_c","bottom"), "step_up x strong_team":("step_up","strong_team"), "step_up x lower_tier":("step_up","lower_tier")}
for k, (a, b) in inter.items(): H[k] = H[a] * H[b]
tr = H[H.start < "2016-07-01"]; te = H[H.start >= "2016-07-01"]
def wr2(y, p, w): return 1 - np.average((y - p) ** 2, weights=w) / np.average((y - np.average(y, weights=w)) ** 2, weights=w)
out = {}
for name, cols in [("linear", base), ("linear + interactions", base + list(inter))]:
    f = sm.WLS(tr.y19, sm.add_constant(tr[cols]), weights=tr.n19).fit(cov_type="HC1")
    out[name] = wr2(te.y19, f.predict(sm.add_constant(te[cols], has_constant="add")), te.n19)
    if name == "linear + interactions": fi = f
# full-sample interaction model for interpretation
ff = sm.WLS(H.y19, sm.add_constant(H[base + list(inter)]), weights=H.n19).fit(cov_type="cluster", cov_kwds={"groups": H.manager_id})
gb = HistGradientBoostingRegressor(max_depth=3, learning_rate=0.03, max_iter=300, min_samples_leaf=60, l2_regularization=1.0, random_state=0)
gb.fit(tr[base], tr.y19, sample_weight=tr.n19); out["boosted trees"] = wr2(te.y19, gb.predict(te[base]), te.n19)
print("train", len(tr), "test", len(te)); print("out-of-sample weighted R2:", {k: round(v, 4) for k, v in out.items()})
pi = permutation_importance(gb, te[base], te.y19, sample_weight=te.n19, n_repeats=20, random_state=0)
print("boosted-tree permutation importance (test):", pd.Series(pi.importances_mean, index=base).sort_values(ascending=False).round(4).to_dict())
T = pd.DataFrame({"coef": ff.params, "se": ff.bse, "p": ff.pvalues}).round(4); print(T.to_string())
T.to_csv("fit_coefs.csv"); H.to_csv("hires_model.csv", index=False)
# noise ceiling: how much of y19 variance could any model explain? (true spread of manager-club effect vs 19-game noise)
sd_match = 1.21; noise = np.average(sd_match**2 / H.n19, weights=H.n19); tot = np.average((H.y19 - np.average(H.y19, weights=H.n19))**2, weights=H.n19)
print(f"y19 variance {tot:.4f}, of which pure match noise {noise:.4f} -> best possible R2 about {1 - noise/tot:.3f}")
