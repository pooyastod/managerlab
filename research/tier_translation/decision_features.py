"""Extra decision-model features from transfer windows and squad values, leak-free at each hire, plus the same manager features as of today.
Per hire (top flights 2012+): spending in the last completed window before the hire, whether he arrives during a window, the next window (post-hire,
scenario only). Per manager: backing he has had (net and gross spend per window during earlier top-flight spells, shrunk), and the level of club
he is used to (games-weighted squad value vs league at the start of his earlier spells). Writes decision_data.csv and manager_profiles_now.csv."""
import numpy as np, pandas as pd, warnings; warnings.filterwarnings("ignore")
W = pd.read_csv("club_window_transfers.csv.gz"); W = W[W.window != "outside"].copy()
W["w_start"] = pd.to_datetime(np.where(W.window == "summer", W.season.astype(str) + "-06-01", W.season.astype(str) + "-12-01"))
W["w_end"] = pd.to_datetime(np.where(W.window == "summer", W.season.astype(str) + "-09-30", (W.season + 1).astype(str) + "-02-28"))
W["net_rel"] = W.net_spend_rel_squad.clip(-1.5, 1.5); W["gross_rel"] = W.gross_spend_rel_squad.clip(0, 1.5)
S = pd.read_parquet("squad_snapshots.parquet")
R = pd.read_csv("team_season_expect.csv")[["club_id", "season", "country", "tier"]]
last = R.sort_values("season").groupby("club_id").tail(1); R = pd.concat([R, last.assign(season=last.season + 1)]).drop_duplicates(["club_id", "season"])
S["season"] = np.where(S.month.dt.month >= 7, S.month.dt.year, S.month.dt.year - 1); S = S.merge(R, on=["club_id", "season"])
S["lv"] = np.log(S.value_top25.clip(lower=1e5)); S["lv_rel"] = S.lv - S.groupby(["country", "tier", "month"]).lv.transform("mean")
lvrel = S.set_index(["club_id", "month"]).lv_rel
sp = pd.read_csv("spells_op.csv", parse_dates=["start", "end"]); sp = sp[~sp.interim_inside_spell.astype(bool)]
K_WIN = 3          # shrink a manager's average backing toward 0 with 3 windows' weight

def manager_history(mid, at):
    """backing and club level from spells that ended before `at`"""
    p = sp[(sp.manager_id == mid) & (sp.end < at)]
    out = dict(mgr_backing_hist=np.nan, mgr_gross_hist=np.nan, mgr_windows=0, mgr_club_level_hist=np.nan)
    if p.empty: return out
    ws = []
    for s in p.itertuples():
        w = W[(W.club_id == s.club_id) & (W.w_start >= s.start) & (W.w_end <= s.end) & W.net_rel.notna()]
        ws.append(w)
    w = pd.concat(ws) if ws else W.iloc[:0]
    if len(w):
        out.update(mgr_backing_hist=float(w.net_rel.sum() / (len(w) + K_WIN)), mgr_gross_hist=float(w.gross_rel.sum() / (len(w) + K_WIN)), mgr_windows=int(len(w)))
    lv = [(lvrel.get((s.club_id, pd.Timestamp(s.start).to_period("M").to_timestamp()), np.nan), s.n) for s in p.itertuples()]
    lv = [(v, n) for v, n in lv if pd.notna(v)]
    if lv: out["mgr_club_level_hist"] = float(np.average([v for v, _ in lv], weights=[n for _, n in lv]))
    return out

def window_context(cid, at):
    """last completed window before `at` and the window that is open or comes next"""
    w = W[W.club_id == cid].sort_values("w_start")
    done = w[w.w_end < at].tail(1); nxt = w[w.w_end >= at].head(1)
    o = dict(win_in_window=int(((w.w_start <= at) & (w.w_end >= at)).any()))
    if len(done): d = done.iloc[0]; o.update(win_last_net_rel=d.net_rel, win_last_gross_rel=d.gross_rel, win_last_fees_in_market=d.fees_in_market_2025, win_last_net_market=d.net_spend_market_2025, win_last_is_summer=int(d.window == "summer"))
    if len(nxt): n = nxt.iloc[0]; o.update(win_next_net_rel=n.net_rel, win_next_gross_rel=n.gross_rel)
    return o

if __name__ == "__main__":
    D = pd.read_csv("simulator_data.csv", parse_dates=["start"])
    D = D[(D.tier == 1) & (D.start >= "2012-07-01")].copy()
    V = pd.read_csv("hire_vars.csv"); D = D.merge(V, on="spell_id", how="left")
    rows = []
    for h in D.itertuples():
        r = dict(spell_id=h.spell_id); r.update(manager_history(h.manager_id, h.start)); r.update(window_context(h.club_id, h.start)); rows.append(r)
    X = pd.DataFrame(rows); D = D.merge(X, on="spell_id", how="left")
    D["club_level_gap"] = D.mgr_club_level_hist - D.sq_value_rel_league      # >0: he is used to clubs richer (vs their league) than this one
    D.to_csv("decision_data.csv", index=False)
    print(D.shape); print(X.describe().T[["count", "mean", "50%", "min", "max"]].round(3).to_string())
    # today's profile for every manager with a record (for the app)
    today = pd.Timestamp("2026-12-10")
    prof = []
    for mid in sp.manager_id.dropna().unique():
        r = dict(manager_id=int(mid)); r.update(manager_history(mid, today)); prof.append(r)
    P = pd.DataFrame(prof); P.to_csv("manager_profiles_now.csv", index=False); print("profiles:", len(P), "with backing history:", int(P.mgr_windows.gt(0).sum()))
