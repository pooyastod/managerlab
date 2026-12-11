"""Player-based manager measures: for the Manager finder (as of the end of the data) and a test of whether they predict hires.
Measures (from player_tables.py outputs, Transfermarkt export):
  - signings: paid signings, fees (nominal and 2025 market money)
  - sign_value_add: how his signings' market value moved in the year after arriving, against signings of the same year, age band
    and value band (log scale; 0 = typical; shrunk toward 0 by 5 signings). Raw growth mostly tracks the market and the player's age.
  - sign_up_share: share of his signings whose value rose more than typical
  - debuts and debuts per 38 games (youth debuts: first senior game at 21 or under, not bought for a fee), shrunk toward the average by 38 games
  - u21_share, age_used: minutes-share of under-21s and the age of the players he picks (Transfermarkt line-ups)
Test: the same harness as similar_record.py (simulator hires; top flights 2012-2019 train, 2019-2026 test). Every measure is rebuilt from
events strictly before the hire date (signings only once their one-year value is known before it).
Writes out/manager_player_stats.csv, out/player_measures_validation.csv, out/player_measures.json, player_measures_hires.csv."""
import json, numpy as np, pandas as pd, statsmodels.api as sm, warnings; warnings.filterwarnings("ignore")
KS, KD = 5, 38

P = pd.read_csv("out/players_profile.csv.gz", usecols=["player_id", "date_of_birth"], parse_dates=["date_of_birth"]).set_index("player_id").date_of_birth
S = pd.read_csv("out/manager_signings.csv.gz", parse_dates=["transfer_date"])
S["age"] = (S.transfer_date - S.player_id.map(P)).dt.days / 365.25
S["year"] = S.transfer_date.dt.year
v = S[(S.market_value_in_eur > 0) & S.value_1y.notna()].copy()
v["lg"] = np.log(v.value_1y.clip(lower=1e4) / v.market_value_in_eur.clip(lower=1e4))
v["age_b"] = pd.cut(v.age, [0, 21, 24, 27, 30, 99], labels=False)
v["val_b"] = v.groupby("year").market_value_in_eur.transform(lambda s: pd.qcut(s.rank(method="first"), 4, labels=False))
# a signing is counted once per (player, date): the same move appears under each manager in charge around it; typical growth uses unique moves
u = v.drop_duplicates(["player_id", "transfer_date"])
cell = u.groupby(["year", "age_b", "val_b"]).lg.agg(["mean", "size"])
yr = u.groupby("year").lg.mean()
v = v.join(cell, on=["year", "age_b", "val_b"])
v["typ"] = np.where(v["size"] >= 20, v["mean"], v.year.map(yr))
v["res"] = (v.lg - v.typ).clip(-2, 2)
v["known"] = v.transfer_date + pd.Timedelta(days=365)
print(f"signings with a one-year value: {len(v):,} ({v.drop_duplicates(['player_id','transfer_date']).shape[0]:,} unique moves); residual sd {v.res.std():.3f}")

D = pd.read_csv("out/manager_debuts.csv.gz", parse_dates=["date"])
M = pd.read_csv("out/asof_manager_matches.csv.gz", parse_dates=["match_date"], usecols=["manager_id", "match_date"])
M = M[M.match_date >= "2012-07-01"]  # debuts are only seen from the appearance data (2012-13 on)
ST = pd.read_csv("out/asof_manager_style.csv.gz", parse_dates=["date"])
DEB_RATE = len(D[D.date >= "2013-07-01"]) / max(1, len(M[M.match_date >= "2013-07-01"])) * 38  # league-wide debuts per 38 games

def measures(mid, T=None):
    s = S[S.manager_id == mid]; vv = v[v.manager_id == mid]; d = D[D.manager_id == mid]; m = M[M.manager_id == mid]; st = ST[ST.manager_id == mid]
    if T is not None:
        s = s[s.transfer_date < T]; vv = vv[vv.known < T]; d = d[d.date < T]; m = m[m.match_date < T]; st = st[st.date < T]
    paid = s[s.transfer_fee.fillna(0) > 0]
    n = len(vv); g = len(m)
    return dict(signings=len(s), paid_signings=len(paid), fees=paid.transfer_fee.sum(), fees_market_2025=paid.fee_market_2025.sum(),
                sign_n=n, sign_value_add=vv.res.sum() / (n + KS), sign_up_share=(vv.res > 0).mean() if n else np.nan,
                sign_growth_med=vv.growth_1y.median() if n else np.nan,
                debuts=len(d), games_2012=g, debuts_per38=(len(d) + DEB_RATE * KD / 38) / (g + KD) * 38,
                u21_share=st.u21_share.mean() if len(st) else np.nan, age_used=st.age_used.mean() if len(st) else np.nan, style_games=len(st))

