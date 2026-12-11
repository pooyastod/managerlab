import numpy as np, pandas as pd, statsmodels.api as sm
from lib import *
tm = load_tm()
rel = tm[tm.reliability.isin(["verified","high","medium"]) & tm.manager_id.notna()]
S_all = spells(tm, "op")                       # rating-baseline spells, all years
sp = pd.read_csv("data/spells.csv.gz", parse_dates=["first_match","last_match"])
r = rel.merge(sp[["spell_id","club_id","manager_id","first_match","last_match"]], on=["club_id","manager_id"])
r = r[(r.match_date >= r.first_match) & (r.match_date <= r.last_match)].sort_values(["spell_id","match_date"])
r["g"] = r.groupby("spell_id").cumcount()
# spell variance diagnostics
for col in ["op","op_odds"]:
    s = r.dropna(subset=[col]).groupby("spell_id")[col].agg(["mean","size"]); s = s[s["size"] >= 38]
    print(col, "spell sd", round(s["mean"].std(), 3), "noise sd", round(np.sqrt((r[col].var() / s["size"]).mean()), 3))
# by game number within spell: mean over-performance vs odds and vs rating
r["bucket"] = pd.cut(r.g, [-1, 9, 19, 37, 75, 10000], labels=["1-10","11-20","21-38","39-76","77+"])
print(r.groupby("bucket", observed=True)[["op","op_odds"]].mean().round(3).T.to_string())
# does the market underprice a manager's track record at hire?  prior = shrunk over-performance (rating baseline) in his previous spells
S = S_all.sort_values(["manager_id","start"]).copy()
S["w"] = S.n; S["wop"] = S.op * S.n
cum = S.groupby("manager_id")[["w","wop"]].cumsum() - S[["w","wop"]]
S["prior_n"] = cum.w; S["prior"] = np.where(cum.w > 0, cum.wop / cum.w.replace(0, np.nan), np.nan); S["prior_x"] = S.prior * S.prior_n / (S.prior_n + K)
first = r[r.g < 19].dropna(subset=["op_odds"]).groupby("spell_id").agg(op_odds19=("op_odds","mean"), n19=("op_odds","size"), op19=("op","mean"))
later = r[r.g >= 19].dropna(subset=["op_odds"]).groupby("spell_id").agg(op_odds_late=("op_odds","mean"), n_late=("op_odds","size"))
D = S.join(first).join(later).dropna(subset=["prior_x","op_odds19"])
D = D[D.n19 >= 10]
for y, w in [("op_odds19","n19"), ("op19","n19")]:
    f = sm.WLS(D[y], sm.add_constant(D[["prior_x"]]), weights=D[w]).fit(cov_type="HC1")
    print(f"{y}: slope on prior track record {f.params.prior_x:.3f} (se {f.bse.prior_x:.3f}), n={len(D)}")
L = D.dropna(subset=["op_odds_late"]); L = L[L.n_late >= 10]
f = sm.WLS(L.op_odds_late, sm.add_constant(L[["prior_x"]]), weights=L.n_late).fit(cov_type="HC1")
print(f"op_odds after game 19: slope {f.params.prior_x:.3f} (se {f.bse.prior_x:.3f}), n={len(L)}")
D.to_csv("hire_odds.csv")
