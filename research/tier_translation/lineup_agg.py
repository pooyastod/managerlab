"""Run inside data/raw/player_scores/ (needs game_lineups.csv and player_valuations.csv extracted from player-scores.zip).
Per game and club: value of the starting XI, each player valued at his latest valuation before 1 August of that season (and, separately, before the game)."""
import pandas as pd, numpy as np
L = pd.read_csv("game_lineups.csv", usecols=["date","game_id","player_id","club_id","type"], dtype={"type":"category"})
L = L[L["type"] == "starting_lineup"].copy(); L["date"] = pd.to_datetime(L["date"])
sy = np.where(L.date.dt.month >= 7, L.date.dt.year, L.date.dt.year - 1)
L["cut"] = pd.to_datetime(pd.Series(sy, index=L.index).astype(str) + "-08-01")
V = pd.read_csv("player_valuations.csv", usecols=["player_id","date","market_value_in_eur"], parse_dates=["date"]).dropna().sort_values("date")
L = L.sort_values("cut")
M = pd.merge_asof(L, V.rename(columns={"date":"vdate"}), left_on="cut", right_on="vdate", by="player_id", allow_exact_matches=False, direction="backward", tolerance=pd.Timedelta(days=365))
L2 = L.sort_values("date")
M2 = pd.merge_asof(L2, V.rename(columns={"date":"vdate"}), left_on="date", right_on="vdate", by="player_id", allow_exact_matches=False, direction="backward", tolerance=pd.Timedelta(days=730))
A = M.groupby(["game_id","club_id"]).agg(date=("date","first"), starters=("player_id","size"), valued_pre=("market_value_in_eur","count"), xi_value_pre=("market_value_in_eur","sum")).reset_index()
B = M2.groupby(["game_id","club_id"]).agg(valued_now=("market_value_in_eur","count"), xi_value_now=("market_value_in_eur","sum")).reset_index()
A.merge(B, on=["game_id","club_id"]).to_csv("xi_values.csv.gz", index=False)
print("done", len(A), round(A.valued_pre.mean(), 2), flush=True)
