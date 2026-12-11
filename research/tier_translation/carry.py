import numpy as np, pandas as pd, statsmodels.api as sm
tm = pd.read_parquet("tmr_x.parquet")
tm["op"] = tm.op - tm.groupby(["country","season","division_level"]).op.transform("mean")      # centre within league-season (draw-rate differences)
tm["opgd"] = tm.opgd - tm.groupby(["country","season","division_level"]).opgd.transform("mean")
rel = tm[tm.reliability.isin(["verified","high","medium"]) & tm.manager_id.notna()].copy()
sp = pd.read_csv("data/spells.csv.gz", parse_dates=["first_match","last_match"])
# attach team-matches to spells
rel = rel.merge(sp[["spell_id","club_id","manager_id","first_match","last_match"]], on=["club_id","manager_id"])
rel = rel[(rel.match_date >= rel.first_match) & (rel.match_date <= rel.last_match)]
rel["odd"] = rel.groupby("spell_id").cumcount() % 2
S = rel.groupby("spell_id").agg(manager_id=("manager_id","first"), club_id=("club_id","first"), country=("country","first"),
        tier=("division_level", lambda x: x.mode().iloc[0]), n=("op","size"), op=("op","mean"), opgd=("opgd","mean"),
        start=("match_date","min"), end=("match_date","max"), ppg=("points","mean"), xppg=("xpts","mean"))
oe = rel.groupby(["spell_id","odd"]).op.mean().unstack()
S = S.join(oe.rename(columns={0: "op_even", 1: "op_odd"}))
S = S.join(sp.set_index("spell_id")[["interim_inside_spell","joint_games"]])
S.to_csv("spells_op.csv")
# --- variance decomposition: how much of spell over-performance is signal? ---
sig2 = rel.op.var()                                 # per-match noise (approx)
big = S[S.n >= 20]
noise = (sig2 / big.n).mean(); tot = big.op.var()
tau2 = max(tot - noise, 1e-6)
k = sig2 / tau2
print(f"per-match sd {np.sqrt(sig2):.2f} pts | spread of spell over-performance (20+ games) sd {np.sqrt(tot):.3f} | of which true sd {np.sqrt(tau2):.3f} ppg | shrinkage k = {k:.0f} games")
print("split-half reliability (odd vs even games), spells 38+:", round(S[S.n >= 38][["op_even","op_odd"]].corr().iloc[0,1], 3))
S["op_shrunk"] = S.op * S.n / (S.n + k)
# --- consecutive spells of a manager at different clubs ---
S = S.sort_values(["manager_id","start"])
nxt = S.groupby("manager_id").shift(-1)
pairs = S.assign(**{f"B_{c}": nxt[c] for c in ["club_id","country","tier","n","op","opgd","start"]}).dropna(subset=["B_op"])
pairs = pairs[(pairs.club_id != pairs.B_club_id) & (pairs.n >= 10) & (pairs.B_n >= 10) & ~pairs.interim_inside_spell.astype(bool)]
pairs["gapdays"] = (pairs.B_start - pairs.end).dt.days
pairs = pairs[pairs.gapdays <= 4 * 365]
def move(r):
    if r.country != r.B_country and r.tier == 1 and r.B_tier == 1: return "top flight, other country"
    d = int(r.tier - r.B_tier)
    return {0: "same tier", 1: "up 1 tier", -1: "down 1 tier"}.get(d, "up 2+ tiers" if d >= 2 else "down 2+ tiers")
pairs["move"] = pairs.apply(move, axis=1)
pairs.to_csv("manager_moves.csv")
rows = []
for mv, g in list(pairs.groupby("move")) + [("ALL", pairs)]:
    if len(g) < 25: rows.append(dict(move=mv, n_moves=len(g))); continue
    X = sm.add_constant(g[["op_shrunk"]]); w = g.B_n
    f = sm.WLS(g.B_op, X, weights=w).fit(cov_type="HC1")
    X2 = sm.add_constant(g[["op"]]); f2 = sm.WLS(g.B_op, X2, weights=w).fit(cov_type="HC1")
    rows.append(dict(move=mv, n_moves=len(g), raw_slope=round(f2.params["op"], 3), carry_over=round(f.params["op_shrunk"], 3), se=round(f.bse["op_shrunk"], 3),
                     mean_op_before=round(np.average(g.op, weights=g.n), 3), mean_op_after=round(np.average(g.B_op, weights=g.B_n), 3)))
R = pd.DataFrame(rows); print(R.to_string(index=False)); R.to_csv("carry_over.csv", index=False)
