import numpy as np, pandas as pd, statsmodels.api as sm
pairs = pd.read_csv("manager_moves.csv"); k = 46
pairs = pairs[pairs.move.isin(["same tier","up 1 tier","down 1 tier","up 2+ tiers","down 2+ tiers"])].copy()
pairs["x"] = pairs.op * pairs.n / (pairs.n + k); pairs["change"] = (pairs.move != "same tier").astype(int); pairs["x_change"] = pairs.x * pairs.change
f = sm.WLS(pairs.B_op, sm.add_constant(pairs[["x","change","x_change"]]), weights=pairs.B_n).fit(cov_type="HC1")
print(f.summary().tables[1])
print("carry-over when the tier changes:", round(f.params.x + f.params.x_change, 3), "| same tier:", round(f.params.x, 3))
# translation-table validation: promoted / relegated clubs, ppg season t vs t+1, predicted with the rating model
from prep import load
m, t = load()
L = m[m.competition_type == "league"].dropna(subset=["hs","as_"])
pts = pd.concat([L.assign(club_id=L.home_id, p=np.select([L.hs > L.as_, L.hs == L.as_], [3, 1], 0)), L.assign(club_id=L.away_id, p=np.select([L.as_ > L.hs, L.hs == L.as_], [3, 1], 0))])
ppg = pts.groupby(["club_id","season"]).agg(ppg=("p","mean"), tier=("tier","first"), country=("country","first")).reset_index()
nx = ppg.assign(season=ppg.season - 1).rename(columns={"ppg": "ppg_next", "tier": "tier_next"})[["club_id","season","ppg_next","tier_next"]]
v = ppg.merge(nx, on=["club_id","season"])
pro = v[v.tier_next == v.tier - 1]; rel = v[v.tier_next == v.tier + 1]
T = pd.read_csv("ppg_translation.csv")
def tr(country, tier, p):
    g = T[(T.country == country) & (T.from_tier == tier)].sort_values("ppg")
    return np.interp(p, g.ppg, g.up1) if len(g) else np.nan
pro = pro[pro.season >= 2000].copy(); pro["pred"] = [tr(c, k_, p) for c, k_, p in zip(pro.country, pro.tier, pro.ppg)]
print(pro.groupby(["country","tier"]).agg(n=("ppg","size"), ppg_before=("ppg","mean"), predicted_after=("pred","mean"), actual_after=("ppg_next","mean")).round(2).to_string())
print("promoted teams: mean actual - predicted", round((pro.ppg_next - pro.pred).mean(), 3), " corr", round(pro[["pred","ppg_next"]].corr().iloc[0,1], 3))
