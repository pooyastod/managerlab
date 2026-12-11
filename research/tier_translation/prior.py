"""Leak-free pre-season expectation: for each season S, ratings fitted on seasons <= S-1 only (filtered); then E[s_S] = f(s_{S-1} filtered, tier move)."""
import numpy as np, pandas as pd
from prep import load
from rating import fit
m, t = load()
out = []
for S in range(1991, 2027):
    ts, ha, _, _ = fit(m, t, lam=40, max_season=S - 1)
    last = ts[ts.season == S - 1][["club_id","s"]].rename(columns={"s": "s_prev_filt"})
    out.append(last.assign(season=S))
    print(S, len(last), flush=True)
P = pd.concat(out); P.to_csv("prior_filtered.csv", index=False)
