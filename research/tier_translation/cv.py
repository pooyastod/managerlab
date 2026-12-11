import pandas as pd, numpy as np
from prep import load
from rating import fit
m, t = load()
rng = np.random.default_rng(0); hold = rng.random(len(m)) < 0.1
tr, te = m[~hold], m[hold & m.competition_type.eq("league")].dropna(subset=["hs","as_"])
for lam in [5, 10, 20, 40, 80, 160]:
    ts, ha, _, _ = fit(tr, t, lam=lam)
    s = ts.set_index(["club_id","season"]).s
    sh = s.reindex(pd.MultiIndex.from_arrays([te.home_id, te.season])).values; sa = s.reindex(pd.MultiIndex.from_arrays([te.away_id, te.season])).values
    pred = ha.reindex("L:" + te.country).values + sh - sa
    e = (te.hs - te.as_).clip(-6, 6).values - pred
    print(lam, "held-out league rmse", round(float(np.sqrt(np.nanmean(e ** 2))), 4))
