"""Pre-season squad market value per top-flight club-season (Transfermarkt Kaggle 'player-scores'), 2012-2025."""
import numpy as np, pandas as pd
CMAP = {"GB1":"England","ES1":"Spain","IT1":"Italy","L1":"Germany","FR1":"France","NL1":"Netherlands","PO1":"Portugal","BE1":"Belgium","TR1":"Turkey","GR1":"Greece","SC1":"Scotland"}
g = pd.read_csv("tm/games.csv", usecols=["competition_id","season","date","home_club_id","away_club_id","home_club_goals","away_club_goals","competition_type"])
g = g[g.competition_id.isin(CMAP)].dropna(subset=["home_club_goals"])
m = pd.read_csv("data/matches.csv.gz", low_memory=False)
m = m[(m.competition_type == "league") & (m.tier == 1) & m.canonical_match_id.isna()]
g["country"] = g.competition_id.map(CMAP)
j = g.merge(m, left_on=["country","date","home_club_goals","away_club_goals"], right_on=["country","match_date","hs","as_"])
votes = pd.concat([j[["home_club_id","home_id"]].set_axis(["tm","ours"], axis=1), j[["away_club_id","away_id"]].set_axis(["tm","ours"], axis=1)])
vc = votes.value_counts().reset_index(name="n")
best = vc.sort_values("n", ascending=False).drop_duplicates("tm")
tot = vc.groupby("tm").n.sum()
best["share"] = best.n / best.tm.map(tot)
mp = best[(best.n >= 10) & (best.share >= 0.6)].drop_duplicates("ours")
mp[["tm","ours","n","share"]].to_csv("tm_club_map.csv", index=False)
print("TM clubs mapped:", len(mp), "of", g.home_club_id.nunique(), "| median vote share", round(mp.share.median(), 3))
# valuations: each player's latest value in the 12 months before 1 August of the season, at the club he was at then
v = pd.read_csv("tm/player_valuations.csv", parse_dates=["date"])
rows = []
for S in range(2012, 2026):
    cut = pd.Timestamp(f"{S}-08-01")
    w = v[(v.date < cut) & (v.date >= cut - pd.Timedelta(days=365))].sort_values("date").drop_duplicates("player_id", keep="last")
    w = w.sort_values("market_value_in_eur", ascending=False).groupby("current_club_id").head(25)
    agg = w.groupby("current_club_id").agg(value=("market_value_in_eur","sum"), players=("player_id","size")).reset_index().assign(season=S)
    rows.append(agg)
V = pd.concat(rows).merge(mp[["tm","ours"]], left_on="current_club_id", right_on="tm").rename(columns={"ours":"club_id"})
V = V[["club_id","season","value","players"]]
V.to_csv("squad_values.csv", index=False)
print(V.groupby("season").agg(clubs=("club_id","size"), median_value_m=("value", lambda x: round(x.median()/1e6,1))).T.to_string())
