"""Hire-level dataset for the manager-team fit model."""
import numpy as np, pandas as pd
from lib import load_tm, K
tm = load_tm().sort_values(["club_id","season","match_date","match_id"])
sq = pd.read_parquet("tm_squad.parquet"); tm = tm.merge(sq[["match_id","club_id","op_sq"]], on=["match_id","club_id"], how="left")
sp = pd.read_csv("data/spells.csv.gz", parse_dates=["first_match","last_match"])
mg = pd.read_csv("data/managers.csv.gz", parse_dates=["date_of_birth"]).set_index("manager_id")
# league table position (ppg rank) of every club before each match date
L = tm[["club_id","season","country","division_level","match_date","points","goals_for","goals_against"]].copy()
L["gp"] = L.groupby(["club_id","season"]).cumcount(); L["cum_pts"] = L.groupby(["club_id","season"]).points.cumsum() - L.points
L["cum_gd"] = (L.groupby(["club_id","season"]).goals_for.cumsum() - L.goals_for) - (L.groupby(["club_id","season"]).goals_against.cumsum() - L.goals_against)
# reliable rows within spells
rel = tm[tm.reliability.isin(["verified","high","medium"]) & tm.manager_id.notna()]
r = rel.merge(sp[["spell_id","club_id","manager_id","first_match","last_match","interim_inside_spell","start_uncertain"]], on=["club_id","manager_id"])
r = r[(r.match_date >= r.first_match) & (r.match_date <= r.last_match)].sort_values(["spell_id","match_date"])
r["g"] = r.groupby("spell_id").cumcount()
S = r.groupby("spell_id").agg(manager_id=("manager_id","first"), club_id=("club_id","first"), country=("country","first"), tier=("division_level","first"),
        season=("season","first"), start=("match_date","first"), n=("op","size"), op_all=("op","mean"), interim=("interim_inside_spell","first"), start_uncertain=("start_uncertain","first"))
first = r[r.g < 19].groupby("spell_id").agg(y19=("op","mean"), n19=("op","size"), y19_sq=("op_sq","mean"), y19_odds=("op_odds","mean"))
S = S.join(first)
# --- manager history before the hire (any spell that ended before this one started) ---
S = S.sort_values(["manager_id","start"])
S["w"] = S.n; S["wop"] = S.op_all * S.n; S["top_games"] = np.where(S.tier == 1, S.n, 0)
for c in ["w","wop","top_games"]: S["prev_" + c] = S.groupby("manager_id")[c].cumsum() - S[c]
S["prev_jobs"] = S.groupby("manager_id").cumcount()
S["prior_x"] = np.where(S.prev_w > 0, S.prev_wop / S.prev_w.replace(0, np.nan), 0) * S.prev_w / (S.prev_w + K)
# same-tier history
def same_tier_prior(g):
    out = []
    for i in range(len(g)):
        h = g.iloc[:i]; h = h[h.tier == g.tier.iloc[i]]
        nn = h.n.sum(); out.append(0.0 if nn == 0 else (h.op_all * h.n).sum() / nn * nn / (nn + K))
    return pd.Series(out, index=g.index)
S["prior_x_same_tier"] = S.groupby("manager_id", group_keys=False).apply(same_tier_prior)
S["prev_tier_best"] = S.groupby("manager_id").tier.transform(lambda t: t.shift().cummin())
S["age"] = (S.start - S.manager_id.map(mg.date_of_birth)).dt.days / 365.25
# internal promotion: previous spell at the same club was an interim/stand-in and ended right before
prev = S.groupby("club_id", group_keys=False).apply(lambda g: g.sort_values("start").shift())
S = S.sort_values(["manager_id","start"])
# --- situation at hire ---
pos = L.set_index(["club_id","match_date"])
S["gp_at_hire"] = [pos.gp.get((c, d), np.nan) if not isinstance(pos.gp.get((c, d), np.nan), pd.Series) else pos.gp.get((c, d)).iloc[0] for c, d in zip(S.club_id, S.start)]
def table_rank(row):
    lg = L[(L.country == row.country) & (L.season == row.season) & (L.division_level == row.tier) & (L.match_date < row.start)]
    if lg.empty: return np.nan, np.nan
    last = lg.sort_values("match_date").groupby("club_id").tail(1)
    last = last.assign(ppg=(last.cum_pts + last.points) / (last.gp + 1), gd=last.cum_gd + last.goals_for - last.goals_against)
    last = last.sort_values(["ppg","gd"], ascending=False).reset_index(drop=True)
    k = last.index[last.club_id == row.club_id]
    return (np.nan, np.nan) if len(k) == 0 else ((k[0]) / max(len(last) - 1, 1), last.ppg.iloc[k[0]])
mid = S.gp_at_hire >= 5
res = [table_rank(row) if m else (np.nan, np.nan) for row, m in zip(S.itertuples(), mid)]
S["table_pct"] = [a for a, b in res]; S["ppg_at_hire"] = [b for a, b in res]   # table_pct: 0 = top, 1 = bottom
# pre-hire form vs expectation (club's last 8 league games before the hire)
tmc = tm.set_index("club_id")
def pre_form(c, d):
    g = tm[(tm.club_id == c) & (tm.match_date < d)].tail(8)
    return g.op.mean() if len(g) == 8 else np.nan
S["pre_form"] = [pre_form(c, d) for c, d in zip(S.club_id, S.start)]
E_ = pd.read_csv("team_season_expect.csv").set_index(["club_id","season"])
S["s_exp"] = E_.s_exp.reindex(pd.MultiIndex.from_arrays([S.club_id, S.season])).values
S["s_exp_rel"] = S.s_exp - pd.Series(E_.reset_index().groupby(["country","tier","season"]).s_exp.transform("mean").values, index=E_.index).reindex(pd.MultiIndex.from_arrays([S.club_id, S.season])).values
S["mid_season"] = mid.astype(int)
S.to_csv("hires.csv")
print(len(S), "spells;", int((S.n19 >= 10).sum()), "with 10+ games;", int(S.mid_season.sum()), "mid-season")
print(S[["prior_x","prior_x_same_tier","prev_w","age","table_pct","pre_form","s_exp_rel"]].describe().round(3).to_string())
