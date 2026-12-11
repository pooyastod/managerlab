"""Hire-level variables from the Transfermarkt export, top-flight hires 2012-13 onwards. Groups:
 A squad at the hire date   B squad profile (players actually used)   C transfers   D league   E club context   F style / manager background
Money comes nominal (eur), real (2025 euros, euro-area HICP) and market-adjusted (2025 market, football index); relative measures are within the league."""
import unicodedata, re
import numpy as np, pandas as pd

import sys
# optional: python3 hire_vars.py <rows.csv> <out.csv> <snapshots.parquet>  (rows need spell_id, manager_id, club_id, country, tier, start; used for club contexts)
ARG_IN, ARG_OUT, ARG_SNAP = (sys.argv[1:4] + [None] * 3)[:3]
H = pd.read_csv(ARG_IN or "hires_model.csv", parse_dates=["start"])
H = H[(H.tier == 1) & (H.start >= "2012-07-01")].copy()
H["month"] = H.start.values.astype("datetime64[M]")
I = pd.read_csv("inflation.csv").set_index("season")
S = pd.read_parquet(ARG_SNAP or "squad_snapshots.parquet")
R = pd.read_csv("team_season_expect.csv")[["club_id", "season", "country", "tier"]]
last = R.sort_values("season").groupby("club_id").tail(1); R = pd.concat([R, last.assign(season=last.season + 1)]).drop_duplicates(["club_id", "season"])
mp = pd.read_csv("tm_club_map.csv"); tm_of = mp.set_index("ours").tm; ours_of = mp.set_index("tm").ours
def season_of(d): return np.where(d.dt.month >= 7, d.dt.year, d.dt.year - 1)

# ---------- A + D: squad and league at the hire date (snapshot of the hire month) ----------
S["season"] = season_of(S.month)
S = S.merge(R, on=["club_id", "season"], how="left")
S = S[S.tier == 1].copy()
S["lv"] = np.log(S.value_top25.clip(lower=1e5))
grp = S.groupby(["country", "month"])
S["lv_rel"] = S.lv - grp.lv.transform("mean")
S["value_rank"] = grp.value_top25.rank(ascending=False, method="min")
S["value_share"] = S.value_top25 / grp.value_top25.transform("sum")
S["league_clubs"] = grp.club_id.transform("size")
def gini(x):
    x = np.sort(np.asarray(x, float)); n = len(x)
    return float((2 * np.arange(1, n + 1) - n - 1).dot(x) / (n * x.sum())) if n > 1 and x.sum() > 0 else np.nan
lg = grp.agg(league_value=("value_top25", "sum"), league_gini=("value_top25", gini)).reset_index()
lg["league_value_12m_ago"] = lg.merge(lg.assign(month=lg.month + pd.DateOffset(months=12))[["country", "month", "league_value"]], on=["country", "month"], how="left", suffixes=("", "_p")).league_value_p.values
lg["league_growth_12m"] = np.log(lg.league_value / lg.league_value_12m_ago)
S = S.merge(lg[["country", "month", "league_value", "league_gini", "league_growth_12m"]], on=["country", "month"], how="left")
prev = S[["club_id", "month", "lv", "lv_rel"]].assign(month=S.month + pd.DateOffset(months=12)).rename(columns={"lv": "lv_12m_ago", "lv_rel": "lv_rel_12m_ago"})
S = S.merge(prev, on=["club_id", "month"], how="left")
A = H[["spell_id", "club_id", "month", "start", "country"]].merge(S.drop(columns=["country"]), on=["club_id", "month"], how="left")
A["hseason"] = season_of(A.start)
cpi = A.hseason.map(I.cpi_to_2025).fillna(I.cpi_to_2025.loc[I.index.max()]); fb = A.hseason.map(I.football_to_2025).fillna(I.football_to_2025.loc[I.index.max()])   # seasons after the index ends use the latest deflators
out = pd.DataFrame({"spell_id": A.spell_id})
out["sq_value_eur"] = A.value_top25
out["sq_value_real_2025eur"] = A.value_top25 * cpi
out["sq_value_market_2025"] = A.value_top25 * fb
out["sq_value_rel_league"] = A.lv_rel                                  # log value minus league mean log value
out["sq_value_rank"] = A.value_rank; out["sq_value_share"] = A.value_share
out["sq_top11_share"] = A.value_top11 / A.value_top25                 # how much sits in the best 11
out["sq_top3_share"] = A.value_top3 / A.value_top25                   # star concentration
out["sq_depth_players"] = A.players
out["sq_age_top25"] = A.age_top25; out["sq_age_value_weighted"] = A.age_value_weighted
for k in ("gk", "def", "mid", "att"): out[f"sq_share_{k}"] = A[f"value_{k}"] / A.value_top25
out["sq_star_rel"] = np.log(A.max_player_value.clip(lower=1e5)) - A.lv + np.log(25)   # best player vs an average top-25 player
out["sq_momentum_12m"] = A.lv_rel - A.lv_rel_12m_ago                   # change in value relative to the league over the past year
# foreign share of the top 25 (citizenship differs from the league's country)
home_names = {"Turkey": {"Turkey", "Türkiye"}, "England": {"England"}, "Scotland": {"Scotland"}}
def foreign_share(row):
    c = row.citizenships
    if not isinstance(c, str) or not c: return np.nan
    xs = c.split("|"); home = home_names.get(row.country, {row.country})
    return float(np.mean([x not in home for x in xs]))
