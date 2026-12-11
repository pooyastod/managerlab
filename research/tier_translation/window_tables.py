"""Transfer windows: money spent and received per club and per league in each summer (Jun-Sep) and winter (Dec-Feb) window.
Season = the season the window belongs to (summer 2019 and winter 2019-20 are both season 2019). Moves dated outside both are 'outside'.
Fee empty = unknown, 0 = free or loan. Money in three versions: nominal, real 2025 eur (HICP), market-adjusted 2025 (football index).
Writes club_window_transfers.csv.gz and league_window_transfers.csv.gz."""
import numpy as np, pandas as pd
I = pd.read_csv("inflation.csv").set_index("season")
T = pd.read_csv("transfers_enriched.csv.gz", parse_dates=["transfer_date"])
T = T[~T.future_dated].copy()
m = T.transfer_date.dt.month
T["window"] = np.select([m.between(6, 9), m.isin([12, 1, 2])], ["summer", "winter"], "outside")
T["wseason"] = np.where(m >= 6, T.transfer_date.dt.year, T.transfer_date.dt.year - 1)          # Jan-May belong to the season that started the previous summer
T["loan_or_free"] = T.transfer_fee.eq(0); T["fee"] = T.transfer_fee.fillna(0.0); T["mv"] = T.market_value_in_eur.fillna(0.0)
def side(d, key, pref):
    g = d.dropna(subset=[key]).groupby([key, "wseason", "window"])
    out = g.agg(**{f"{pref}": ("player_id", "size"), f"paid_{pref}": ("fee", lambda x: int((x > 0).sum())), f"loan_or_free_{pref}": ("loan_or_free", "sum"),
                   f"fees_{'in' if pref == 'arrivals' else 'out'}": ("fee", "sum"), f"mv_{'in' if pref == 'arrivals' else 'out'}": ("mv", "sum"),
                   f"record_{'signing' if pref == 'arrivals' else 'sale'}": ("fee", "max"), f"fee_known_{pref}": ("fee_known", "mean")})
    out.index.names = ["club_id", "season", "window"]; return out
W = side(T, "to_our_club_id", "arrivals").join(side(T, "from_our_club_id", "departures"), how="outer").reset_index()
for c in W.columns:
    if c not in ("club_id", "season", "window", "fee_known_arrivals", "fee_known_departures"): W[c] = W[c].fillna(0)
W["club_id"] = W.club_id.astype(int); W["season"] = W.season.astype(int)
W["net_spend"] = W.fees_in - W.fees_out; W["net_mv"] = W.mv_in - W.mv_out
for c in ("fees_in", "fees_out", "net_spend", "net_mv", "record_signing", "record_sale"):
    W[f"{c}_real_2025eur"] = W[c] * W.season.map(I.cpi_to_2025); W[f"{c}_market_2025"] = W[c] * W.season.map(I.football_to_2025)
# relative to the club's squad value (top 25) on the 1st of the window's opening month
S = pd.read_parquet("squad_snapshots.parquet")[["club_id", "month", "value_top25"]]
W["open_month"] = pd.to_datetime(np.where(W.window == "winter", (W.season + 1).astype(str) + "-01-01", W.season.astype(str) + "-07-01"))
W.loc[W.window == "outside", "open_month"] = pd.NaT
W = W.merge(S.rename(columns={"month": "open_month", "value_top25": "squad_value_at_open"}), on=["club_id", "open_month"], how="left")
W["net_spend_rel_squad"] = W.net_spend / W.squad_value_at_open; W["gross_spend_rel_squad"] = W.fees_in / W.squad_value_at_open
# league of the club that season
R = pd.read_csv("team_season_expect.csv")[["club_id", "season", "country", "tier"]]
last = R.sort_values("season").groupby("club_id").tail(1); R = pd.concat([R, last.assign(season=last.season + 1)]).drop_duplicates(["club_id", "season"])
W = W.merge(R, on=["club_id", "season"], how="left")
W = W.sort_values(["club_id", "season", "window"]); W.to_csv("club_window_transfers.csv.gz", index=False)
L = W.dropna(subset=["country"]).groupby(["country", "tier", "season", "window"]).agg(clubs=("club_id", "nunique"), arrivals=("arrivals", "sum"), paid_arrivals=("paid_arrivals", "sum"),
      fees_in=("fees_in", "sum"), fees_out=("fees_out", "sum"), mv_in=("mv_in", "sum"), mv_out=("mv_out", "sum"), record_signing=("record_signing", "max")).reset_index()
L["net_spend"] = L.fees_in - L.fees_out           # >0: the league as a whole bought more than it sold (to clubs outside it)
for c in ("fees_in", "fees_out", "net_spend", "record_signing"):
    L[f"{c}_real_2025eur"] = L[c] * L.season.map(I.cpi_to_2025); L[f"{c}_market_2025"] = L[c] * L.season.map(I.football_to_2025)
L.to_csv("league_window_transfers.csv.gz", index=False)
print("club windows:", len(W), "league windows:", len(L))
x = L[(L.tier == 1) & (L.window != "outside") & L.season.isin([2015, 2019, 2023])].pivot_table(index="country", columns=["season", "window"], values="fees_in").div(1e6).round(0)
print(x.to_string())
top = W[(W.tier == 1)].sort_values("fees_in_market_2025", ascending=False).head(5)
print(top[["club_id", "season", "window", "fees_in", "fees_out", "net_spend", "fees_in_market_2025"]].to_string())
