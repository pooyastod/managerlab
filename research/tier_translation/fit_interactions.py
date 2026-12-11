"""Fit: does the manager's prior (track record) count more or less depending on squad, money, club and style? WLS, manager-clustered SEs, each interaction tested on its own next to the baseline."""
import numpy as np, pandas as pd, statsmodels.api as sm, warnings; warnings.filterwarnings("ignore")
from statsmodels.stats.multitest import multipletests
exec(open("groups_model.py").read().split("tr = D[D.start")[0])          # same data prep and variable groups
Z = lambda s: (s.fillna(s.median()) - s.mean()) / s.std()
mods = {"squad value vs league": "sq_value_rel_league", "squad age": "sq_age_top25", "star concentration": "sq_top3_share", "squad momentum": "sq_momentum_12m",
        "net spend before": "tr_before_net_spend_rel_squad", "net spend after (backing)": "tr_after_net_spend_rel_squad", "new-signing minutes": "used_new_signing_minutes_share",
        "U21 minutes": "used_u21_minutes_share", "foreign minutes": "used_foreign_minutes_share", "club turnover (managers 3y)": "club_managers_3y",
        "attendance vs league": "club_attendance_rel_league", "European games": "club_european_games", "league strength vs EPL": "lg_strength_vs_epl", "league inequality": "lg_gini",
        "back-3 fit": "style_fit_back3", "two-striker fit": "style_fit_strikers", "age gap (manager's usual - club)": "style_age_gap", "foreign manager": "mgr_foreign"}
rows = []
for y in ("y19", "y19_sq", "y19_odds"):
    d = D[D[y].notna()].copy()
    for lab, v in mods.items():
        X = d[BASE].copy(); X["m"] = Z(d[v]); X["prior x m"] = X.m * d.prior
        if lab in ("back-3 fit", "two-striker fit", "age gap (manager's usual - club)"):
            X["has"] = d[v].notna().astype(float)
        f = sm.WLS(d[y], sm.add_constant(X), weights=d.n19).fit(cov_type="cluster", cov_kwds={"groups": d.manager_id})
        rows.append(dict(outcome=y, modifier=lab, main_per_sd=f.params["m"], prior_x_mod=f.params["prior x m"], se=f.bse["prior x m"], p=f.pvalues["prior x m"], n=len(d)))
R = pd.DataFrame(rows); R["q_fdr"] = R.groupby("outcome").p.transform(lambda p: multipletests(p, method="fdr_bh")[1])
R.to_csv("out/fit_interactions.csv", index=False); pd.set_option("display.width", 200); print(R.round(3).to_string(index=False))
