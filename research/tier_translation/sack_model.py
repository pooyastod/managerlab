"""Who gets sacked? A per-match hazard model of in-season manager departures, 2012-13 to 2025-26.

One row per club and league match (with a reliably attributed, non-caretaker manager): after this match, is the manager gone
before the club's next league match of the season? Every feature uses only what was known after that match, and only
things that can also be computed live from a league table and its results (see live/), so the same model can run weekly:
  season and last-5 points against expectation, split into a goal-difference part and a "luck" part (points beyond what the
  goal difference usually brings), league position and its gap to the pre-season expectation, the bottom three,
  tenure, the manager's own record at the club and before it, how often the club changed manager lately, stage of season.
Expectation: pre-season expected strength of both teams (team_season_expect.s_exp) + home advantage + the ordered logit,
so nothing from the rest of the season leaks in.

Departures where the manager starts at another club within 45 days are "left for another job": censored, not events.
Caretaker spells (started and ended mid-season within 10 league games) are dropped: their end is not a sacking.

Validation: fit on 2012-13..2020-21, test on 2021-22..2025-26. Then the outcome-bias test (do clubs react to luck?).
Writes out/sack_model.json, out/sack_validation.csv, out/sack_calibration.csv, out/sack_outcome_bias.csv, out/sack_rows.parquet
"""
import json, numpy as np, pandas as pd, statsmodels.api as sm
from scipy.special import expit
from sklearn.metrics import roc_auc_score, log_loss, brier_score_loss

FIRST, SPLIT, LAST = 2012, 2021, 2025
REL = ["verified", "high", "medium"]
SHRINK_SEASON, SHRINK_SPELL, SHRINK_PRIOR = 5, 10, 46
HORIZON = 5                                     # games, for the "within the next 5 games" summaries

# ---------------------------------------------------------------- data
tm = pd.read_parquet("tmr_x.parquet")
tm = tm[tm.division_level.notna()].copy()
se = pd.read_csv("team_season_expect.csv").set_index(["club_id", "season"]).s_exp
ha = pd.read_csv("ha.csv", index_col=0).iloc[:, 0]; ol = pd.read_csv("ologit.csv", index_col=0).iloc[:, 0]
b, c1, c2 = ol["b"], ol["c1"], ol["c2"]


def xpts_pre(own, opp, home, h):
    """expected points from pre-season expected strengths only (the live layer uses the same function)"""
    mu_home = np.where(home, h + own - opp, h + opp - own)
    pa = expit(c1 - b * mu_home); pad = expit(c2 - b * mu_home)
    p_win = np.where(home, 1 - pad, pa)
    return 3 * p_win + (pad - pa)


tm["own_e"] = se.reindex(pd.MultiIndex.from_arrays([tm.club_id, tm.season])).values
tm["opp_e"] = se.reindex(pd.MultiIndex.from_arrays([tm.opponent_id, tm.season])).values
tm["h"] = ha.reindex("L:" + tm.country).values
tm["xp"] = xpts_pre(tm.own_e, tm.opp_e, tm.home, tm.h)
tm["gd"] = (tm.goals_for - tm.goals_against).clip(-6, 6)
# league offsets: points against expectation does not average zero within a league (draw rates differ, one expectation model
# for all leagues: La Liga runs about -0.25 a game). Centre with the league's mean in the PREVIOUS season, known beforehand,
# so the live layer can do the same with 2025-26.
tm["lgk"] = tm.country + ":" + tm.division_level.astype(int).astype(str)
offs = tm.assign(r_xp=tm.points - tm.xp).groupby(["lgk", "season"]).agg(off_xp=("r_xp", "mean"), off_op=("op", "mean")).reset_index()
offs["season"] += 1                                       # last season's offsets apply to this season
tm = tm.merge(offs, on=["lgk", "season"], how="left")
for c in ("off_xp", "off_op"):
    tm[c] = tm[c].fillna(tm.groupby("lgk")[c].transform("mean")).fillna(0)
tm["xp"] = tm.xp + tm.off_xp                              # expected points incl. the league's usual offset
tm["op"] = tm.op - tm.off_op                              # season-rating record, centred the same way
OFFSETS = offs
tm = tm.sort_values(["club_id", "season", "match_date", "match_id"]).reset_index(drop=True)

