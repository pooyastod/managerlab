"""Value tables for the database, all money in three versions: nominal eur, real (2025 euros, euro-area HICP July) and market-adjusted
(2025 football-market euros, value-weighted football index, seasons 2011+ only).
Writes: league_values_monthly, league_values_season, club_season_transfers, player_values, transfers_enriched, players_tm (csv.gz)."""
import numpy as np, pandas as pd
I = pd.read_csv("inflation.csv").set_index("season")
mp = pd.read_csv("tm_club_map.csv"); ours = mp.set_index("tm").ours
def season_of(d): return np.where(d.dt.month >= 7, d.dt.year, d.dt.year - 1)
def money(df, col, season_col="season", prefix=None):
    p = prefix or col
    df[f"{p}_real_2025eur"] = df[col] * df[season_col].map(I.cpi_to_2025)
    df[f"{p}_market_2025"] = df[col] * df[season_col].map(I.football_to_2025)
    return df
def gini(x):
    x = np.sort(np.asarray(x, float)); n = len(x)
    return float((2 * np.arange(1, n + 1) - n - 1).dot(x) / (n * x.sum())) if n > 1 and x.sum() > 0 else np.nan

# ---- leagues: monthly and per season, every tier we cover ----
S = pd.read_parquet("squad_snapshots.parquet"); S["season"] = season_of(S.month)
R = pd.read_csv("team_season_expect.csv")[["club_id", "season", "country", "tier"]]
last = R.sort_values("season").groupby("club_id").tail(1); R = pd.concat([R, last.assign(season=last.season + 1)]).drop_duplicates(["club_id", "season"])
S = S.merge(R, on=["club_id", "season"], how="inner")
LM = S.groupby(["country", "tier", "month", "season"]).agg(clubs=("club_id", "size"), value_top25_total=("value_top25", "sum"), value_top25_median=("value_top25", "median"),
     value_top11_median=("value_top11", "median"), value_top25_max=("value_top25", "max"), gini_top25=("value_top25", gini), age_top25_mean=("age_top25", "mean")).reset_index()
for c in ("value_top25_total", "value_top25_median", "value_top11_median", "value_top25_max"): money(LM, c)
LM["top_to_median"] = LM.value_top25_max / LM.value_top25_median
LM.to_csv("league_values_monthly.csv.gz", index=False)
aug = LM[LM.month.dt.month == 8].drop(columns="month")
LS = aug.sort_values(["country", "tier", "season"]).copy()
g = LS.groupby(["country", "tier"])
LS["growth_nominal_pct"] = 100 * g.value_top11_median.pct_change()
LS["growth_real_pct"] = 100 * g.value_top11_median_real_2025eur.pct_change()
LS["growth_vs_market_pct"] = 100 * g.value_top11_median_market_2025.pct_change()      # >0 = league grew faster than the football market
LS.to_csv("league_values_season.csv.gz", index=False)

# ---- transfers ----
T = pd.read_csv("tm/transfers.csv", parse_dates=["transfer_date"])
T["future_dated"] = T.transfer_date > "2026-09-01"           # scheduled loan returns / contract ends, not real moves yet
T["season"] = season_of(T.transfer_date); T["fee_known"] = T.transfer_fee.notna()
T["from_our_club_id"] = T.from_club_id.map(ours); T["to_our_club_id"] = T.to_club_id.map(ours)
T["is_loan_or_free"] = T.transfer_fee.fillna(-1).eq(0)
money(T, "transfer_fee", prefix="fee"); money(T, "market_value_in_eur", prefix="mv")
T.to_csv("transfers_enriched.csv.gz", index=False)
t = T[~T.future_dated]
inn = t.dropna(subset=["to_our_club_id"]).groupby(["to_our_club_id", "season"]).agg(arrivals=("player_id", "size"), paid_arrivals=("transfer_fee", lambda x: int((x > 0).sum())),
      fees_in=("transfer_fee", "sum"), mv_in=("market_value_in_eur", "sum"), record_signing=("transfer_fee", "max"))
out = t.dropna(subset=["from_our_club_id"]).groupby(["from_our_club_id", "season"]).agg(departures=("player_id", "size"), paid_departures=("transfer_fee", lambda x: int((x > 0).sum())),
      fees_out=("transfer_fee", "sum"), mv_out=("market_value_in_eur", "sum"), record_sale=("transfer_fee", "max"))
inn.index.names = out.index.names = ["club_id", "season"]
CT = inn.join(out, how="outer").fillna({"arrivals": 0, "paid_arrivals": 0, "fees_in": 0, "mv_in": 0, "departures": 0, "paid_departures": 0, "fees_out": 0, "mv_out": 0}).reset_index()
CT["club_id"] = CT.club_id.astype(int); CT["net_spend"] = CT.fees_in - CT.fees_out; CT["net_mv"] = CT.mv_in - CT.mv_out
for c in ("fees_in", "fees_out", "net_spend", "net_mv", "record_signing"): money(CT, c)
# relative to the club's August squad value
sv = S[S.month.dt.month == 8][["club_id", "season", "value_top25"]]
CT = CT.merge(sv, on=["club_id", "season"], how="left"); CT["net_spend_rel_squad"] = CT.net_spend / CT.value_top25; CT = CT.drop(columns="value_top25")
CT.to_csv("club_season_transfers.csv.gz", index=False)

# ---- players ----
P = pd.read_csv("tm/players.csv", parse_dates=["date_of_birth", "contract_expiration_date"])
P = P[["player_id", "name", "date_of_birth", "country_of_birth", "country_of_citizenship", "position", "sub_position", "foot", "height_in_cm", "international_caps",
       "current_club_id", "current_club_name", "last_season", "contract_expiration_date", "market_value_in_eur", "highest_market_value_in_eur"]].copy()
P["current_our_club_id"] = P.current_club_id.map(ours)
P.to_csv("players_tm.csv.gz", index=False)
V = pd.read_csv("tm/player_valuations.csv", parse_dates=["date"])
V["season"] = season_of(V.date); V["our_club_id"] = V.current_club_id.map(ours)
V["age"] = ((V.date - V.player_id.map(P.set_index("player_id").date_of_birth)).dt.days / 365.25).round(2)
money(V, "market_value_in_eur", prefix="value")
V = V.sort_values(["player_id", "date"]); V["change_vs_previous_pct"] = 100 * V.groupby("player_id").market_value_in_eur.pct_change()
V.to_csv("player_values.csv.gz", index=False)
print({"league_values_monthly": len(LM), "league_values_season": len(LS), "transfers_enriched": len(T), "club_season_transfers": len(CT), "players_tm": len(P), "player_values": len(V)})
print(LS[(LS.tier == 1) & LS.season.isin([2012, 2018, 2024])].pivot(index="country", columns="season", values="value_top11_median_market_2025").div(1e6).round(1))
