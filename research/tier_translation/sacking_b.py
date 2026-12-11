"""In-season manager change vs no change after a similar bad run (van Ours & van Tuijl style), rating baseline."""
import numpy as np, pandas as pd, statsmodels.api as sm
from lib import load_tm
tm = load_tm()
tm = tm.sort_values(["club_id","season","match_date","match_id"])
tm["gno"] = tm.groupby(["club_id","season"]).cumcount()
tm["games"] = tm.groupby(["club_id","season"]).gno.transform("max") + 1
sp = pd.read_csv("data/spells.csv.gz", parse_dates=["first_match","last_match"])
W = 8
def window_stats(g):
    op = g.op.values; c = np.concatenate([[0], np.cumsum(op)])
    i = np.arange(len(op)); pre = np.full(len(op), np.nan); post = np.full(len(op), np.nan)
    ok = (i >= W) & (i + W <= len(op))
    pre[ok] = (c[i[ok]] - c[i[ok] - W]) / W; post[ok] = (c[i[ok] + W] - c[i[ok]]) / W
    return pd.DataFrame({"match_id": g.match_id.values, "pre": pre, "post": post}, index=g.index)
ws = tm.groupby(["club_id","season"], group_keys=False).apply(window_stats)
tm = tm.join(ws[["pre","post"]])
# treated: first match of a non-interim spell that starts inside the season (game W.. games-W), previous manager different, reliable attributions
st = sp[~sp.interim_inside_spell.astype(bool)][["club_id","manager_id","first_match"]].rename(columns={"first_match":"match_date"})
T = tm.merge(st, on=["club_id","manager_id","match_date"]).dropna(subset=["pre","post"])
T = T[T.reliability.isin(["verified","high","medium"])]
prevmgr = tm.set_index(["club_id","season","gno"]).manager_id
T["prev_mgr"] = [prevmgr.get((c, s, g - 1)) for c, s, g in zip(T.club_id, T.season, T.gno)]
T = T[T.prev_mgr.notna() & (T.prev_mgr != T.manager_id)]
# controls: windows with the same reliable manager in the W games before and the W games after (no condition on the rest of the season)
g = tm.groupby(["club_id","season"])
rel = tm.reliability.isin(["verified","high","medium"]).astype(int)
tm["mid"] = tm.manager_id.fillna(-1)
same = pd.Series(True, index=tm.index)
for k in range(-W, 1):
    sh = g.mid.shift(-k); rs = rel.groupby([tm.club_id, tm.season]).shift(-k)
    same &= (sh == tm.mid) & (rs == 1)
C = tm[same & (tm.mid != -1)].dropna(subset=["pre","post"])
C = C[C.gno % 4 == 0]
print("in-season changes:", len(T), "| control windows:", len(C))
# counterfactual: post ~ pre (+ tier, stage) fitted on controls
def X(d): return pd.DataFrame({"const": 1.0, "pre": d.pre, "late": (d.gno / d.games > 0.5).astype(float), "lower": (d.division_level > 1).astype(float)}, index=d.index)
f = sm.OLS(C.post, X(C)).fit(cov_type="cluster", cov_kwds={"groups": C.club_id})
print("controls: post =", f.params.round(3).to_dict())
T["cf"] = f.predict(X(T)); T["eff"] = T.post - T.cf
print(f"treated: pre {T.pre.mean():.3f}  post {T.post.mean():.3f}  counterfactual post {T.cf.mean():.3f}  effect {T.eff.mean():.3f} (se {T.eff.std()/np.sqrt(len(T)):.3f})")
# matched on pre-window bins
bins = [-3, -1.0, -0.6, -0.3, 0, 3]
T["b"] = pd.cut(T.pre, bins); C["b"] = pd.cut(C.pre, bins)
tb = T.groupby("b", observed=True).agg(n=("post","size"), pre_t=("pre","mean"), post_t=("post","mean"))
cb = C.groupby("b", observed=True).agg(nc=("post","size"), pre_c=("pre","mean"), post_c=("post","mean"))
print(tb.join(cb).round(3).to_string())
# heterogeneity: by new manager's track record and by tier
T["era"] = np.where(T.season >= 2008, "2008+", "<2008")
for col in ["division_level", "era"]:
    print(T.groupby(col).eff.agg(["size","mean", lambda e: e.std()/np.sqrt(len(e))]).round(3).to_string())
T.to_csv("sacking_effects_b.csv", index=False)