sp = pd.read_csv("data/spells.csv.gz", parse_dates=["first_match", "last_match"])
tm = tm.merge(sp[["spell_id", "club_id", "manager_id", "first_match", "last_match"]], on=["club_id", "manager_id"], how="left")
tm = tm[tm.spell_id.isna() | ((tm.match_date >= tm.first_match) & (tm.match_date <= tm.last_match))]
tm = tm.drop_duplicates(["match_id", "club_id"]).sort_values(["club_id", "season", "match_date", "match_id"]).reset_index(drop=True)

# ---------------------------------------------------------------- goal difference -> points (for the luck split)
fit_gd = tm[(tm.season >= FIRST) & (tm.season < SPLIT)]
# season level: ppg on gd per game, the usual "points a goal difference is worth"
sea = fit_gd.groupby(["club_id", "season"]).agg(ppg=("points", "mean"), gdpg=("gd", "mean"), n=("points", "size"))
sea = sea[sea.n >= 20]
g_fit = sm.OLS(sea.ppg, sm.add_constant(sea.gdpg)).fit()
GD_A, GD_B = float(g_fit.params["const"]), float(g_fit.params["gdpg"])
print(f"points per game ~ {GD_A:.3f} + {GD_B:.3f} x goal difference per game (season level, R2 {g_fit.rsquared:.3f})")

# ---------------------------------------------------------------- per club-season running features
g = tm.groupby(["club_id", "season"])
tm["k"] = g.cumcount() + 1
tm["n_games"] = g.points.transform("size")
for c in ("points", "xp", "gd", "goals_for", "goals_against"):
    tm["cum_" + c] = g[c].cumsum()


def last_n(col, n=5):
    return g[col].transform(lambda s: s.rolling(n, min_periods=1).sum())


tm["l5_pts"] = last_n("points"); tm["l5_xp"] = last_n("xp"); tm["l5_gd"] = last_n("gd"); tm["l5_n"] = g.points.transform(lambda s: s.rolling(5, min_periods=1).count())
# league table after each match date: rank by points, goal difference, goals for among the teams of that league season
tm["lg"] = tm.country + ":" + tm.division_level.astype(int).astype(str) + ":" + tm.season.astype(str)


def positions(d):
    out = pd.Series(index=d.index, dtype=float)
    teams = d.club_id.unique(); nt = len(teams)
    for dt in np.sort(d.match_date.unique()):
        upto = d[d.match_date <= dt]
        last = upto.groupby("club_id").tail(1).set_index("club_id")
        tab = last[["cum_points", "cum_gd", "cum_goals_for"]].reindex(teams).fillna(0)
        tab = tab.sort_values(["cum_points", "cum_gd", "cum_goals_for"], ascending=False)
        rank = pd.Series(np.arange(1, nt + 1), index=tab.index)
        today = d.match_date == dt
        out[today] = rank.reindex(d.loc[today, "club_id"]).values
    return pd.DataFrame({"pos": out, "nteams": nt}, index=d.index)


tm = tm[(tm.season >= FIRST - 1) & (tm.season <= LAST)].copy()
P = tm.groupby("lg", group_keys=False).apply(positions)
tm = tm.join(P)
# expected position from pre-season strength
er = tm.drop_duplicates(["lg", "club_id"])[["lg", "club_id", "own_e"]]
er["exp_rank"] = er.groupby("lg").own_e.rank(ascending=False, method="first")
tm = tm.merge(er[["lg", "club_id", "exp_rank"]], on=["lg", "club_id"], how="left")

# ---------------------------------------------------------------- manager / spell features
tm = tm.sort_values(["club_id", "match_date", "match_id"]).reset_index(drop=True)
rel = tm.reliability.isin(REL) & tm.manager_id.notna() & tm.spell_id.notna()
gs = tm[rel].groupby("spell_id")
tm.loc[rel, "spell_k"] = gs.cumcount() + 1
tm.loc[rel, "spell_op_cum"] = gs.op.cumsum()               # own record at the club so far (season-rating expectation; past info)
tm["spell_start_season"] = tm.spell_id.map(tm[rel].groupby("spell_id").season.min())
# prior record before this spell: all reliable matches of the manager before the spell's first match
allm = tm[tm.reliability.isin(REL) & tm.manager_id.notna() & tm.op.notna()].sort_values("match_date")
cum = allm.groupby("manager_id").agg(list)[["match_date", "op"]]
first = sp.set_index("spell_id").first_match


def prior_of(spell_id, manager_id):
    if manager_id not in cum.index: return 0.0, 0
    d = np.array(cum.at[manager_id, "match_date"], dtype="datetime64[ns]"); o = np.array(cum.at[manager_id, "op"], dtype=float)
    m = d < np.datetime64(first[spell_id]); n = int(m.sum())
    return float(o[m].sum() / (n + SHRINK_PRIOR)), n


