"""Hiring simulator: predicted first-19-game over-performance of a candidate manager at a club, and a check that the ranking works.
Candidate features use only spells that ended before the hire date. The ranking among candidates for one club depends only on the
manager terms (main effects plus interactions with the club's situation), so validation checks that 'manager part' out of sample."""
import json, numpy as np, pandas as pd, statsmodels.api as sm, warnings; warnings.filterwarnings("ignore")
H = pd.read_csv("hires_model.csv", parse_dates=["start"])
sp = pd.read_csv("spells_op.csv", parse_dates=["start", "end"]); sp = sp[~sp.interim_inside_spell.astype(bool)]
xi = pd.read_csv("xi_spells.csv", parse_dates=["start", "end"]); xi = xi[~xi.interim.astype(bool)]
rat = pd.read_csv("ratings_full.csv"); lvl = rat.groupby(["country", "tier", "season"]).s.mean()
def season_of(d): return d.year if d.month >= 7 else d.year - 1
K_C = 68; K = 46
rows = []
for h in H.itertuples():
    p = sp[(sp.manager_id == h.manager_id) & (sp.end < h.start)].sort_values("end")
    here = lvl.get((h.country, h.tier, h.season), np.nan)
    r = dict(spell_id=h.spell_id)
    if len(p):
        last = p.iloc[-1]; ls = season_of(last.end)
        lv = lvl.get((last.country, last.tier, ls), lvl.get((last.country, last.tier, ls - 1), np.nan))
        r["level_gap"] = lv - here                                      # >0: his last league was stronger than this one
        r["years_out"] = (h.start - last.end).days / 365.25
        r["same_country"] = int((p.country == h.country).any())
        r["prev_club_here"] = int((p.club_id == h.club_id).any())     # comes back to a former club
    c = xi[(xi.manager_id == h.manager_id) & (xi.end < h.start)]
    if len(c):
        n = c.n.sum()
        r["budget_p"] = float((c.n * c.budget).sum() / (n + K)); r["selection_p"] = float((c.n * c.selection).sum() / (n + K))
        r["coaching_p"] = float((c.n * c.coaching).sum() / (n + K_C)); r["comp_games"] = int(n)
    rows.append(r)
F = pd.DataFrame(rows)
D = H.merge(F, on="spell_id", how="left")
D["has_prev"] = D.level_gap.notna().astype(int)
D["level_gap"] = D.level_gap.fillna(0); D["years_out_c"] = D.years_out.fillna(0).clip(upper=5); D["same_country"] = D.same_country.fillna(0); D["prev_club_here"] = D.prev_club_here.fillna(0)
D["has_comp"] = D.budget_p.notna().astype(int)
for c in ("budget_p", "selection_p", "coaching_p"): D[c] = D[c].fillna(0)
SIT = ["mid_season", "bottom", "top", "pre_form", "strong_team", "lower_tier"]
MGR = ["prior", "exp_games", "first_job", "step_up", "age_c"]
MGR_NEW = ["level_gap", "years_out_c", "same_country", "prev_club_here"]
INT = {"prior x mid_season": ("prior", "mid_season"), "prior x bottom": ("prior", "bottom"), "prior x strong_team": ("prior", "strong_team"),
       "prior x lower_tier": ("prior", "lower_tier"), "exp x bottom": ("exp_games", "bottom"), "exp x strong_team": ("exp_games", "strong_team"),
       "first_job x mid_season": ("first_job", "mid_season"), "age x bottom": ("age_c", "bottom"), "step_up x strong_team": ("step_up", "strong_team"),
       "step_up x lower_tier": ("step_up", "lower_tier"), "level_gap x strong_team": ("level_gap", "strong_team")}
for k, (a, b) in INT.items(): D[k] = D[a] * D[b]
COMP = ["budget_p", "selection_p", "coaching_p", "has_comp"]
def manager_cols(cols): return [c for c in cols if c not in SIT]
LOWER = ["lower_tier", "prior x lower_tier", "step_up x lower_tier"]
def cols_for(target, cols): return [c for c in cols if c not in LOWER] if target == "y19_sq" else cols     # squad-value outcome exists for top flights only
def rows_for(target, d): return d[(d.tier == 1) & d[target].notna()] if target == "y19_sq" else d[d[target].notna()]
def wr2(y, p, w): return 1 - np.average((y - p) ** 2, weights=w) / np.average((y - np.average(y, weights=w)) ** 2, weights=w)

def fit(d, y, cols): return sm.WLS(d[y], sm.add_constant(d[cols]), weights=d.n19).fit()
def parts(f, d, cols):
    """situation part (manager features at a neutral candidate: zero prior, average experience) and manager part = the rest"""
    X = sm.add_constant(d[cols], has_constant="add"); full = f.predict(X)
    Xn = X.copy()
    for c in manager_cols(cols): Xn[c] = 0.0
    return full, f.predict(Xn), full - f.predict(Xn)
SPECS = {"record only": SIT + ["prior"],
         "fit model (current app)": SIT + MGR + ["prior x mid_season", "prior x bottom", "prior x strong_team", "prior x lower_tier", "exp x bottom", "exp x strong_team",
                                                  "first_job x mid_season", "age x bottom", "step_up x strong_team", "step_up x lower_tier"],
         "fit + career path": SIT + MGR + MGR_NEW + list(INT)}
