"""C. Record at similar clubs: a manager's points above expectation, weighting each past match by how similar that club was to the hiring club
(the club's strength against its league, and the league's level against the Premier League, both goals per game on the one rating scale).
    sim_record = sum(w * op) / (sum(w) + 46),  w = exp(-0.5 * ((d_club / h_club)^2 + (d_league / h_league)^2))
Widths are chosen on the earliest training hires only; the test asks whether it predicts first-19-game results on later hires beyond the
overall record (and beyond the simulator). Writes similar_record_hires.csv, out/similar_record_validation.csv, out/similar_record.json."""
import json, itertools, numpy as np, pandas as pd, statsmodels.api as sm, warnings; warnings.filterwarnings("ignore")
K = 46
r = pd.read_csv("ratings_full.csv")
lg = r.groupby(["country", "tier", "season"]).s.mean().rename("lg_mean").reset_index()
epl = lg[(lg.country == "England") & (lg.tier == 1)].set_index("season").lg_mean
lg["lg_rel"] = lg.lg_mean - lg.season.map(epl)
r = r.merge(lg, on=["country", "tier", "season"]); r["club_rel"] = r.s - r.lg_mean
CR = r.set_index(["club_id", "season"])[["club_rel", "lg_rel"]]
M = pd.read_csv("out/asof_manager_matches.csv.gz", parse_dates=["match_date"])
M = M.join(CR, on=["club_id", "season"]).dropna(subset=["club_rel", "lg_rel"])
H = pd.read_csv("simulator_data.csv", parse_dates=["start"])
LGR = lg.set_index(["country", "tier", "season"]).lg_rel
H["t_club"] = H.strong_team; H["t_lg"] = [LGR.get((c, t, y), np.nan) for c, t, y in zip(H.country, H.tier, H.season)]
H = H.dropna(subset=["t_lg"])
byman = {m: g for m, g in M.groupby("manager_id")}

def sim_features(hires, hc, hl):
    """similar-club record and effective games for each hire, from matches before the hire date"""
    out = np.full(len(hires), 0.0); eff = np.zeros(len(hires))
    for i, h in enumerate(hires.itertuples()):
        g = byman.get(h.manager_id)
        if g is None: continue
        g = g[g.match_date < h.start]
        if g.empty: continue
        w = np.exp(-0.5 * (((g.club_rel.values - h.t_club) / hc) ** 2 + ((g.lg_rel.values - h.t_lg) / hl) ** 2))
        out[i] = (w * g.op.values).sum() / (w.sum() + K); eff[i] = w.sum()
    return out, eff

SIT = ["mid_season", "bottom", "top", "pre_form", "strong_team", "lower_tier"]
BASE = SIT + ["prior", "exp_games", "first_job", "step_up", "age_c", "level_gap", "years_out_c", "same_country", "prev_club_here",
              "prior x mid_season", "prior x bottom", "prior x strong_team", "prior x lower_tier", "exp x bottom", "exp x strong_team",
              "first_job x mid_season", "age x bottom", "step_up x strong_team", "step_up x lower_tier", "level_gap x strong_team"]
def wls(d, y, cols): return sm.WLS(d[y], sm.add_constant(d[cols]), weights=d.n19).fit()
def wr2(y, p, w): return 1 - np.average((y - p) ** 2, weights=w) / np.average((y - np.average(y, weights=w)) ** 2, weights=w)

GRID_C = [0.15, 0.3, 0.5, 1.0]; GRID_L = [0.3, 0.6, 1.2, 99.0]
rows = []
for split, cut, scope in (("all tiers: train 1996-2016, test 2016-2026", "2016-07-01", None), ("top flights: train 2012-2019, test 2019-2026", "2019-07-01", "top")):
    d = H[(H.tier == 1) & (H.start >= "2012-07-01")] if scope else H
    tr, te = d[d.start < cut].copy(), d[d.start >= cut].copy()
    # choose widths on the training years only: fit on the first 70%, score on the last 30%
    inner = tr.start.rank(pct=True) > 0.7; best = None
    for hc, hl in itertools.product(GRID_C, GRID_L):
        f, _ = sim_features(tr, hc, hl); tr["sim"] = f; tr["sim_gap"] = tr.sim - tr.prior
        m = wls(tr[~inner], "y19", BASE + ["sim_gap"]); sc = wr2(tr[inner].y19, m.predict(sm.add_constant(tr[inner][BASE + ["sim_gap"]], has_constant="add")), tr[inner].n19)
        if best is None or sc > best[0]: best = (sc, hc, hl)
    _, hc, hl = best
    for dd in (tr, te):
        f, e = sim_features(dd, hc, hl); dd["sim"] = f; dd["sim_eff"] = e; dd["sim_gap"] = dd.sim - dd.prior
    for y in ("y19", "y19_sq", "y19_odds"):
        a, b = tr[tr[y].notna()], te[te[y].notna()]
        if len(a) < 200 or len(b) < 200: continue
        m0 = wls(a, y, BASE); m1 = wls(a, y, BASE + ["sim_gap"])
        p0 = m0.predict(sm.add_constant(b[BASE], has_constant="add")); p1 = m1.predict(sm.add_constant(b[BASE + ["sim_gap"]], has_constant="add"))
        # direct out-of-sample check: does the trained sim_gap term predict the outcome on later hires? (slope of y on the term's contribution)
        contrib = m1.params["sim_gap"] * b.sim_gap
        g = sm.WLS(b[y] - p0, sm.add_constant(contrib), weights=b.n19).fit(cov_type="cluster", cov_kwds={"groups": b.manager_id})
        rows.append(dict(split=split, outcome=y, h_club=hc, h_league=hl, n_train=len(a), n_test=len(b), coef_train=m1.params["sim_gap"], p_train=m1.pvalues["sim_gap"],
                         r2_without=wr2(b[y], p0, b.n19), r2_with=wr2(b[y], p1, b.n19), oos_slope=g.params.iloc[1], oos_lo=g.conf_int().iloc[1, 0], oos_hi=g.conf_int().iloc[1, 1],
                         sd_sim_gap=float(b.sim_gap.std()), corr_sim_prior=float(np.corrcoef(b.sim, b.prior)[0, 1])))
R = pd.DataFrame(rows); R.to_csv("out/similar_record_validation.csv", index=False)
pd.set_option("display.width", 250); print(R.round(4).to_string(index=False))
# final widths: the all-tiers split's choice; full-sample coefficient for the app
hc, hl = float(R.iloc[0].h_club), float(R.iloc[0].h_league)
f, e = sim_features(H, hc, hl); H["sim"] = f; H["sim_eff"] = e; H["sim_gap"] = H.sim - H.prior
fm = sm.WLS(H.y19, sm.add_constant(H[BASE + ["sim_gap"]]), weights=H.n19).fit(cov_type="cluster", cov_kwds={"groups": H.manager_id})
print("full sample sim_gap:", round(fm.params["sim_gap"], 4), "se", round(fm.bse["sim_gap"], 4), "p", round(fm.pvalues["sim_gap"], 4))
json.dump(dict(h_club=hc, h_league=hl, k=K, coef_full=float(fm.params["sim_gap"]), se_full=float(fm.bse["sim_gap"]), p_full=float(fm.pvalues["sim_gap"])), open("out/similar_record.json", "w"), indent=1)
H[["spell_id", "sim", "sim_eff", "sim_gap"]].to_csv("similar_record_hires.csv", index=False)
