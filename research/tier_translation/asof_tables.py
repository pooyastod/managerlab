"""Tables that let the app rebuild every candidate and club input as of any date (no future information):
out/asof_manager_matches.csv.gz  every reliable team-match of a non-interim spell: manager, club, league, date, points above expectation (centred)
out/asof_manager_windows.csv.gz  every transfer window fully inside a manager's spell: net and gross spend vs squad value, with the spell's end date
out/asof_manager_spell_level.csv.gz  each spell's club level (squad value vs league at the start) and games, with the spell's end date
out/asof_manager_style.csv.gz    each Transfermarkt league game a manager led: shape (back three, two strikers), formation, age and under-21 share of minutes
out/club_phase_state.csv.gz      every club-season at 1 August and 1 December: league position, table percentile, points per game, form (last 8 games vs expectation)
Mid-season club contexts for the decision model (1 December, seasons 2012-2025) are added by decision_context.py --mid."""
import re, unicodedata, numpy as np, pandas as pd, warnings; warnings.filterwarnings("ignore")
from lib import load_tm
tm = load_tm().sort_values(["club_id", "season", "match_date", "match_id"])
sp = pd.read_csv("data/spells.csv.gz", parse_dates=["first_match", "last_match"])

# --- matches of non-interim spells (same rows as spells_op / careers) ---
rel = tm[tm.reliability.isin(["verified", "high", "medium"]) & tm.manager_id.notna()]
r = rel.merge(sp[["spell_id", "club_id", "manager_id", "first_match", "last_match", "interim_inside_spell"]], on=["club_id", "manager_id"])
r = r[(r.match_date >= r.first_match) & (r.match_date <= r.last_match) & ~r.interim_inside_spell.astype(bool)]
M = r[["manager_id", "spell_id", "club_id", "country", "division_level", "season", "match_date", "op"]].rename(columns={"division_level": "tier"})
M["manager_id"] = M.manager_id.astype(int); M["op"] = M.op.astype("float32")
M.to_csv("out/asof_manager_matches.csv.gz", index=False)
# check: rebuilt careers match the spell table
chk = M.groupby("manager_id").agg(n=("op", "size"), op=("op", "mean"))
s_ = pd.read_csv("spells_op.csv"); s_ = s_[~s_.interim_inside_spell.astype(bool)]
c2 = s_.assign(w=s_.n * s_.op).groupby("manager_id").agg(n=("n", "sum"), w=("w", "sum")); c2["op"] = c2.w / c2.n
j = chk.join(c2, rsuffix="_spells", how="inner"); print("career rebuild check: games equal", (j.n == j.n_spells).mean().round(4), "max op diff", (j.op - j.op_spells).abs().max().round(6))

# --- windows inside spells, spell club level ---
spo = s_.copy(); spo["start"] = pd.to_datetime(spo.start); spo["end"] = pd.to_datetime(spo.end)
W = pd.read_csv("club_window_transfers.csv.gz"); W = W[W.window != "outside"].copy()
W["w_start"] = pd.to_datetime(np.where(W.window == "summer", W.season.astype(str) + "-06-01", W.season.astype(str) + "-12-01"))
W["w_end"] = pd.to_datetime(np.where(W.window == "summer", W.season.astype(str) + "-09-30", (W.season + 1).astype(str) + "-02-28"))
W["net_rel"] = W.net_spend_rel_squad.clip(-1.5, 1.5); W["gross_rel"] = W.gross_spend_rel_squad.clip(0, 1.5)
x = spo[["manager_id", "club_id", "start", "end"]].merge(W[["club_id", "w_start", "w_end", "net_rel", "gross_rel"]], on="club_id")
x = x[(x.w_start >= x.start) & (x.w_end <= x.end) & x.net_rel.notna()]
x.rename(columns={"end": "spell_end"})[["manager_id", "spell_end", "w_end", "net_rel", "gross_rel"]].to_csv("out/asof_manager_windows.csv.gz", index=False)
S = pd.read_parquet("squad_snapshots.parquet")
R = pd.read_csv("team_season_expect.csv")[["club_id", "season", "country", "tier"]]
last = R.sort_values("season").groupby("club_id").tail(1); R = pd.concat([R, last.assign(season=last.season + 1)]).drop_duplicates(["club_id", "season"])
S["season"] = np.where(S.month.dt.month >= 7, S.month.dt.year, S.month.dt.year - 1); S = S.merge(R, on=["club_id", "season"])
S["lv"] = np.log(S.value_top25.clip(lower=1e5)); S["lv_rel"] = S.lv - S.groupby(["country", "tier", "month"]).lv.transform("mean")
lvrel = S.set_index(["club_id", "month"]).lv_rel
spo["lv_rel"] = [lvrel.get((c, pd.Timestamp(d).to_period("M").to_timestamp()), np.nan) for c, d in zip(spo.club_id, spo.start)]
spo[spo.lv_rel.notna()].rename(columns={"end": "spell_end"})[["manager_id", "spell_end", "lv_rel", "n"]].to_csv("out/asof_manager_spell_level.csv.gz", index=False)

