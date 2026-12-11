"""Cross-tier team-season ratings (goals per game scale), one model for all leagues, tiers and countries.
   GD_match = HA[group] * (not neutral) + s[home, season] - s[away, season] + noise
   continuity: sqrt(lam) * (s[c, t] - s[c, t-1] - jump[type]) = 0 for consecutive seasons of the same club
   jump types (optional, free): promoted / relegated / stayed (per country) -- identified only by cup and European matches."""
import numpy as np, pandas as pd, scipy.sparse as sp
from scipy.sparse.linalg import lsqr
from prep import load

def fit(m, t, lam=40.0, use_cups=True, use_euro=True, free_jumps=False, ridge=1e-3, seasons=None, max_season=None):
    d = m.copy()
    if max_season is not None: d = d[d.season <= max_season]
    if not use_cups: d = d[~d.competition_type.isin(["domestic_cup","league_cup","super_cup"])]
    if not use_euro: d = d[d.competition_type != "continental"]
    d = d.dropna(subset=["hs","as_"])
    # team-season index
    ids = pd.Index(pd.unique(pd.concat([d.home_id.astype(str) + "|" + d.season.astype(str), d.away_id.astype(str) + "|" + d.season.astype(str)])))
    hi = ids.get_indexer(d.home_id.astype(str) + "|" + d.season.astype(str)); ai = ids.get_indexer(d.away_id.astype(str) + "|" + d.season.astype(str))
    n = len(ids)
    # home advantage groups: league per country, domestic cups, european; finals / super cups treated as neutral
    neutral = d.competition_type.eq("super_cup") | d["round"].astype(str).str.contains("final", case=False, na=False) & ~d["round"].astype(str).str.contains("semi|quarter|1/", case=False, na=False)
    grp = np.where(d.competition_type == "league", "L:" + d.country.astype(str), np.where(d.competition_type == "continental", "EURO", "CUP"))
    G = pd.Index(sorted(set(grp))); gi = G.get_indexer(grp)
    rows, cols, vals, rhs, w = [], [], [], [], []
    k = len(d); r = np.arange(k)
    rows += [r, r]; cols += [hi, ai]; vals += [np.ones(k), -np.ones(k)]
    rows += [r[~neutral.values]]; cols += [n + gi[~neutral.values]]; vals += [np.ones((~neutral).sum())]
    y = (d.hs - d.as_).clip(-6, 6).values.astype(float)
    nrow = k
    # continuity between consecutive seasons of a club
    ts = pd.DataFrame({"key": ids}); ts[["club_id","season"]] = ts.key.str.split("|", expand=True).astype(float).astype(int)
    ts["i"] = np.arange(n)
    ts = ts.merge(t[["club_id","season","country","tier"]], on=["club_id","season"], how="left").sort_values(["club_id","season"])
    prev = ts.groupby("club_id").shift(1)
    link = ts[prev.season.notna()].assign(pi=prev.i[prev.season.notna()].astype(int), pseason=prev.season[prev.season.notna()], ptier=prev.tier[prev.season.notna()])
    gap = (link.season - link.pseason).values
    wl = np.sqrt(lam / gap)
    jtype = np.where(link.tier.isna() | link.ptier.isna(), "none", np.where(link.tier < link.ptier, "prom", np.where(link.tier > link.ptier, "releg", "stay")))
    J = pd.Index(sorted(set(link.country.fillna("?") + ":" + jtype))) if free_jumps else pd.Index([])
    nj = len(J)
    L = len(link); rr = nrow + np.arange(L)
    rows += [rr, rr]; cols += [link.i.values, link.pi.values]; vals += [wl, -wl]
    if free_jumps:
        ji = J.get_indexer(link.country.fillna("?") + ":" + jtype)
        ok = ~pd.Series(jtype).isin(["none"]).values
        rows += [rr[ok]]; cols += [n + len(G) + ji[ok]]; vals += [-wl[ok]]
    nrow += L
    # weak ridge to fix the overall level (and teams seen only a few times)
    rr = nrow + np.arange(n); rows += [rr]; cols += [np.arange(n)]; vals += [np.full(n, np.sqrt(ridge))]; nrow += n
    A = sp.csr_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(nrow, n + len(G) + nj))
    b = np.concatenate([y, np.zeros(nrow - k)])
    sol = lsqr(A, b, atol=1e-10, btol=1e-10, iter_lim=20000)[0]
    ts["s"] = sol[ts.i.values]
    res = y - A[:k] @ sol
    ha = pd.Series(sol[n:n + len(G)], index=G)
    jumps = pd.Series(sol[n + len(G):], index=J) if free_jumps else None
    return ts.drop(columns=["key","i"]), ha, jumps, float(np.sqrt(np.mean(res ** 2)))

def tier_levels(ts):
    """mean strength of the clubs in each (country, tier, season), and gaps between adjacent tiers"""
    x = ts.dropna(subset=["tier"]).groupby(["country","tier","season"]).s.mean().reset_index()
    top = x[(x.country == "England") & (x.tier == 1)].set_index("season").s
    x["vs_EPL"] = x.s - x.season.map(top)
    return x

if __name__ == "__main__":
    m, t = load()
    ts, ha, j, rmse = fit(m, t)
    print("rmse", round(rmse, 3)); print(ha.round(3))
    lv = tier_levels(ts)
    print(lv[lv.season >= 2012].groupby(["country","tier"]).vs_EPL.mean().round(2).sort_values(ascending=False).to_string())
