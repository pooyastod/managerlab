"""Shared helpers for the follow-up analyses (spell over-performance, moves, carry-over regressions)."""
import numpy as np, pandas as pd, statsmodels.api as sm
K = 46
def load_tm():
    tm = pd.read_parquet("tmr_x.parquet")
    o = pd.read_csv("data/odds.csv.gz")
    tm = tm.merge(o[["match_id","p_home","p_draw","p_away"]], on="match_id", how="left")
    pw = np.where(tm.home, tm.p_home, tm.p_away); s = tm.p_home + tm.p_draw + tm.p_away
    tm["xpts_odds"] = (3 * pw + tm.p_draw) / s
    tm["op_odds"] = tm.points - tm.xpts_odds
    for c in ("op", "opgd", "op_odds"):
        tm[c] = tm[c] - tm.groupby(["country","season","division_level"])[c].transform("mean")
    return tm
def spells(tm, col="op", min_rows=1):
    rel = tm[tm.reliability.isin(["verified","high","medium"]) & tm.manager_id.notna() & tm[col].notna()]
    sp = pd.read_csv("data/spells.csv.gz", parse_dates=["first_match","last_match"])
    rel = rel.merge(sp[["spell_id","club_id","manager_id","first_match","last_match","interim_inside_spell"]], on=["club_id","manager_id"])
    rel = rel[(rel.match_date >= rel.first_match) & (rel.match_date <= rel.last_match)]
    S = rel.groupby("spell_id").agg(manager_id=("manager_id","first"), club_id=("club_id","first"), country=("country","first"),
            tier=("division_level", lambda x: x.mode().iloc[0]), n=(col,"size"), op=(col,"mean"), start=("match_date","min"), end=("match_date","max"),
            interim=("interim_inside_spell","first"))
    return S[S.n >= min_rows]
def moves(S, k=K, max_gap_years=4):
    S = S.sort_values(["manager_id","start"]); nx = S.groupby("manager_id").shift(-1)
    p = S.assign(**{f"B_{c}": nx[c] for c in ["club_id","country","tier","n","op","start"]}).dropna(subset=["B_op"])
    p = p[(p.club_id != p.B_club_id) & (p.n >= 10) & (p.B_n >= 10) & ~p.interim.astype(bool)]
    p = p[(p.B_start - p.end).dt.days <= max_gap_years * 365]
    def mv(r):
        if r.country != r.B_country and r.tier == 1 and r.B_tier == 1: return "top flight, other country"
        d = int(r.tier - r.B_tier); return {0: "same tier", 1: "up 1 tier", -1: "down 1 tier"}.get(d, "up 2+ tiers" if d >= 2 else "down 2+ tiers")
    p["move"] = p.apply(mv, axis=1); p["x"] = p.op * p.n / (p.n + k)
    return p
def slope(g, x="x", y="B_op", w="B_n"):
    f = sm.WLS(g[y], sm.add_constant(g[[x]]), weights=g[w]).fit(cov_type="HC1"); return f.params[x], f.bse[x]
def interaction(p):
    p = p[p.move.isin(["same tier","up 1 tier","down 1 tier","up 2+ tiers","down 2+ tiers"])].copy()
    p["change"] = (p.move != "same tier").astype(int); p["xc"] = p.x * p.change
    f = sm.WLS(p.B_op, sm.add_constant(p[["x","change","xc"]]), weights=p.B_n).fit(cov_type="HC1")
    return f.params.x, f.bse.x, f.params.x + f.params.xc, np.sqrt(f.cov_params().loc["x","x"] + f.cov_params().loc["xc","xc"] + 2 * f.cov_params().loc["x","xc"]), f.pvalues.xc
def kfor(S, tm_col_sd):
    big = S[S.n >= 20]; noise = (tm_col_sd ** 2 / big.n).mean(); tau2 = max(big.op.var() - noise, 1e-6)
    return tm_col_sd ** 2 / tau2, np.sqrt(tau2)
