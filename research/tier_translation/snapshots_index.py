import numpy as np, pandas as pd
S = pd.read_parquet('squad_snapshots.parquet')
hicp = {2004: 64.47, 2005: 65.85, 2006: 67.46, 2007: 68.65, 2008: 71.44, 2009: 70.97, 2010: 72.20, 2011: 74.04, 2012: 75.83, 2013: 77.04, 2014: 77.33, 2015: 77.76,
        2016: 77.89, 2017: 78.93, 2018: 80.66, 2019: 81.49, 2020: 81.80, 2021: 83.58, 2022: 90.98, 2023: 95.81, 2024: 98.29, 2025: 100.29}
R = pd.read_csv("team_season_expect.csv")[["club_id","season","country","tier"]]
# tier for seasons the match data does not have yet: carry the club's previous season forward
last = R.sort_values("season").groupby("club_id").tail(1)
R = pd.concat([R, last.assign(season=last.season + 1)]).drop_duplicates(["club_id","season"])
aug = S[S.month.dt.month == 8].assign(season=lambda x: x.month.dt.year).merge(R, on=["club_id","season"])
top = aug[aug.tier == 1]
# league price level: median club's top-11 value (robust to the export valuing more players per club in later years)
L = top.groupby(["country","season"]).value_top11.median().unstack(0)
T = top.groupby(["country","season"]).value_top11.sum().unstack(0)      # league total of clubs' top-11 values
def chain(f):
    idx = pd.Series({2011: 1.0})
    for y in range(2012, 2026):
        both = L.columns[L.loc[y].notna() & L.loc[y - 1].notna()]; idx[y] = idx[y - 1] * f(y, both)
    return idx / idx[2025]
# value-weighted (main): growth of the combined value of leagues present in both years; equal-weighted: geometric mean of the median club's growth
idx = chain(lambda y, b: float(T.loc[y, b].sum() / T.loc[y - 1, b].sum()))
idx_eq = chain(lambda y, b: float(np.exp(np.log(L.loc[y, b] / L.loc[y - 1, b]).mean())))
I = pd.DataFrame({"hicp_july": pd.Series(hicp)}).loc[2004:2025]   # consumer prices from 2004; the football index starts in 2011 (first season with snapshots)
I["cpi_to_2025"] = I.hicp_july.loc[2025] / I.hicp_july
I["football_index"] = idx; I["football_index_equal_weight"] = idx_eq
I["football_inflation_pct"] = 100 * I.football_index.pct_change(); I["cpi_inflation_pct"] = 100 * I.hicp_july.pct_change()
I["football_to_2025"] = 1 / I.football_index
for c in L.columns: I[f"median_top11_{c}"] = L[c]
I.index.name = "season"; I.to_csv("inflation.csv")
print(I[["hicp_july","cpi_to_2025","football_index","football_index_equal_weight","football_inflation_pct","cpi_inflation_pct"]].round(3).to_string())
print("league growth 2012->2024 (median club top-11):", (L.loc[2024] / L.loc[2012]).round(2).to_dict())
print("leagues per year:", {y: int(L.loc[y].notna().sum()) for y in L.index})