# --- style per Transfermarkt game (same matching as hire_vars.py: manager name on the team sheet) ---
def norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z ]", "", s).strip()
LEAGUES = {"GB1", "ES1", "IT1", "L1", "FR1", "NL1", "PO1", "BE1", "TR1", "GR1", "SC1"}
mp = pd.read_csv("tm_club_map.csv"); ours = mp.set_index("tm").ours
g = pd.read_csv("tm/games.csv", usecols=["game_id", "competition_id", "date", "home_club_id", "away_club_id", "home_club_formation", "away_club_formation",
                                          "home_club_manager_name", "away_club_manager_name"], parse_dates=["date"])
g = g[g.competition_id.isin(LEAGUES)]
gg = pd.concat([g[["game_id", "date", "home_club_formation", "home_club_manager_name", "home_club_id"]].set_axis(["game_id", "date", "formation", "mgr", "tm_club"], axis=1),
                g[["game_id", "date", "away_club_formation", "away_club_manager_name", "away_club_id"]].set_axis(["game_id", "date", "formation", "mgr", "tm_club"], axis=1)])
gg["club_id"] = gg.tm_club.map(ours); gg["mgr"] = gg.mgr.map(norm)
gg["back3"] = gg.formation.astype(str).str.match(r"^[35]-").astype(float); gg.loc[gg.formation.isna(), "back3"] = np.nan
gg["two_strikers"] = gg.formation.astype(str).str.contains(r"4-4-2|3-5-2|4-3-1-2|5-3-2|3-1-4-2|4-1-3-2", regex=True).astype(float); gg.loc[gg.formation.isna(), "two_strikers"] = np.nan
ap = pd.read_csv("tm/appearances.csv", usecols=["game_id", "player_id", "player_club_id", "date", "competition_id", "minutes_played"], parse_dates=["date"])
ap = ap[ap.competition_id.isin(LEAGUES)]
dob = pd.read_csv("tm/players.csv", usecols=["player_id", "date_of_birth"], parse_dates=["date_of_birth"]).set_index("player_id").date_of_birth
ap["age"] = (ap.date - ap.player_id.map(dob)).dt.days / 365.25; ap["m"] = ap.minutes_played.clip(lower=0)
ap["am"] = ap.age.fillna(ap.age.mean()) * ap.m; ap["u21m"] = np.where(ap.age < 21, ap.m, 0)
pa = ap.groupby(["game_id", "player_club_id"]).agg(am=("am", "sum"), m=("m", "sum"), u21m=("u21m", "sum")).reset_index()
pa["age_used"] = pa.am / pa.m.replace(0, np.nan); pa["u21_share"] = pa.u21m / pa.m.replace(0, 1)
gg = gg.merge(pa.rename(columns={"player_club_id": "tm_club"})[["game_id", "tm_club", "age_used", "u21_share"]], on=["game_id", "tm_club"], how="left")
mg = pd.read_csv("data/managers.csv.gz"); mg["n"] = mg.canonical_name.map(norm)
uniq = mg.groupby("n").manager_id.agg(list); uniq = uniq[uniq.map(len) == 1].map(lambda v: v[0])
gg["manager_id"] = gg.mgr.map(uniq)
st = gg.dropna(subset=["manager_id"])[["manager_id", "date", "club_id", "formation", "back3", "two_strikers", "age_used", "u21_share"]]
st["manager_id"] = st.manager_id.astype(int); st.to_csv("out/asof_manager_style.csv.gz", index=False)
print("style games:", len(st), "managers:", st.manager_id.nunique())

# --- club state at 1 August and 1 December: position and form (same definitions as fit_data.py) ---
L = tm[["club_id", "season", "country", "division_level", "match_date", "points", "goals_for", "goals_against", "op"]].copy()
rows = []
for (c, s, t), lg in L.groupby(["country", "season", "division_level"]):
    for phase, d in (("pre", pd.Timestamp(f"{s}-08-01")), ("mid", pd.Timestamp(f"{s}-12-01"))):
        before = lg[lg.match_date < d]
        clubs = lg.club_id.unique()
        if len(before):
            tab = before.groupby("club_id").agg(pts=("points", "sum"), gp=("points", "size"), gf=("goals_for", "sum"), ga=("goals_against", "sum"))
            tab["ppg"] = tab.pts / tab.gp; tab["gd"] = tab.gf - tab.ga
            tab = tab.sort_values(["ppg", "gd"], ascending=False); tab["position"] = np.arange(1, len(tab) + 1)
            tab["table_pct"] = (tab.position - 1) / max(len(tab) - 1, 1)
        else: tab = pd.DataFrame(index=[])
        for cl in clubs:
            f = tm[(tm.club_id == cl) & (tm.match_date < d)].tail(8)
            rows.append(dict(club_id=int(cl), season=int(s), phase=phase, as_of=d.date(), country=c, tier=int(t), clubs=len(clubs),
                             games_played=int(tab.gp.get(cl, 0)) if len(tab) else 0, position=(int(tab.position[cl]) if cl in tab.index else None),
                             table_pct=(float(tab.table_pct[cl]) if cl in tab.index else None), ppg=(float(tab.ppg[cl]) if cl in tab.index else None),
                             pre_form=(float(f.op.mean()) if len(f) == 8 else None)))
P = pd.DataFrame(rows).drop_duplicates(["club_id", "season", "phase"]); P.to_csv("out/club_phase_state.csv.gz", index=False)
print("club phase rows:", len(P), "mid-season rows with a position:", int(P[(P.phase == "mid")].position.notna().sum()))