# ---------- 1. as of the end of the data, for the finder ----------
ids = sorted(set(S.manager_id) | set(D.manager_id) | set(ST.manager_id))
F = pd.DataFrame([dict(manager_id=i, **measures(i)) for i in ids])
F.to_csv("out/manager_player_stats.csv", index=False)
print(f"finder table: {len(F):,} managers; with a value-add score from 10+ signings: {(F.sign_n >= 10).sum()}")

# ---------- 2. does it predict? ----------
H = pd.read_csv("simulator_data.csv", parse_dates=["start"])
H = H[(H.tier == 1) & (H.start >= "2012-07-01")].copy()
X = pd.DataFrame([measures(h.manager_id, h.start) for h in H.itertuples()], index=H.index)
for c in ["sign_value_add", "debuts_per38", "u21_share", "age_used", "sign_n", "paid_signings"]: H[c] = X[c]
H["debut_gap"] = H.debuts_per38 - DEB_RATE
H["has_style"] = X.style_games.gt(0).astype(float)
for c in ["u21_share", "age_used"]: H[c + "_c"] = (H[c] - H[c].mean()).fillna(0)  # missing (no line-ups yet) -> average
H[["spell_id", "manager_id", "start", "sign_value_add", "sign_n", "debuts_per38", "debut_gap", "u21_share", "age_used"]].to_csv("player_measures_hires.csv", index=False)

SIT = ["mid_season", "bottom", "top", "pre_form", "strong_team", "lower_tier"]
BASE = SIT + ["prior", "exp_games", "first_job", "step_up", "age_c", "level_gap", "years_out_c", "same_country", "prev_club_here",
              "prior x mid_season", "prior x bottom", "prior x strong_team", "prior x lower_tier", "exp x bottom", "exp x strong_team",
              "first_job x mid_season", "age x bottom", "step_up x strong_team", "step_up x lower_tier", "level_gap x strong_team"]
BASE = [c for c in BASE if H[c].nunique() > 1]
def wls(d, y, cols): return sm.WLS(d[y], sm.add_constant(d[cols]), weights=d.n19).fit()
def wr2(y, p, w): return 1 - np.average((y - p) ** 2, weights=w) / np.average((y - np.average(y, weights=w)) ** 2, weights=w)
TERMS = {"signing value added": ["sign_value_add"], "youth debuts per 38 games": ["debut_gap"], "under-21 minutes share": ["u21_share_c"],
         "age of players used": ["age_used_c"], "all four": ["sign_value_add", "debut_gap", "u21_share_c", "age_used_c"]}
cut = "2019-07-01"; tr, te = H[H.start < cut], H[H.start >= cut]
rows = []
for name, cols in TERMS.items():
    for y in ("y19", "y19_sq", "y19_odds"):
        a, b = tr[tr[y].notna()], te[te[y].notna()]
        m0, m1 = wls(a, y, BASE), wls(a, y, BASE + cols)
        p0 = m0.predict(sm.add_constant(b[BASE], has_constant="add")); p1 = m1.predict(sm.add_constant(b[BASE + cols], has_constant="add"))
        contrib = (b[cols] * m1.params[cols]).sum(axis=1)
        g = sm.WLS(b[y] - p0, sm.add_constant(contrib), weights=b.n19).fit(cov_type="cluster", cov_kwds={"groups": b.manager_id})
        full = sm.WLS(H[H[y].notna()][y], sm.add_constant(H[H[y].notna()][BASE + cols]), weights=H[H[y].notna()].n19).fit(cov_type="cluster", cov_kwds={"groups": H[H[y].notna()].manager_id})
        rows.append(dict(measure=name, outcome=y, n_train=len(a), n_test=len(b), coef_train=m1.params[cols[0]], p_train=m1.pvalues[cols[0]],
                         r2_without=wr2(b[y], p0, b.n19), r2_with=wr2(b[y], p1, b.n19), oos_slope=g.params.iloc[1], oos_lo=g.conf_int().iloc[1, 0], oos_hi=g.conf_int().iloc[1, 1],
                         coef_full=full.params[cols[0]], se_full=full.bse[cols[0]], p_full=full.pvalues[cols[0]], sd_test=float(b[cols[0]].std())))
R = pd.DataFrame(rows); R.to_csv("out/player_measures_validation.csv", index=False)
pd.set_option("display.width", 260); print(R.round(4).to_string(index=False))
print("coverage at hire: value-add from 5+ signings", round((H.sign_n >= 5).mean(), 3), "| line-ups", round(H.has_style.mean(), 3), "| hires", len(H))
json.dump(dict(k_signings=KS, k_debut_games=KD, league_debuts_per38=DEB_RATE, n_hires=len(H), cut=cut,
               results=R.round(5).to_dict("records")), open("out/player_measures.json", "w"), indent=1)
