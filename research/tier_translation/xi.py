"""Nested baselines for top flights 2012+: rating (last season) -> + squad value -> + value of the XI fielded (pre-season valuations).
Components of a manager's over-performance vs the rating baseline: budget, selection/availability, results beyond the XI ("coaching")."""
import numpy as np, pandas as pd, statsmodels.api as sm
from scipy.special import expit
from lib import load_tm, spells, moves, slope, kfor
CMAP = {"GB1":"England","ES1":"Spain","IT1":"Italy","L1":"Germany","FR1":"France","NL1":"Netherlands","PO1":"Portugal","BE1":"Belgium","TR1":"Turkey","GR1":"Greece","SC1":"Scotland"}
mp = pd.read_csv("tm_club_map.csv").set_index("tm").ours
g = pd.read_csv("tm/games.csv", usecols=["game_id","competition_id","date","home_club_id","away_club_id"])
g = g[g.competition_id.isin(CMAP)].copy(); g["h"] = g.home_club_id.map(mp); g["a"] = g.away_club_id.map(mp); g = g.dropna(subset=["h","a"])
m = pd.read_csv("data/matches.csv.gz", low_memory=False); m = m[(m.competition_type == "league") & m.canonical_match_id.isna()]
gm = g.merge(m[["match_id","match_date","home_id","away_id"]], left_on=["date","h","a"], right_on=["match_date","home_id","away_id"])
print("TM league games matched to our matches:", len(gm), "of", len(g))
X = pd.read_csv("tm/xi_values.csv.gz")
X["ours"] = X.club_id.map(mp)
X = X.merge(gm[["game_id","match_id"]], on="game_id").dropna(subset=["ours"]).rename(columns={"ours":"club"})[["match_id","club","xi_value_pre","valued_pre","xi_value_now"]]
X["club"] = X.club.astype(int)
# top-11 pre-season squad value per club-season
v = pd.read_csv("tm/player_valuations.csv", parse_dates=["date"]); rows = []
for S in range(2012, 2026):
    cut = pd.Timestamp(f"{S}-08-01"); w = v[(v.date < cut) & (v.date >= cut - pd.Timedelta(days=365))].sort_values("date").drop_duplicates("player_id", keep="last")
    w = w.sort_values("market_value_in_eur", ascending=False).groupby("current_club_id").head(11)
    rows.append(w.groupby("current_club_id").market_value_in_eur.sum().reset_index().assign(season=S))
Q = pd.concat(rows); Q["club_id"] = Q.current_club_id.map(mp); Q = Q.dropna(subset=["club_id"]).astype({"club_id": int}).rename(columns={"market_value_in_eur":"top11"})[["club_id","season","top11"]]
tm = load_tm()
tm = tm[(tm.division_level == 1) & (tm.season >= 2012)]
tm = tm.merge(X.rename(columns={"club":"club_id"}), on=["match_id","club_id"], how="left")
tm = tm.merge(X.rename(columns={"club":"opponent_id","xi_value_pre":"opp_xi_pre","valued_pre":"opp_valued","xi_value_now":"opp_xi_now"}), on=["match_id","opponent_id"], how="left")
tm = tm.merge(Q, on=["club_id","season"], how="left").merge(Q.rename(columns={"club_id":"opponent_id","top11":"opp_top11"}), on=["opponent_id","season"], how="left")
E2 = pd.read_csv("team_season_expect_squad.csv")[["club_id","season","s_exp2"]]
tm = tm.merge(E2, on=["club_id","season"], how="left")
ok = (tm.valued_pre >= 9) & (tm.opp_valued >= 9) & tm.top11.notna() & tm.opp_top11.notna() & tm.s_exp2.notna()
d = tm[ok].copy()
print("top-flight team-matches 2012+ with XI values on both sides:", len(d), "of", len(tm))
d["gap_own"] = np.log(d.xi_value_pre) - np.log(d.top11); d["gap_opp"] = np.log(d.opp_xi_pre) - np.log(d.opp_top11)
ol = pd.read_csv("ologit.csv", index_col=0).iloc[:, 0]; ha = pd.read_csv("ha.csv", index_col=0).iloc[:, 0]; ts = pd.read_csv("ratings_full.csv").set_index(["club_id","season"]).s
d["s_opp"] = ts.reindex(pd.MultiIndex.from_arrays([d.opponent_id, d.season])).values
h = ha.reindex("L:" + d.country).values; sign = np.where(d.home, 1, -1)
d["mu_R"] = sign * h + d.s_exp - 0 if False else np.nan
E1 = pd.read_csv("team_season_expect.csv").set_index(["club_id","season"]).s_exp
d["s_exp"] = E1.reindex(pd.MultiIndex.from_arrays([d.club_id, d.season])).values
d["mu_R"] = sign * h + d.s_exp - d.s_opp; d["mu_S"] = sign * h + d.s_exp2 - d.s_opp
gd = (d.goals_for - d.goals_against).clip(-6, 6)
# XI baseline: GD - home = b1 * (log XI own - log XI opp) + b2 * (expected own strength - opponent strength), pooled over all managers
d["lxi"] = np.log(d.xi_value_pre) - np.log(d.opp_xi_pre); d["sdiff"] = d.s_exp2 - d.s_opp
f = sm.OLS(gd - sign * h, d[["lxi","sdiff"]]).fit(cov_type="cluster", cov_kwds={"groups": d.club_id})
print("XI baseline:", {k: f"{f.params[k]:.3f} (se {f.bse[k]:.3f})" for k in f.params.index}, "R2", round(f.rsquared, 3))
fr = sm.OLS(gd - sign * h, d[["sdiff"]]).fit(); fs = sm.OLS(gd - sign * h, (d.s_exp2 - d.s_opp).to_frame("s2")).fit()
print("match-level R2 of GD: rating", round(fr.rsquared, 3), "| squad", round(fs.rsquared, 3), "| XI + rating", round(f.rsquared, 3))
d["mu_X"] = sign * h + f.params.lxi * d.lxi + f.params.sdiff * d.sdiff
def xpts(mu, home):
    mh = np.where(home, mu, -mu)                       # back to home-perspective (mu already carries the home sign)
    pa = expit(ol.c1 - ol.b * mh); pad = expit(ol.c2 - ol.b * mh)
    return np.where(home, 3 * (1 - pad), 3 * pa) + (pad - pa)
for k in "RSX": d[f"xp_{k}"] = xpts(d[f"mu_{k}"].values, d.home.values)
d["budget"] = d.xp_S - d.xp_R; d["selection"] = d.xp_X - d.xp_S; d["coaching"] = d.points - d.xp_X; d["total"] = d.points - d.xp_R
for c in ["budget","selection","coaching","total"]: d[c] = d[c] - d.groupby(["country","season"])[c].transform("mean")
print("per-match sd:", d[["budget","selection","coaching","total"]].std().round(3).to_dict())
d.to_parquet("xi_matches.parquet")
