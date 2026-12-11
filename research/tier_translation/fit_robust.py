import numpy as np, pandas as pd, statsmodels.api as sm
H = pd.read_csv("hires_model.csv", parse_dates=["start"])
cols = ["prior","exp_games","first_job","step_up","age_c","mid_season","bottom","top","pre_form","strong_team","lower_tier","prior x mid_season","prior x strong_team","prior x bottom"]
keep = ["prior","step_up","mid_season","bottom","top","prior x mid_season","prior x strong_team","prior x bottom"]
res = {}
for name, y, filt in [("rating baseline, all", "y19", H.y19.notna()),
                      ("rating baseline, top flights 2012+", "y19", (H.tier == 1) & (H.start >= "2012-07-01")),
                      ("squad-value baseline, top flights 2012+", "y19_sq", H.y19_sq.notna() & (H.tier == 1) & (H.start >= "2012-07-01")),
                      ("bookmaker odds, 2000+", "y19_odds", H.y19_odds.notna())]:
    d = H[filt & H[y].notna()]
    f = sm.WLS(d[y], sm.add_constant(d[cols]), weights=d.n19).fit(cov_type="cluster", cov_kwds={"groups": d.manager_id})
    res[f"{name} (n={len(d)})"] = {k: f"{f.params[k]:+.3f}{'*' if f.pvalues[k] < 0.05 else ''} ({f.bse[k]:.3f})" for k in keep}
R = pd.DataFrame(res); print(R.to_string()); R.to_csv("fit_robustness.csv")