pri = {s: prior_of(s, mgr) for s, mgr in tm[rel].drop_duplicates("spell_id")[["spell_id", "manager_id"]].itertuples(index=False)}
tm["prior"] = tm.spell_id.map(lambda s: pri.get(s, (np.nan, 0))[0])
tm["prior_n"] = tm.spell_id.map(lambda s: pri.get(s, (np.nan, 0))[1])
# club turnover: permanent spells starting at the club in the 3 years before the match
spf = sp[(sp.games >= 11)][["club_id", "first_match"]].sort_values("first_match")
tby = spf.groupby("club_id").first_match.apply(lambda s: s.values.astype("datetime64[ns]"))


def turnover(c, dt):
    if c not in tby.index: return 0
    a = tby[c]; dt = np.datetime64(dt)
    return int(((a < dt) & (a >= dt - np.timedelta64(3 * 365, "D"))).sum())


tm["turnover3"] = [turnover(c, d) for c, d in zip(tm.club_id, tm.match_date)]

# ---------------------------------------------------------------- label
sp_ = sp.set_index("spell_id")
nxt_mgr = tm.groupby(["club_id", "season"]).manager_id.shift(-1)
nxt_rel = tm.groupby(["club_id", "season"]).reliability.shift(-1)
tm["next_mgr"] = nxt_mgr; tm["next_rel"] = nxt_rel
caretaker = sp[(sp.games <= 10)].spell_id
# season start/end dates per club-season
first_season_match = tm.groupby(["club_id", "season"]).match_date.transform("min")
last_season_match = tm.groupby(["club_id", "season"]).match_date.transform("max")
is_last_of_spell = tm.spell_id.notna() & (tm.match_date == tm.spell_id.map(sp_.last_match))
# left for another job: manager's next spell anywhere starts within 45 days of this spell's last match
spn = sp.sort_values(["manager_id", "first_match"]).copy()
spn["next_start"] = spn.groupby("manager_id").first_match.shift(-1); spn["next_club"] = spn.groupby("manager_id").club_id.shift(-1)
poached = spn[(spn.next_start - spn.last_match).dt.days.between(-30, 45) & (spn.next_club != spn.club_id)].spell_id
tm["event"] = (is_last_of_spell & (tm.match_date < last_season_match) & tm.next_mgr.notna() & (tm.next_mgr != tm.manager_id)).astype(int)
tm["poached"] = tm.spell_id.isin(poached) & (tm.event == 1)

# ---------------------------------------------------------------- feature table
X = tm[rel & (tm.season >= FIRST) & (tm.season <= LAST) & (tm.k < tm.n_games) & ~tm.spell_id.isin(caretaker) & tm.own_e.notna() & tm.opp_e.notna()].copy()
X = X[X.next_rel.isin(REL) | (X.event == 0)]          # an event needs a reliably attributed next match
X = X[~X.poached]                                       # censor: left for another job
X["season_op"] = (X.cum_points - X.cum_xp) / (X.k + SHRINK_SEASON)
# split: points a club's goal difference usually brings, vs points beyond that ("luck" in close games)
X["gd_pts"] = GD_A * X.k + GD_B * X.cum_gd                  # expected points given goal difference
X["perf_op"] = (X.gd_pts - X.cum_xp) / (X.k + SHRINK_SEASON)
X["luck_op"] = (X.cum_points - X.gd_pts) / (X.k + SHRINK_SEASON)
X["l5_op"] = (X.l5_pts - X.l5_xp) / X.l5_n
X["l5_gd_pts"] = GD_A * X.l5_n + GD_B * X.l5_gd
X["l5_perf"] = (X.l5_gd_pts - X.l5_xp) / X.l5_n
X["l5_luck"] = (X.l5_pts - X.l5_gd_pts) / X.l5_n
X["pos_pct"] = (X.nteams - X.pos) / (X.nteams - 1)
X["exp_pct"] = (X.nteams - X.exp_rank) / (X.nteams - 1)
X["pos_gap"] = X.pos_pct - X.exp_pct
X["bottom3"] = (X.pos > X.nteams - 3).astype(int)
X["top_half"] = (X.pos_pct >= 0.5).astype(int)
X["stage"] = X.k / X.n_games
X["log_tenure"] = np.log1p(X.spell_k)
X["new_this_season"] = (X.spell_start_season == X.season).astype(int)
X["spell_rec"] = X.spell_op_cum / (X.spell_k + SHRINK_SPELL)
X["first_job"] = (X.prior_n == 0).astype(int)
X["turnover3"] = X.turnover3.clip(upper=5)
X["top_flight"] = (X.division_level == 1).astype(int)
X["exp_strength"] = X.own_e
X["early"] = (X.k <= 5).astype(int)