out["sq_foreign_share"] = [foreign_share(r) for r in A.itertuples()]
out["lg_value_market_2025"] = A.league_value * fb
out["lg_value_real_2025eur"] = A.league_value * cpi
out["lg_gini"] = A.league_gini; out["lg_growth_12m"] = A.league_growth_12m; out["lg_clubs"] = A.league_clubs
rat = pd.read_csv("ratings_full.csv")
epl = rat[(rat.country == "England") & (rat.tier == 1)].groupby("season").s.mean()
lstr = rat[rat.tier == 1].groupby(["country", "season"]).s.mean()
out["lg_strength_vs_epl"] = [lstr.get((c, s), np.nan) - epl.get(s, np.nan) for c, s in zip(A.country, A.hseason)]
out["inflation_cpi_to_2025"] = cpi.values; out["inflation_football_to_2025"] = fb.values
print("A/D done:", out.sq_value_eur.notna().sum(), "of", len(out), "hires have a squad snapshot")

# ---------- B: players actually used in the 10 league games before the hire ----------
ap = pd.read_csv("tm/appearances.csv", usecols=["game_id", "player_id", "player_club_id", "date", "competition_id", "minutes_played"], parse_dates=["date"])
COMP = {"England": "GB1", "Spain": "ES1", "Italy": "IT1", "Germany": "L1", "France": "FR1", "Netherlands": "NL1", "Portugal": "PO1", "Belgium": "BE1", "Turkey": "TR1", "Greece": "GR1", "Scotland": "SC1"}
LEAGUES = {"GB1", "ES1", "IT1", "L1", "FR1", "NL1", "PO1", "BE1", "TR1", "GR1", "SC1"}
ap = ap[ap.competition_id.isin(LEAGUES)].copy(); ap["club_id"] = ap.player_club_id.map(ours_of); ap = ap.dropna(subset=["club_id"]); ap["club_id"] = ap.club_id.astype(int)
pl = pd.read_csv("tm/players.csv", usecols=["player_id", "date_of_birth", "country_of_citizenship"], parse_dates=["date_of_birth"]).set_index("player_id")
ap["age"] = (ap.date - ap.player_id.map(pl.date_of_birth)).dt.days / 365.25
ap["cit"] = ap.player_id.map(pl.country_of_citizenship)
first_for_club = ap.groupby(["player_id", "club_id"]).date.min().rename("first_date")
ap = ap.join(first_for_club, on=["player_id", "club_id"])
games = ap[["club_id", "game_id", "date"]].drop_duplicates().sort_values("date")
rowsB = []
for h in H.itertuples():
    g = games[(games.club_id == h.club_id) & (games.date < h.start)].tail(10)
    if len(g) < 6: rowsB.append(dict(spell_id=h.spell_id)); continue
    a = ap[ap.game_id.isin(g.game_id) & (ap.club_id == h.club_id)]
    m = a.minutes_played.clip(lower=0); tot = m.sum()
    if tot == 0: rowsB.append(dict(spell_id=h.spell_id)); continue
    home = home_names.get(h.country, {h.country})
    rowsB.append(dict(spell_id=h.spell_id, used_players_10g=a.player_id.nunique(), used_age_minutes=np.average(a.age.fillna(a.age.mean()), weights=m + 1e-9),
                      used_u21_minutes_share=float(m[a.age < 21].sum() / tot), used_u23_minutes_share=float(m[a.age < 23].sum() / tot),
                      used_foreign_minutes_share=float(m[~a.cit.isin(home)].sum() / tot), used_new_signing_minutes_share=float(m[(h.start - a.first_date).dt.days < 365].sum() / tot),
                      used_minutes_concentration=float((a.groupby("player_id").minutes_played.sum().nlargest(11).sum()) / tot)))
B = pd.DataFrame(rowsB); print("B done:", B.used_players_10g.notna().sum(), "hires")

