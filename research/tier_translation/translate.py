import numpy as np, pandas as pd
from scipy.optimize import minimize
from scipy.special import expit
from prep import load
from rating import fit
m, t = load()
ts, ha, _, _ = fit(m, t, lam=40)
ts.to_csv("ratings_full.csv", index=False); ha.to_csv("ha.csv")
s = ts.set_index(["club_id","season"]).s
L = m[m.competition_type == "league"].dropna(subset=["hs","as_"]).copy()
L["mu"] = ha.reindex("L:" + L.country).values + s.reindex(pd.MultiIndex.from_arrays([L.home_id, L.season])).values - s.reindex(pd.MultiIndex.from_arrays([L.away_id, L.season])).values
L["res"] = np.sign(L.hs - L.as_).astype(int)   # 1 home win, 0 draw, -1 away
# ordered logit: P(away) = F(c1 - b mu), P(away or draw) = F(c2 - b mu)
def nll(p):
    b, c1, d = p; c2 = c1 + np.exp(d)
    pa = expit(c1 - b * L.mu.values); pad = expit(c2 - b * L.mu.values)
    pr = np.where(L.res == -1, pa, np.where(L.res == 0, pad - pa, 1 - pad))
    return -np.log(np.clip(pr, 1e-12, 1)).sum()
r = minimize(nll, [1.0, -1.0, 0.0], method="Nelder-Mead", options=dict(maxiter=4000, xatol=1e-6, fatol=1e-6)); b, c1, d = r.x; c2 = c1 + np.exp(d)
print("ordered logit", dict(b=round(b,4), c1=round(c1,4), c2=round(c2,4)))
pd.Series(dict(b=b, c1=c1, c2=c2)).to_csv("ologit.csv")
def xpts(mu):
    pa = expit(c1 - b * mu); pad = expit(c2 - b * mu); return 3 * (1 - pad) + 1 * (pad - pa)
# calibration check: xPts vs actual by mu decile
L["xp_home"] = xpts(L.mu.values); L["p_home"] = np.where(L.res == 1, 3, np.where(L.res == 0, 1, 0))
L["dec"] = pd.qcut(L.mu, 10, labels=False)
print(L.groupby("dec")[["xp_home","p_home"]].mean().round(3).T.to_string())
# ppg equivalence: team of strength r plays a full home+away schedule vs every team of a league-season
def ppg_vs(r, opp, hav):
    return np.mean([(xpts(hav + r - o) + (3 - xpts(hav + o - r) - (1 - (expit(c2 - b*(hav + o - r)) - expit(c1 - b*(hav + o - r)))))) / 2 for o in opp])
# careful: away points for our team = 3*P(away win) + 1*P(draw)
def ppg_full(r, opp, hav):
    out = []
    for o in opp:
        mu_h = hav + r - o; pa = expit(c1 - b*mu_h); pad = expit(c2 - b*mu_h); home = 3*(1-pad) + (pad-pa)
        mu_a = hav + o - r; pa2 = expit(c1 - b*mu_a); pad2 = expit(c2 - b*mu_a); away = 3*pa2 + (pad2-pa2)
        out.append((home + away) / 2)
    return np.mean(out)
def invert(p, opp, hav):
    lo, hi = -6, 6
    for _ in range(60):
        mid = (lo + hi) / 2
        if ppg_full(mid, opp, hav) < p: lo = mid
        else: hi = mid
    return (lo + hi) / 2
rows = []
for country, tiers in [("England", [4,3,2,1]), ("Scotland", [4,3,2,1]), ("Germany", [2,1])]:
    for season in range(2012, 2025):
        fields = {k: ts[(ts.country == country) & (ts.tier == k) & (ts.season == season)].s.values for k in tiers}
        if any(len(v) < 10 for v in fields.values()): continue
        hav = ha["L:" + country]
        for k in tiers[:-1]:
            for p in [1.0, 1.4, 1.8, 2.2]:
                r_ = invert(p, fields[k], hav)
                rows.append(dict(country=country, season=season, from_tier=k, ppg=p, up1=ppg_full(r_, fields[k-1], hav),
                                 **({"up2": ppg_full(r_, fields[k-2], hav)} if k-2 in fields else {}), **({"up3": ppg_full(r_, fields[k-3], hav)} if k-3 in fields else {})))
T = pd.DataFrame(rows).groupby(["country","from_tier","ppg"])[["up1","up2","up3"]].mean().round(2)
print(T.to_string()); T.to_csv("ppg_translation.csv")