FEATS = ["season_op", "l5_op", "pos_pct", "pos_gap", "bottom3", "stage", "early", "log_tenure", "new_this_season",
         "spell_rec", "prior", "first_job", "turnover3", "top_flight", "exp_strength"]
print(f"rows {len(X):,}  events {X.event.sum():,}  ({X.event.mean():.4f} per match)  poached removed {tm.poached.sum():,}")
print(X.groupby(X.season).event.agg(["sum", "size"]).T.to_string())

tr = X[X.season < SPLIT]; te = X[X.season >= SPLIT]
mu = tr[FEATS].mean(); sd = tr[FEATS].std().replace(0, 1)
Z = lambda d: sm.add_constant((d[FEATS] - mu) / sd, has_constant="add")
fit = sm.Logit(tr.event, Z(tr)).fit(disp=0, cov_type="cluster", cov_kwds={"groups": tr.club_id})
print(fit.summary2().tables[1].round(3).to_string())

# baselines
base_rate = tr.event.mean()
pos_only = sm.Logit(tr.event, sm.add_constant(tr[["pos_pct", "bottom3"]])).fit(disp=0)
res_only = sm.Logit(tr.event, sm.add_constant(tr[["season_op", "l5_op"]])).fit(disp=0)
p_full = fit.predict(Z(te)); p_pos = pos_only.predict(sm.add_constant(te[["pos_pct", "bottom3"]])); p_res = res_only.predict(sm.add_constant(te[["season_op", "l5_op"]]))
V = []
for name, p in [("constant rate", np.full(len(te), base_rate)), ("league position only", p_pos), ("points vs expectation only", p_res), ("full model", p_full)]:
    V.append(dict(model=name, test_rows=len(te), test_events=int(te.event.sum()), auc=(roc_auc_score(te.event, p) if name != "constant rate" else 0.5),
                  log_loss=log_loss(te.event, p), brier=brier_score_loss(te.event, p)))
V = pd.DataFrame(V); print(V.round(4).to_string(index=False))
# top-10 "hot seat" per league matchday-date: share gone within the next 5 games
te = te.assign(p=p_full.values)
te["gone5"] = te.groupby("spell_id").event.transform(lambda s: s[::-1].rolling(HORIZON, min_periods=1).max()[::-1])
te["week"] = te.match_date.dt.to_period("W")
top = te.sort_values("p", ascending=False).groupby(["country", "division_level", "season", "week"]).head(3)
hit_top3 = float(top.gone5.mean()); base_gone5 = float(te.gone5.mean())
print(f"three highest-risk managers per league and week: {hit_top3:.3f} gone within 5 games, vs {base_gone5:.3f} for all")
# recall: where did the managers who left rank in their league after their last match? (test seasons)
te["lgw"] = te.country + ":" + te.division_level.astype(int).astype(str) + ":" + te.season.astype(str) + ":" + te.week.astype(str)
lw = te.sort_values("match_date").groupby(["lgw", "club_id"]).tail(1).copy()
lw["rank"] = lw.groupby("lgw").p.rank(ascending=False, method="first")
ev = lw[lw.event == 1]; b5 = ev[(ev.division_level == 1) & ev.country.isin(["England", "Spain", "Italy", "Germany", "France"])]
REC = pd.DataFrame([dict(scope=n, departures=len(e), top1=(e["rank"] <= 1).mean(), top3=(e["rank"] <= 3).mean(), top5=(e["rank"] <= 5).mean(),
                         median_rank=e["rank"].median()) for n, e in [("all test leagues", ev), ("big five top flights", b5)]])
print(REC.round(3).to_string(index=False))
# calibration by decile (test)
te["dec"] = pd.qcut(te.p, 10, labels=False, duplicates="drop")
cal = te.groupby("dec").agg(n=("event", "size"), predicted=("p", "mean"), observed=("event", "mean")).reset_index()
print(cal.round(4).to_string(index=False))