# ---------- C: transfers around the hire ----------
tr = pd.read_csv("tm/transfers.csv", parse_dates=["transfer_date"])
tr = tr[tr.transfer_date <= "2026-09-01"].copy()
tr["fee_known"] = tr.transfer_fee.notna(); tr["fee"] = tr.transfer_fee.fillna(0.0); tr["mv"] = tr.market_value_in_eur.fillna(0.0)
tr["to"] = tr.to_club_id.map(ours_of); tr["frm"] = tr.from_club_id.map(ours_of)
def window(cid, a, b):
    x = tr[(tr.transfer_date > a) & (tr.transfer_date <= b)]
    i = x[x.to == cid]; o = x[x.frm == cid]
    return dict(fees_in=i.fee.sum(), fees_out=o.fee.sum(), arrivals=len(i), departures=len(o), mv_in=i.mv.sum(), mv_out=o.mv.sum(),
                paid_arrivals=int((i.fee > 0).sum()), fee_known_share=float(pd.concat([i, o]).fee_known.mean()) if len(i) + len(o) else np.nan)
rowsC = []
for h, cp, fbv in zip(H.itertuples(), cpi.values, fb.values):
    b4 = window(h.club_id, h.start - pd.Timedelta(days=365), h.start); af = window(h.club_id, h.start, h.start + pd.Timedelta(days=200))
    r = dict(spell_id=h.spell_id)
    for k, v in b4.items(): r[f"tr_before_{k}"] = v
    for k, v in af.items(): r[f"tr_after_{k}"] = v                     # AFTER the hire: board backing, partly an outcome
    for side, d in (("before", b4), ("after", af)):
        net = d["fees_in"] - d["fees_out"]
        r[f"tr_{side}_net_spend_eur"] = net; r[f"tr_{side}_net_spend_real_2025eur"] = net * cp; r[f"tr_{side}_net_spend_market_2025"] = net * fbv
        r[f"tr_{side}_net_mv_market_2025"] = (d["mv_in"] - d["mv_out"]) * fbv
    rowsC.append(r)
C = pd.DataFrame(rowsC)
# relative to the league: net spend as a share of the club's squad value (comparable across leagues and years)
C = C.merge(out[["spell_id", "sq_value_eur"]], on="spell_id")
for side in ("before", "after"):
    C[f"tr_{side}_net_spend_rel_squad"] = C[f"tr_{side}_net_spend_eur"] / C.sq_value_eur
    C[f"tr_{side}_gross_spend_rel_squad"] = C[f"tr_{side}_fees_in"] / C.sq_value_eur
C = C.drop(columns="sq_value_eur"); print("C done")

# ---------- E: club context ----------
sp = pd.read_csv("data/spells.csv.gz", parse_dates=["first_match", "last_match"])
sp = sp[~sp.interim_inside_spell.astype(bool)]
m = pd.read_csv("data/matches.csv.gz", low_memory=False)
eu = m[m.competition_type == "continental"]
eu_n = pd.concat([eu[["home_id", "season"]].rename(columns={"home_id": "club_id"}), eu[["away_id", "season"]].rename(columns={"away_id": "club_id"})]).value_counts()
g = pd.read_csv("tm/games.csv", usecols=["game_id", "competition_id", "date", "home_club_id", "attendance", "home_club_formation", "away_club_formation", "away_club_id",
                                          "home_club_manager_name", "away_club_manager_name"], parse_dates=["date"])
g = g[g.competition_id.isin(LEAGUES)]
g["h"] = g.home_club_id.map(ours_of); g["a"] = g.away_club_id.map(ours_of)
rat_move = pd.read_csv("team_season_expect.csv").set_index(["club_id", "season"]).move
rowsE = []
for h, hs in zip(H.itertuples(), season_of(H.start)):
    before = sp[(sp.club_id == h.club_id) & (sp.first_match < h.start)]
    prev = before.sort_values("first_match").tail(1)
    win = g[(g.date < h.start) & (g.date >= h.start - pd.Timedelta(days=365)) & (g.competition_id == COMP[h.country]) & (g.attendance >= 1000)]
    att = win[win.h == h.club_id].attendance; lg_mean = win.attendance.mean()
    rowsE.append(dict(spell_id=h.spell_id, club_managers_3y=int(((before.first_match >= h.start - pd.Timedelta(days=3 * 365))).sum()),
                      club_prev_manager_games=(int(prev.games.iloc[0]) if len(prev) and "games" in prev else np.nan),
                      club_prev_manager_days=(int((prev.last_match.iloc[0] - prev.first_match.iloc[0]).days) if len(prev) else np.nan),
                      club_attendance=float(att.mean()) if att.notna().any() else np.nan,
                      club_attendance_rel_league=float(np.log(att.mean() / lg_mean)) if att.notna().any() and lg_mean > 0 else np.nan,
                      club_european_games=int(eu_n.get((h.club_id, hs), 0)), club_promoted=int(rat_move.get((h.club_id, hs), "") == "prom")))
