"""Monthly squad snapshots (Transfermarkt export): for the 1st of every month, each club's squad as valued then
(each player's latest valuation in the previous 365 days, at the club he was at on that valuation). Then run snapshots_index.py for the inflation indices."""
import numpy as np, pandas as pd
v = pd.read_csv("tm/player_valuations.csv", parse_dates=["date"]).dropna(subset=["market_value_in_eur"]).sort_values("date")
p = pd.read_csv("tm/players.csv", usecols=["player_id","date_of_birth","position","country_of_citizenship"], parse_dates=["date_of_birth"]).set_index("player_id")
mp = pd.read_csv("tm_club_map.csv").set_index("tm").ours
rows = []
for m in pd.date_range("2011-07-01", "2026-06-01", freq="MS"):
    w = v[(v.date < m) & (v.date >= m - pd.Timedelta(days=365))].drop_duplicates("player_id", keep="last")
    w = w[w.current_club_id.isin(mp.index)].copy()
    w["age"] = (m - w.player_id.map(p.date_of_birth)).dt.days / 365.25; w["pos"] = w.player_id.map(p.position); w["cit"] = w.player_id.map(p.country_of_citizenship)
    w = w.sort_values("market_value_in_eur", ascending=False); w["rk"] = w.groupby("current_club_id").cumcount()
    t25 = w[w.rk < 25]
    g = w.groupby("current_club_id"); g25 = t25.groupby("current_club_id")
    d = pd.DataFrame({"players": g.size(), "value_total": g.market_value_in_eur.sum(), "value_top25": g25.market_value_in_eur.sum(),
                      "value_top11": w[w.rk < 11].groupby("current_club_id").market_value_in_eur.sum(), "value_top3": w[w.rk < 3].groupby("current_club_id").market_value_in_eur.sum(),
                      "age_top25": g25.age.mean(), "age_value_weighted": g25.apply(lambda x: np.average(x.age.fillna(x.age.mean()), weights=x.market_value_in_eur + 1), include_groups=False),
                      "max_player_value": g.market_value_in_eur.max()})
    for pos, k in [("Goalkeeper","gk"),("Defender","def"),("Midfield","mid"),("Attack","att")]:
        d[f"value_{k}"] = t25[t25.pos == pos].groupby("current_club_id").market_value_in_eur.sum()
    d["cit_mode"] = None
    d = d.fillna({c: 0 for c in d.columns if c.startswith("value_")}).reset_index().rename(columns={"current_club_id": "tm_club"})
    d["club_id"] = d.tm_club.map(mp).astype(int); d["month"] = m
    # nationality of the top-25 by club, kept as share later per league country
    cit = t25.groupby("current_club_id").cit.agg(lambda c: "|".join(c.dropna().astype(str)))
    d["citizenships"] = d.tm_club.map(cit)
    rows.append(d)
S = pd.concat(rows, ignore_index=True)
S.to_parquet("squad_snapshots.parquet"); print("snapshots:", len(S), "club-months,", S.month.nunique(), "months")
