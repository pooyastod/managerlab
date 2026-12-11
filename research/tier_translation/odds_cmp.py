import numpy as np, pandas as pd
from lib import *
tm = load_tm()
sub = tm[tm.op_odds.notna()]
print("team-matches with odds:", len(sub), "| corr(op rating, op odds) per match:", round(sub[["op","op_odds"]].corr().iloc[0,1], 3))
rows = []
for col in ["op", "op_odds"]:
    S = spells(sub, col)
    sd = sub[sub.reliability.isin(["verified","high","medium"])][col].std()
    k, tau = kfor(S, sd)
    p = moves(S, k=k)
    a, ase, b, bse, pv = interaction(p)
    r = dict(baseline="rating (pre-season)" if col == "op" else "bookmaker odds", spells=len(S), true_sd=round(tau, 3), k=round(k), same_tier=round(a, 3), same_se=round(ase, 3), tier_change=round(b, 3), change_se=round(bse, 3), p_diff=round(pv, 4))
    for mvn in ["same tier","up 1 tier","down 1 tier","top flight, other country"]:
        g = p[p.move == mvn]; s_, se_ = slope(g); r[mvn] = f"{s_:.2f} ({se_:.2f}, n={len(g)})"
    rows.append(r)
    if col == "op": S1 = S
    else: S2 = S
R = pd.DataFrame(rows); print(R.T.to_string()); R.to_csv("odds_comparison.csv", index=False)
J = S1[["op","n"]].join(S2[["op"]], rsuffix="_odds", how="inner"); J = J[J.n >= 38]
print("spell-level corr (38+ games), rating vs odds baseline:", round(J[["op","op_odds"]].corr().iloc[0,1], 3), "n", len(J))
# does the market price the manager in? over-performance vs odds inside long spells, by season of the spell
