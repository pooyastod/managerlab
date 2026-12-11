import numpy as np, pandas as pd
from scipy.special import expit
from prep import load
m, t = load()
ts = pd.read_csv("ratings_full.csv"); ha = pd.read_csv("ha.csv", index_col=0).iloc[:, 0]; ol = pd.read_csv("ologit.csv", index_col=0).iloc[:, 0]
P = pd.read_csv("prior_filtered.csv")
b, c1, c2 = ol["b"], ol["c1"], ol["c2"]
# --- expected season strength from last season (filtered) ---
x = ts.dropna(subset=["tier"]).merge(P, on=["club_id","season"], how="left")
prevtier = t.assign(season=t.season + 1)[["club_id","season","tier"]].rename(columns={"tier": "ptier"})
x = x.merge(prevtier, on=["club_id","season"], how="left")
x["move"] = np.where(x.s_prev_filt.isna() | x.ptier.isna(), "new", np.where(x.tier < x.ptier, "prom", np.where(x.tier > x.ptier, "releg", "stay")))
x["ct"] = x.country + ":" + x.tier.astype(int).astype(str)
# OLS per move type: s = a[ct] + b_move * s_prev (new: a[ct,new] only)
import numpy.linalg as la
E = pd.Series(index=x.index, dtype=float); coefs = {}
for mv, g in x.groupby("move"):
    D = pd.get_dummies(g.ct).astype(float)
    if mv != "new": D["s_prev"] = g.s_prev_filt
    beta = la.lstsq(D.values, g.s.values, rcond=None)[0]; E[g.index] = D.values @ beta
    if mv != "new": coefs[mv] = round(beta[-1], 3)
x["s_exp"] = E
print("persistence of strength (slope on last season):", coefs)
print("pre-season expectation R2:", round(1 - ((x.s - x.s_exp) ** 2).sum() / ((x.s - x.s.mean()) ** 2).sum(), 3), " rmse", round(float(np.sqrt(((x.s - x.s_exp) ** 2).mean())), 3))
x[["club_id","season","country","tier","move","s","s_exp","s_prev_filt"]].to_csv("team_season_expect.csv", index=False)
# --- team-match expected points ---
tmr = pd.read_csv("data/tmr.csv.gz", parse_dates=["match_date"])
mi = m.set_index("match_id")[["season","country"]]
tmr = tmr.join(mi, on="match_id")
se = x.set_index(["club_id","season"]).s_exp; sf = ts.set_index(["club_id","season"]).s
own = se.reindex(pd.MultiIndex.from_arrays([tmr.club_id, tmr.season])).values
opp = sf.reindex(pd.MultiIndex.from_arrays([tmr.opponent_id, tmr.season])).values
h = ha.reindex("L:" + tmr.country).values
mu = np.where(tmr.home, h + own - opp, -(h + opp - own))      # expected GD from the club's point of view (home adv sign)
# probabilities from the club's perspective: transform via the home-perspective model
mu_home = np.where(tmr.home, h + own - opp, h + opp - own)
pa = expit(c1 - b * mu_home); pad = expit(c2 - b * mu_home)
p_win = np.where(tmr.home, 1 - pad, pa); p_draw = pad - pa
tmr["xpts"] = 3 * p_win + p_draw; tmr["xgd"] = mu
tmr["op"] = tmr.points - tmr.xpts; tmr["opgd"] = (tmr.goals_for - tmr.goals_against).clip(-6, 6) - tmr.xgd
tmr.to_parquet("tmr_x.parquet")
ok = tmr.xpts.notna()
print("team-matches with an expectation:", ok.sum(), "of", len(tmr), "| mean op", round(tmr.op[ok].mean(), 4))
print(tmr[ok].groupby("reliability").op.agg(["size","mean"]).round(3))
