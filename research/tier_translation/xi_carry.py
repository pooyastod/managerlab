import numpy as np, pandas as pd, statsmodels.api as sm
from lib import spells, moves, slope, kfor
d = pd.read_parquet("xi_matches.parquet")
comp = ["total","budget","selection","coaching"]
S = {c: spells(d, c) for c in comp}
base = S["total"][["manager_id","club_id","country","tier","n","start","end","interim"]].copy()
for c in comp: base[c] = S[c].op
big = base[base.n >= 38]
print("spells 38+ games:", len(big))
print("spread of spell means (sd):", big[comp].std().round(3).to_dict())
cv = big[comp].cov(); print("share of var(total) explained by each part (cov with total / var total):", {c: round(cv.loc[c, "total"] / cv.loc["total","total"], 3) for c in comp[1:]})
# noise in coaching -> true sd
sd_c = d.coaching.std(); k_c, tau_c = kfor(S["coaching"], sd_c); print(f"coaching: true spread {tau_c:.3f} ppg, k = {k_c:.0f} games")
# within-spell persistence (odd/even games) for each part
rows = []
dd = d[d.reliability.isin(["verified","high","medium"]) & d.manager_id.notna()]
sp = pd.read_csv("data/spells.csv.gz", parse_dates=["first_match","last_match"])
r = dd.merge(sp[["spell_id","club_id","manager_id","first_match","last_match"]], on=["club_id","manager_id"])
r = r[(r.match_date >= r.first_match) & (r.match_date <= r.last_match)].sort_values(["spell_id","match_date"]); r["odd"] = r.groupby("spell_id").cumcount() % 2
oe = r.groupby(["spell_id","odd"])[comp].mean().unstack(); nn = r.groupby("spell_id").size(); oe = oe[nn.reindex(oe.index) >= 38]
split = {c: round(oe[c].corr().iloc[0, 1], 3) for c in comp}
print("split-half (odd vs even games) correlation:", split)
# carry-over to the next club, same tier (top flights 2012+), each part
out = []
for c in comp:
    Sc = S[c].copy()
    k = k_c if c in ("coaching","total") else 0.0           # budget / selection are measured with little noise: no shrinkage
    p = moves(Sc, k=k if k > 0 else 1e-9)
    p = p[p.move.isin(["same tier","top flight, other country"])]
    s_, se_ = slope(p); out.append(dict(part=c, moves=len(p), carry_over=round(s_, 3), se=round(se_, 3), split_half=split[c]))
R = pd.DataFrame(out); print(R.to_string(index=False)); R.to_csv("xi_carry.csv", index=False)
big.to_csv("xi_spells.csv")
# recruitment: change in squad value relative to the league per season in charge
V = pd.read_csv("squad_values.csv"); E2 = pd.read_csv("team_season_expect_squad.csv")[["club_id","season","lv_rel"]]
sp2 = sp[~sp.interim_inside_spell.astype(bool)].copy(); sp2["s0"] = np.where(sp2.first_match.dt.month >= 7, sp2.first_match.dt.year + 1, sp2.first_match.dt.year)
sp2["s1"] = np.where(sp2.last_match.dt.month >= 7, sp2.last_match.dt.year, sp2.last_match.dt.year - 1)   # last season whose 1 Aug fell inside the spell
lv = E2.set_index(["club_id","season"]).lv_rel
sp2["lv0"] = lv.reindex(pd.MultiIndex.from_arrays([sp2.club_id, sp2.s0 - 1])).values     # squad just before his first full pre-season
sp2["lv1"] = lv.reindex(pd.MultiIndex.from_arrays([sp2.club_id, sp2.s1 + 1])).values      # squad at the first pre-season after he left
sp2["years"] = sp2.s1 + 2 - sp2.s0
g = sp2.dropna(subset=["lv0","lv1"]); g = g[g.years >= 2].copy(); g["growth"] = (g.lv1 - g.lv0) / g.years
print("spells with squad value before and after:", len(g), "| sd of growth per year", round(g.growth.std(), 3))
g = g.sort_values(["manager_id","first_match"]); nx = g.groupby("manager_id").shift(-1)
pp = g.assign(B=nx.growth, Bclub=nx.club_id).dropna(subset=["B"]); pp = pp[pp.Bclub != pp.club_id]
f = sm.OLS(pp.B, sm.add_constant(pp.growth)).fit(cov_type="HC1")
print(f"squad-value growth carry-over to next club: {f.params.growth:.3f} (se {f.bse.growth:.3f}), n={len(pp)}")
# does growth predict over-performance beyond squad value at the next club? (development/recruitment as a portable skill)
