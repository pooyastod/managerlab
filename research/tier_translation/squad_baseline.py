import numpy as np, pandas as pd, statsmodels.api as sm
from scipy.special import expit
from lib import *
E_ = pd.read_csv("team_season_expect.csv"); V = pd.read_csv("squad_values.csv")
x = E_[(E_.tier == 1) & (E_.season >= 2012)].merge(V, on=["club_id","season"], how="left")
print("top-flight team-seasons 2012+:", len(x), "with squad value:", x.value.notna().sum())
x = x.dropna(subset=["value"]).copy()
x["lv"] = np.log(x.value); x["lv_rel"] = x.lv - x.groupby(["country","season"]).lv.transform("mean")
x["resid"] = x.s - x.s_exp
x["d_s"] = x.s - x.groupby(["country","season"]).s.transform("mean"); x["d_exp"] = x.s_exp - x.groupby(["country","season"]).s_exp.transform("mean")
f0 = sm.OLS(x.d_s, sm.add_constant(x[["d_exp"]])).fit(); f1 = sm.OLS(x.d_s, sm.add_constant(x[["d_exp","lv_rel"]])).fit(); f2 = sm.OLS(x.d_s, sm.add_constant(x[["lv_rel"]])).fit()
print(f"within-league R2: last-season only {f0.rsquared:.3f} | squad value only {f2.rsquared:.3f} | both {f1.rsquared:.3f}; coef lv_rel {f1.params.lv_rel:.3f} (a doubling of squad value = {f1.params.lv_rel*np.log(2):.2f} goals/game)")
x["s_exp2"] = x.groupby(["country","season"]).s.transform("mean") + f1.predict(sm.add_constant(x[["d_exp","lv_rel"]]))
# NOTE: league-season mean of s is fine to use: it is the league's level, not the club's own result
x[["club_id","season","s_exp2","value","lv_rel"]].to_csv("team_season_expect_squad.csv", index=False)
# recompute team-match over-performance for those team-seasons
tm = load_tm()
ol = pd.read_csv("ologit.csv", index_col=0).iloc[:, 0]; ha = pd.read_csv("ha.csv", index_col=0).iloc[:, 0]; ts = pd.read_csv("ratings_full.csv")
e2 = x.set_index(["club_id","season"]).s_exp2; sf = ts.set_index(["club_id","season"]).s
own = e2.reindex(pd.MultiIndex.from_arrays([tm.club_id, tm.season])).values; opp = sf.reindex(pd.MultiIndex.from_arrays([tm.opponent_id, tm.season])).values
h = ha.reindex("L:" + tm.country).values
mu_home = np.where(tm.home, h + own - opp, h + opp - own)
pa = expit(ol.c1 - ol.b * mu_home); pad = expit(ol.c2 - ol.b * mu_home)
tm["xpts_sq"] = np.where(tm.home, 3 * (1 - pad), 3 * pa) + (pad - pa)
tm["op_sq"] = tm.points - tm.xpts_sq
tm["op_sq"] = tm.op_sq - tm.groupby(["country","season","division_level"]).op_sq.transform("mean")
sub = tm[tm.op_sq.notna()]
rows = []
for col in ["op", "op_sq"]:
    S = spells(sub, col); sd = sub[sub.reliability.isin(["verified","high","medium"])][col].std(); k, tau = kfor(S, sd); p = moves(S, k=k)
    r = dict(baseline={"op":"last season only","op_sq":"last season + squad value"}[col], spells=len(S), true_sd=round(tau, 3), k=round(k))
    for mvn in ["same tier","top flight, other country"]:
        g = p[p.move == mvn]; s_, se_ = slope(g); r[mvn] = f"{s_:.2f} (se {se_:.2f}, n={len(g)})"
    rows.append(r)
    if col == "op_sq": Ssq = S
    else: Sop = S
print(pd.DataFrame(rows).to_string(index=False))
mg = pd.read_csv("data/managers.csv.gz").set_index("manager_id").canonical_name; cl = pd.read_csv("data/clubs.csv.gz").set_index("club_id").canonical_name
J = Sop[["manager_id","club_id","n","op"]].join(Ssq[["op"]].rename(columns={"op":"op_sq"}), how="inner")
J = J[J.n >= 60]; J["shr"] = J.op * J.n / (J.n + 46); J["shr_sq"] = J.op_sq * J.n / (J.n + 46)
J["manager"] = J.manager_id.map(mg); J["club"] = J.club_id.map(cl)
print("corr of spell ratings (60+ games), with vs without squad value:", round(J[["shr","shr_sq"]].corr().iloc[0,1], 3))
print(J.sort_values("shr_sq", ascending=False)[["manager","club","n","shr","shr_sq"]].head(12).round(2).to_string(index=False))
J["change"] = J.shr_sq - J.shr
print("biggest drops once budget is known:"); print(J.sort_values("change")[["manager","club","n","shr","shr_sq"]].head(8).round(2).to_string(index=False))
tm[["match_id","club_id","op_sq","xpts_sq"]].dropna().to_parquet("tm_squad.parquet")
