"""Player tables for the app (Transfermarkt export, matched to our clubs and managers). Reads tm/ (appearances, games, club_games, clubs, competitions,
players, starts = starting XIs cut from game_lineups) and the value/transfer tables built by value_tables.py. Writes to out/:
  players_profile.csv.gz   one row per player: profile, current and peak value, current club, first and last appearance, totals
  player_seasons.csv.gz    player x club x season: league / domestic cup / European appearances, starts, minutes, goals, assists, cards; age and value at the start
  player_managers.csv.gz   player x manager: games, starts, minutes, goals, assists under that manager (manager from the team sheet, matched by name)
  manager_signings.csv.gz  every arrival at a club during a manager's spell: fee, value then and one year later (in 2025 market euros too)
  manager_debuts.csv.gz    youth debuts: first appearance in the data at 21 or under, not bought by that club, after the data's first year"""
import re, unicodedata, numpy as np, pandas as pd, warnings; warnings.filterwarnings("ignore")
I = pd.read_csv("inflation.csv").set_index("season")
mp = pd.read_csv("tm_club_map.csv"); ours = mp.set_index("tm").ours
tmc = pd.read_csv("tm/clubs.csv", usecols=["club_id", "name"]).set_index("club_id").name
comp = pd.read_csv("tm/competitions.csv", usecols=["competition_id", "type", "country_name"]).set_index("competition_id")
games = pd.read_csv("tm/games.csv", usecols=["game_id", "competition_id", "season", "date"], parse_dates=["date"]).set_index("game_id")
ap = pd.read_csv("tm/appearances.csv", usecols=["game_id", "player_id", "player_club_id", "date", "competition_id", "yellow_cards", "red_cards", "goals", "assists", "minutes_played"], parse_dates=["date"])
ap["season"] = ap.game_id.map(games.season)
ap["ctype"] = ap.competition_id.map(comp.type).map({"domestic_league": "league", "domestic_cup": "cup", "other": "cup", "international_cup": "europe"}).fillna("other")
st = pd.read_csv("tm/starts.csv.gz")
ap = ap.merge(st[["game_id", "player_id", "team_captain"]].assign(started=1), on=["game_id", "player_id"], how="left")
ap["started"] = ap.started.fillna(0).astype(int); ap["captain"] = ap.team_captain.fillna(0).astype(int)
P = pd.read_csv("players_tm.csv.gz", parse_dates=["date_of_birth", "contract_expiration_date"])
dob = P.set_index("player_id").date_of_birth
V = pd.read_csv("player_values.csv.gz", parse_dates=["date"]).sort_values("date")

# ---- player seasons ----
agg = dict(apps=("game_id", "size"), starts=("started", "sum"), minutes=("minutes_played", "sum"), goals=("goals", "sum"), assists=("assists", "sum"), yellow=("yellow_cards", "sum"), red=("red_cards", "sum"))
base = ap.groupby(["player_id", "player_club_id", "season"]).agg(**agg)
parts = [base] + [ap[ap.ctype == k].groupby(["player_id", "player_club_id", "season"]).agg(**{f"{k}_{a}": b for a, b in agg.items() if a in ("apps", "starts", "minutes", "goals", "assists")}) for k in ("league", "cup", "europe")]
PS = pd.concat(parts, axis=1).fillna(0).reset_index().rename(columns={"player_club_id": "tm_club"})
for c in PS.columns:
    if c not in ("player_id", "tm_club", "season"): PS[c] = PS[c].astype(int)
PS["club_id"] = PS.tm_club.map(ours); PS["club"] = PS.tm_club.map(tmc)
start = pd.to_datetime(PS.season.astype(str) + "-08-01")
PS["age"] = ((start - PS.player_id.map(dob)).dt.days / 365.25).round(1)
# value at the start of the season: latest valuation in the year before 1 August
vv = V[["player_id", "date", "market_value_in_eur"]].rename(columns={"date": "vdate", "market_value_in_eur": "value"})
PS = PS.sort_values("season"); PS["start"] = start.loc[PS.index]
PS = pd.merge_asof(PS.sort_values("start"), vv.sort_values("vdate"), left_on="start", right_on="vdate", by="player_id", direction="backward", tolerance=pd.Timedelta(days=365)).drop(columns=["vdate", "start"])
PS["value_market_2025"] = PS.value * PS.season.map(I.football_to_2025).fillna(1.0)
PS.to_csv("out/player_seasons.csv.gz", index=False)
print("player seasons:", len(PS), "players:", PS.player_id.nunique(), "with our club:", int(PS.club_id.notna().sum()))

