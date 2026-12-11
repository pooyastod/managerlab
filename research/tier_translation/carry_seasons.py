import numpy as np, pandas as pd, statsmodels.api as sm
tm = pd.read_parquet("tmr_x.parquet")
for c in ("op","opgd"): tm[c] = tm[c] - tm.groupby(["country","season","division_level"])[c].transform("mean")
rel = tm[tm.reliability.isin(["verified","high","medium"]) & tm.manager_id.notna()]
k = 46
MS = rel.groupby(["manager_id","club_id","season"]).agg(country=("country","first"), tier=("division_level","first"), n=("op","size"), op=("op","mean"), opgd=("opgd","mean")).reset_index()
MS = MS[MS.n >= 15]
MS = MS.sort_values(["manager_id","club_id","season"])
nx = MS.groupby(["manager_id","club_id"]).shift(-1)
pr = MS.assign(B_season=nx.season, B_tier=nx.tier, B_n=nx.n, B_op=nx.op, B_opgd=nx.opgd).dropna(subset=["B_op"])
pr = pr[pr.B_season == pr.season + 1]
pr["move"] = np.select([pr.B_tier < pr.tier, pr.B_tier > pr.tier], ["promoted (same manager, same club)", "relegated (same manager, same club)"], "same tier (same manager, same club)")
# season-level shrinkage: k per season of ~40 games -> reliability n/(n+k)
pr["op_shrunk"] = pr.op * pr.n / (pr.n + k)
rows = []
for mv, g in pr.groupby("move"):
    for y, x in [("B_op","op_shrunk"), ("B_opgd","opgd")]:
        f = sm.WLS(g[y], sm.add_constant(g[[x]]), weights=g.B_n).fit(cov_type="HC1")
        rows.append(dict(move=mv, scale="points" if y == "B_op" else "goal diff", n=len(g), slope=round(f.params[x], 3), se=round(f.bse[x], 3),
                         before=round(g[x.replace("_shrunk","")].mean(), 3), after=round(g[y].mean(), 3)))
print(pd.DataFrame(rows).to_string(index=False))
# same for different-club moves on the goal scale (robustness of the spell result)
pairs = pd.read_csv("manager_moves.csv")
pairs["opgd_shrunk"] = pairs.opgd * pairs.n / (pairs.n + k)
rows = []
for mv, g in pairs.groupby("move"):
    if len(g) < 25: continue
    f = sm.WLS(g.B_opgd, sm.add_constant(g[["opgd_shrunk"]]), weights=g.B_n).fit(cov_type="HC1")
    rows.append(dict(move=mv, n=len(g), slope_goal_scale=round(f.params["opgd_shrunk"], 3), se=round(f.bse["opgd_shrunk"], 3)))
print(pd.DataFrame(rows).to_string(index=False))
# era check for the different-club result
pairs["era"] = np.where(pd.to_datetime(pairs.B_start).dt.year >= 2008, "2008+", "<2008")
pairs["op_shrunk"] = pairs.op * pairs.n / (pairs.n + k)
for (mv, era), g in pairs[pairs.move.isin(["same tier","up 1 tier","down 1 tier"])].groupby(["move","era"]):
    f = sm.WLS(g.B_op, sm.add_constant(g[["op_shrunk"]]), weights=g.B_n).fit(cov_type="HC1")
    print(f"{mv:12} {era:6} n={len(g):4} slope={f.params['op_shrunk']:.3f} se={f.bse['op_shrunk']:.3f}")