E = pd.DataFrame(rowsE)
print("E done")   # attendance: games with >=1000 fans only (drops closed-doors games); relative = log(club mean / league mean, same 12 months)

# ---------- F: style and manager background (formations and squads of his previous teams, from Transfermarkt manager names) ----------
def norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z ]", "", s).strip()
mg = pd.read_csv("data/managers.csv.gz").set_index("manager_id").canonical_name.map(norm)
gg = pd.concat([g[["game_id", "date", "home_club_formation", "home_club_manager_name", "h"]].set_axis(["game_id", "date", "formation", "mgr", "club_id"], axis=1),
                g[["game_id", "date", "away_club_formation", "away_club_manager_name", "a"]].set_axis(["game_id", "date", "formation", "mgr", "club_id"], axis=1)])
gg["mgr"] = gg.mgr.map(norm); gg["back3"] = gg.formation.astype(str).str.match(r"^[35]-").astype(float); gg.loc[gg.formation.isna(), "back3"] = np.nan
gg["two_strikers"] = gg.formation.astype(str).str.contains(r"4-4-2|3-5-2|4-3-1-2|5-3-2|3-1-4-2|4-1-3-2", regex=True).astype(float); gg.loc[gg.formation.isna(), "two_strikers"] = np.nan
# player age per manager-game for his youth policy: average starter age via appearances (minutes-weighted)
ap_age = ap.groupby(["game_id", "club_id"]).apply(lambda x: pd.Series({"age_used": np.average(x.age.fillna(x.age.mean()), weights=x.minutes_played.clip(lower=0) + 1e-9),
                                                                         "u21_share": float(x.minutes_played[x.age < 21].sum() / max(x.minutes_played.sum(), 1))}), include_groups=False).reset_index()
gg = gg.merge(ap_age, on=["game_id", "club_id"], how="left")
rowsF = []
for h in H.itertuples():
    name = mg.get(h.manager_id, "")
    mine = gg[(gg.mgr == name) & (gg.date < h.start)] if name else gg.iloc[:0]
    club_before = gg[(gg.club_id == h.club_id) & (gg.date < h.start)].sort_values("date").tail(10)
    r = dict(spell_id=h.spell_id, style_prev_games=len(mine), style_mgr_back3=mine.back3.mean(), style_mgr_two_strikers=mine.two_strikers.mean(),
             style_mgr_formations_used=mine.formation.nunique() if len(mine) else np.nan, style_mgr_age_used=mine.age_used.mean(), style_mgr_u21_share=mine.u21_share.mean(),
             style_club_back3=club_before.back3.mean(), style_club_two_strikers=club_before.two_strikers.mean(), style_club_age_used=club_before.age_used.mean())
    r["style_fit_back3"] = 1 - abs(r["style_mgr_back3"] - r["style_club_back3"]) if pd.notna(r["style_mgr_back3"]) and pd.notna(r["style_club_back3"]) else np.nan
    r["style_fit_strikers"] = 1 - abs(r["style_mgr_two_strikers"] - r["style_club_two_strikers"]) if pd.notna(r["style_mgr_two_strikers"]) and pd.notna(r["style_club_two_strikers"]) else np.nan
    r["style_age_gap"] = r["style_mgr_age_used"] - r["style_club_age_used"] if pd.notna(r["style_mgr_age_used"]) else np.nan
    rowsF.append(r)
F = pd.DataFrame(rowsF)
mgr = pd.read_csv("data/managers.csv.gz").set_index("manager_id")
F = F.merge(H[["spell_id", "manager_id", "country"]], on="spell_id")
F["mgr_foreign"] = (F.manager_id.map(mgr.nationality).fillna("") != F.country).astype(int)
F.loc[F.manager_id.map(mgr.nationality).isna(), "mgr_foreign"] = np.nan
F = F.drop(columns=["manager_id", "country"]); print("F done:", int((F.style_prev_games > 0).sum()), "hires with Transfermarkt games for the manager before")

V = H[["spell_id"]].merge(out, on="spell_id").merge(B, on="spell_id", how="left").merge(C, on="spell_id", how="left").merge(E, on="spell_id", how="left").merge(F, on="spell_id", how="left")
V.to_csv(ARG_OUT or "hire_vars.csv", index=False)
print(V.shape); print(V.notna().mean().round(2).sort_values().head(15).to_dict())