# ---- manager on each team sheet (club_games), matched to our managers by unique normalised name ----
def norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z ]", "", s).strip()
mg = pd.read_csv("data/managers.csv.gz"); mg["n"] = mg.canonical_name.map(norm)
uniq = mg.groupby("n").manager_id.agg(list); uniq = uniq[uniq.map(len) == 1].map(lambda v: v[0])
cg = pd.read_csv("tm/club_games.csv", usecols=["game_id", "club_id", "own_manager_name"])
cg["manager_id"] = cg.own_manager_name.map(norm).map(uniq)
a2 = ap.merge(cg[["game_id", "club_id", "manager_id"]].rename(columns={"club_id": "player_club_id"}), on=["game_id", "player_club_id"], how="left")
print("appearances with a matched manager:", round(a2.manager_id.notna().mean(), 3))
PM = a2.dropna(subset=["manager_id"]).groupby(["player_id", "manager_id"]).agg(games=("game_id", "size"), starts=("started", "sum"), minutes=("minutes_played", "sum"),
      goals=("goals", "sum"), assists=("assists", "sum"), first=("date", "min"), last=("date", "max"), clubs=("player_club_id", lambda x: "|".join(sorted({str(tmc.get(c, c)) for c in x})))).reset_index()
PM["manager_id"] = PM.manager_id.astype(int); PM.to_csv("out/player_managers.csv.gz", index=False)
print("player-manager pairs:", len(PM))

# ---- debuts: first appearance in the data, for players whose first game is at least a year after the data starts ----
first = a2.sort_values("date").groupby("player_id").head(1)
first = first[first.date >= ap.date.min() + pd.Timedelta(days=365)]
first = first.assign(age=((first.date - first.player_id.map(dob)).dt.days / 365.25).round(1), club=first.player_club_id.map(tmc), club_id=first.player_club_id.map(ours))
# youth debuts only: aged 21 or under and not bought by that club before the game (a bought player's first game here is a signing, not a debut)
T0 = pd.read_csv("transfers_enriched.csv.gz", usecols=["player_id", "to_club_id", "transfer_date", "transfer_fee"], parse_dates=["transfer_date"])
bought = first.merge(T0, left_on=["player_id", "player_club_id"], right_on=["player_id", "to_club_id"], how="left")
bought = bought[(bought.transfer_date <= bought.date) & (bought.transfer_fee.fillna(0) > 0)].player_id.unique()
first = first[(first.age <= 21) & ~first.player_id.isin(bought)]
D_ = first.dropna(subset=["manager_id"])[["player_id", "manager_id", "date", "club", "club_id", "age", "competition_id", "minutes_played"]]
D_["manager_id"] = D_.manager_id.astype(int); D_.to_csv("out/manager_debuts.csv.gz", index=False); print("debuts with a manager:", len(D_))

# ---- signings during each manager's spell (our spells; arrivals at his club between his first match - 30 days and his last match) ----
T = pd.read_csv("transfers_enriched.csv.gz", parse_dates=["transfer_date"]); T = T[~T.future_dated & T.to_our_club_id.notna()]
sp = pd.read_csv("data/spells.csv.gz", parse_dates=["first_match", "last_match"]); sp = sp[~sp.interim_inside_spell.astype(bool)]
x = T.merge(sp[["spell_id", "manager_id", "club_id", "first_match", "last_match"]], left_on="to_our_club_id", right_on="club_id")
x = x[(x.transfer_date >= x.first_match - pd.Timedelta(days=30)) & (x.transfer_date <= x.last_match)]
x = x.sort_values("first_match").drop_duplicates(["player_id", "transfer_date", "to_our_club_id"], keep="last")
x["d1"] = x.transfer_date + pd.Timedelta(days=365)
x = pd.merge_asof(x.sort_values("d1"), vv.rename(columns={"value": "value_1y"}).sort_values("vdate"), left_on="d1", right_on="vdate", by="player_id", direction="backward", tolerance=pd.Timedelta(days=200))
x["season"] = np.where(x.transfer_date.dt.month >= 7, x.transfer_date.dt.year, x.transfer_date.dt.year - 1)
x["growth_1y"] = x.value_1y / x.market_value_in_eur - 1
S = x[["manager_id", "spell_id", "player_id", "player_name", "transfer_date", "season", "from_club_name", "to_club_name", "club_id", "transfer_fee", "fee_known", "fee_market_2025",
       "market_value_in_eur", "mv_market_2025", "value_1y", "growth_1y"]]
S.to_csv("out/manager_signings.csv.gz", index=False); print("signings:", len(S), "managers:", S.manager_id.nunique())

# ---- player profiles ----
tot = ap.groupby("player_id").agg(apps=("game_id", "size"), minutes=("minutes_played", "sum"), goals=("goals", "sum"), assists=("assists", "sum"), first_app=("date", "min"), last_app=("date", "max"))
pk = V.loc[V.groupby("player_id").market_value_in_eur.idxmax(), ["player_id", "date", "value_market_2025"]].set_index("player_id")
pr = P.join(tot, on="player_id").join(pk.rename(columns={"date": "peak_date", "value_market_2025": "peak_value_market_2025"}), on="player_id")
pr["current_club"] = pr.current_club_id.map(tmc).fillna(pr.current_club_name)
pr.to_csv("out/players_profile.csv.gz", index=False); print("profiles:", len(pr))
