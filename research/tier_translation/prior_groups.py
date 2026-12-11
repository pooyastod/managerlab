import numpy as np, pandas as pd, statsmodels.api as sm
from lib import *
tm = load_tm()
S = spells(tm, "op").reset_index()
mg = pd.read_csv("data/managers.csv.gz", parse_dates=["date_of_birth"]).set_index("manager_id")
S = S.sort_values(["manager_id","start"])
S["spell_no"] = S.groupby("manager_id").cumcount() + 1
S["career_games_before"] = S.groupby("manager_id").n.cumsum() - S.n
S["age"] = (S.start - S.manager_id.map(mg.date_of_birth)).dt.days / 365.25
S = S[~S.interim.astype(bool) & (S.n >= 10)]
late = S[S.start >= "1996-07-01"]                    # data start 1990: earlier 'first spells' are not real first jobs
late["exp"] = pd.cut(late.career_games_before, [-1, 0, 100, 300, 10000], labels=["first job in our data", "1-100 games before", "101-300 before", "300+ before"])
late["ageb"] = pd.cut(late.age, [0, 38, 45, 52, 100], labels=["<38", "38-45", "45-52", "52+"])
sd = tm[tm.reliability.isin(["verified","high","medium"])].op.std()
def grp(g):
    w = g.n; m = np.average(g.op, weights=w); noise = np.average(sd**2 / g.n, weights=w)
    var = np.average((g.op - m) ** 2, weights=w); tau = np.sqrt(max(var - noise, 0))
    return pd.Series(dict(spells=len(g), games=int(w.sum()), mean_op=round(m, 3), se=round(np.sqrt(var / len(g)), 3), true_sd=round(tau, 3)))
print(late.groupby("exp", observed=True).apply(grp).to_string())
print(late.groupby("ageb", observed=True).apply(grp).to_string())
print(late.groupby("tier").apply(grp).to_string())
# does a group prior predict the next spell better than shrinking to 0?
gm = late.groupby("exp", observed=True).apply(lambda g: np.average(g.op, weights=g.n))
late["prior_mean"] = late.exp.map(gm).astype(float)
k = 46
p = moves(S.set_index("spell_id"))
p = p.join(late.set_index("spell_id")[["prior_mean","exp"]], how="inner")
p["x0"] = p.op * p.n / (p.n + k)
p["xg"] = p.prior_mean + (p.op - p.prior_mean) * p.n / (p.n + k)
# next spell: experience group of B is never 'first job'; its prior = group of B
def wmse(pred, g): return np.average((g.B_op - pred) ** 2, weights=g.B_n)
same = p[p.move == "same tier"]
for name, col in [("shrink to 0", "x0"), ("shrink to group mean", "xg")]:
    f = sm.WLS(same.B_op, sm.add_constant(same[[col]]), weights=same.B_n).fit()
    print(name, "same-tier slope", round(f.params[col], 3), "weighted MSE", round(wmse(f.fittedvalues, same), 5))
gm.to_csv("prior_group_means.csv")