# ---------------------------------------------------------------- outcome bias: do clubs react to luck, and does luck last?
# total response to a point of performance vs a point of luck: results only (no position or record terms, which are built from
# points and so already carry the luck), plus the controls that are not results
OBF = ["perf_op", "luck_op", "l5_perf", "l5_luck", "stage", "early", "log_tenure", "new_this_season", "prior", "first_job", "turnover3", "top_flight", "exp_strength"]
ob = sm.Logit(X.event, sm.add_constant(X[OBF])).fit(disp=0, cov_type="cluster", cov_kwds={"groups": X.club_id})
cv = ob.cov_params()
def zdiff(a, b_): return (ob.params[a] - ob.params[b_]) / np.sqrt(cv.loc[a, a] + cv.loc[b_, b_] - 2 * cv.loc[a, b_])
z_diff, z_diff5 = zdiff("perf_op", "luck_op"), zdiff("l5_perf", "l5_luck")
print(ob.summary2().tables[1].loc[["perf_op", "luck_op", "l5_perf", "l5_luck"]].round(3).to_string())
# persistence: points vs expectation over the next 10 games (same manager kept) on the two parts
Y = tm[rel & (tm.season >= FIRST) & (tm.season <= LAST)].copy()
Y["fut_op"] = Y.groupby(["club_id", "season"]).op.transform(lambda s: s[::-1].shift(1).rolling(10, min_periods=10).mean()[::-1])
Y["fut_mgr_same"] = Y.groupby(["club_id", "season"]).manager_id.transform(lambda s: (s[::-1].shift(1).rolling(10, min_periods=10).apply(lambda v: float(np.all(v == v[0])), raw=True))[::-1])
Y = Y.merge(X[["match_id", "club_id", "perf_op", "luck_op"]], on=["match_id", "club_id"])
Y = Y[(Y.fut_mgr_same == 1) & Y.fut_op.notna() & (Y.k >= 10)]
pf = sm.OLS(Y.fut_op, sm.add_constant(Y[["perf_op", "luck_op"]])).fit(cov_type="cluster", cov_kwds={"groups": Y.club_id})
OB = pd.DataFrame([
    dict(part="season: goal-difference part (performance)", sack_log_odds_per_ppg=ob.params["perf_op"], se=ob.bse["perf_op"], future_ppg_per_ppg=pf.params["perf_op"], future_se=pf.bse["perf_op"]),
    dict(part="season: luck part (points beyond goal difference)", sack_log_odds_per_ppg=ob.params["luck_op"], se=ob.bse["luck_op"], future_ppg_per_ppg=pf.params["luck_op"], future_se=pf.bse["luck_op"]),
    dict(part="last 5: goal-difference part", sack_log_odds_per_ppg=ob.params["l5_perf"], se=ob.bse["l5_perf"]),
    dict(part="last 5: luck part", sack_log_odds_per_ppg=ob.params["l5_luck"], se=ob.bse["l5_luck"]),
])
print(OB.round(3).to_string(index=False)); print(f"perf - luck, sacking response: season z = {z_diff:.2f}, last 5 z = {z_diff5:.2f}; persistence rows {len(Y):,}")

# ---------------------------------------------------------------- deployable fit: same features and scaling, all seasons
live = sm.Logit(X.event, Z(X)).fit(disp=0)

# ---------------------------------------------------------------- save
json.dump(dict(features=FEATS, mean=mu.to_dict(), sd=sd.to_dict(), coef=fit.params.to_dict(), coef_live=live.params.to_dict(), shrink=dict(season=SHRINK_SEASON, spell=SHRINK_SPELL, prior=SHRINK_PRIOR),
               gd_to_points=dict(a=GD_A, b=GD_B), train=f"{FIRST}-{SPLIT - 1}", test=f"{SPLIT}-{LAST}", horizon=HORIZON,
               base_rate=float(base_rate), outcome_bias_coef=ob.params.to_dict(), z_perf_vs_luck=float(z_diff), z_perf_vs_luck_last5=float(z_diff5),
               note="per-match probability that the manager is gone before the club's next league match"), open("out/sack_model.json", "w"), indent=1)
V.assign(top3_gone_within5=[np.nan, np.nan, np.nan, hit_top3], all_gone_within5=base_gone5).to_csv("out/sack_validation.csv", index=False)
cal.to_csv("out/sack_calibration.csv", index=False)
REC.to_csv("out/sack_recall.csv", index=False)
OFFSETS.rename(columns={"season": "applies_to_season"}).to_csv("out/sack_league_offsets.csv", index=False)
OB.to_csv("out/sack_outcome_bias.csv", index=False)
X[["match_id", "club_id", "season", "match_date", "manager_id", "spell_id", "event"] + sorted(set(FEATS) | set(OBF))].to_parquet("out/sack_rows.parquet", index=False)
print("saved")