out = []; deciles = []
for split, (tr, te) in {"1996-2016 / 2016-2026, all tiers": (D[D.start < "2016-07-01"], D[D.start >= "2016-07-01"]),
                        "2012-2019 / 2019-2026, top flights with components": (D[(D.tier == 1) & (D.start >= "2012-07-01") & (D.start < "2019-07-01")], D[(D.tier == 1) & (D.start >= "2019-07-01")])}.items():
    specs = dict(SPECS)
    if "components" in split: specs["fit + career path + components"] = SPECS["fit + career path"] + COMP
    for target in ("y19", "y19_sq"):                 # trained against the rating expectation, or against the squad-value expectation
      for name, cols in specs.items():
        a_ = rows_for(target, tr); cols = cols_for(target, cols)
        f = fit(a_, target, cols)
        full, sit, mp = parts(f, te, cols)
        for y in ("y19", "y19_sq", "y19_odds"):
            t = te[te[y].notna()]; m = te[y].notna().values
            # calibration: y on the situation part and the manager part; slope on the manager part 1 = right size, 0 = no information
            X = sm.add_constant(pd.DataFrame({"sit": sit[m].values, "mgr": mp[m].values}))
            g = sm.WLS(t[y].values, X, weights=t.n19.values).fit(cov_type="cluster", cov_kwds={"groups": t.manager_id.values})
            sd_mgr = float(np.sqrt(np.cov(mp[m], aweights=t.n19)))
            q = pd.qcut(mp[m].rank(method="first"), 5, labels=False)
            res = t[y].values - sit[m].values
            gq = pd.DataFrame({"q": q.values, "res": res, "w": t.n19.values, "mp": mp[m].values}).groupby("q").apply(lambda x: pd.Series({"realised": np.average(x.res, weights=x.w), "predicted": np.average(x.mp, weights=x.w), "n": len(x)}), include_groups=False)
            out.append(dict(split=split, trained_on=target, model=name, outcome=y, n_train=len(a_), n_test=len(t), test_r2=wr2(t[y], full[m], t.n19) if y == target else np.nan,
                            mgr_slope=g.params["mgr"], mgr_lo=g.conf_int().loc["mgr", 0], mgr_hi=g.conf_int().loc["mgr", 1], mgr_p=g.pvalues["mgr"], sd_manager_part=sd_mgr,
                            top_minus_bottom_fifth=gq.realised.iloc[-1] - gq.realised.iloc[0]))   # realised outcome minus situation part, top vs bottom fifth of candidates
            if name == "fit + career path":
                deciles.append(gq.assign(split=split, trained_on=target, model=name, outcome=y).reset_index())
R = pd.DataFrame(out); R.to_csv("out/simulator_validation.csv", index=False); pd.concat(deciles).to_csv("out/simulator_fifths.csv", index=False)
pd.set_option("display.width", 250)
print(R.round(3).to_string(index=False))
print(pd.concat(deciles).round(3).to_string(index=False))

# final models for the app (fit + career path), on all hires, manager-clustered SEs; residual spread for prediction intervals
cols = SPECS["fit + career path"]; MODELS = {}
for target in ("y19", "y19_sq"):
    d = rows_for(target, D); c_ = cols_for(target, cols)
    ff = sm.WLS(d[target], sm.add_constant(d[c_]), weights=d.n19).fit(cov_type="cluster", cov_kwds={"groups": d.manager_id})
    res = d[target] - ff.predict(sm.add_constant(d[c_])); d19 = d[d.n19 >= 19]; r19 = res[d.n19 >= 19]
    rsd = float(np.sqrt(np.average(r19 ** 2, weights=d19.n19)))
    MODELS[target] = dict(cols=c_, coef={k: float(v) for k, v in ff.params.items()}, se={k: float(v) for k, v in ff.bse.items()}, n=int(len(d)), resid_sd_19=rsd,
                          tau_hire=float(np.sqrt(max(rsd ** 2 - 1.21 ** 2 / 19, 0))))
    print(target); print(pd.DataFrame({"coef": ff.params, "se": ff.bse, "p": ff.pvalues}).round(3).to_string()); print("residual sd of a 19-game average:", round(rsd, 3))
V = R[R.model == "fit + career path"]
def slope(split_start, trained, outcome): return float(V[V.split.str.startswith(split_start) & (V.trained_on == trained) & (V.outcome == outcome)].mgr_slope.iloc[0])
# out-of-sample slope on the manager part = how much to shrink the model's differences between candidates (capped at 1)
CAL = {"y19": {"top_flight": min(1.0, slope("2012", "y19", "y19")), "lower_tiers": min(1.0, slope("1996", "y19", "y19"))},
       "y19_sq": {"top_flight": min(1.0, slope("2012", "y19_sq", "y19_sq"))}}
VAL = {f"{t}->{o}": dict(slope=slope("2012", t, o), top_minus_bottom_fifth=float(V[V.split.str.startswith("2012") & (V.trained_on == t) & (V.outcome == o)].top_minus_bottom_fifth.iloc[0])) for t in ("y19", "y19_sq") for o in ("y19", "y19_sq", "y19_odds")}
print("calibration:", CAL)
qg = D[D.has_prev == 1].level_gap.quantile([0.05, 0.95])
CLIP = {"level_gap": [round(float(qg.iloc[0]), 2), round(float(qg.iloc[1]), 2)], "years_out_c": [0, 5]}    # keep candidates inside the range most hires came from
json.dump(dict(models=MODELS, calibration=CAL, clip=CLIP, validation_top_flights=VAL, cols=cols, sit=SIT, manager_cols=manager_cols(cols), interactions={k: list(v) for k, v in INT.items()}, sigma_match=1.21,
               note="points per game above expectation over a new manager's first 19 games; y19 = vs pre-season rating, y19_sq = vs squad-value expectation"),
          open("out/simulator_model.json", "w"), indent=1)
D.to_csv("simulator_data.csv", index=False)
