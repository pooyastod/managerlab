import pandas as pd, numpy as np
from prep import load
from rating import fit, tier_levels
m, t = load()
def gaps(ts):
    lv = tier_levels(ts); lv = lv[lv.season >= 2000]
    g = lv.pivot_table(index=["country","season"], columns="tier", values="s")
    out = {}
    for c, k in [("England",2),("England",3),("England",4),("Scotland",2),("Scotland",3),("Scotland",4),("Germany",2)]:
        out[f"{c[:3]} {k-1}-{k}"] = (g.loc[c][k-1] - g.loc[c][k]).mean()
    top = lv[lv.tier == 1].pivot_table(index="season", columns="country", values="s")
    for c in ["Spain","Italy","Germany","France","Netherlands","Scotland"]: out[f"EPL-{c[:3]}"] = (top["England"] - top[c]).mean()
    return pd.Series(out)
V = {}
for name, kw in {"base lam40": {}, "lam10": dict(lam=10), "lam150": dict(lam=150), "no cups": dict(use_cups=False),
                 "no euro": dict(use_euro=False), "free jumps (cups decide)": dict(free_jumps=True), "free jumps lam150": dict(free_jumps=True, lam=150)}.items():
    ts, ha, j, rmse = fit(m, t, **kw); V[name] = gaps(ts); V[name]["rmse"] = rmse
    if j is not None: print(name, j.round(2)[j.index.str.startswith(("England","Scotland","Germany"))].to_dict())
print(pd.DataFrame(V).round(2).to_string())
