"""Inputs the app needs to score candidates with the extended decision model:
out/decision_club_context.csv: every top-flight club-season 2012-2026, the club's situation at the start of the season (1 August; 2026-27 as of
1 July 2026, where the data ends): squad, players used, money and windows, league, club, club style.
out/decision_manager_profiles.csv: every manager's money history (backing, club level) and style profile as of the end of the data."""
import subprocess, sys, numpy as np, pandas as pd, warnings; warnings.filterwarnings("ignore")
import pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2])); sys.path.insert(0, "/home/claude/proj/fmap")   # project root (on the Mac: fmap); the second path is the cloud copy
from web import decision_design as DD
import decision_features as F
END = pd.Timestamp("2026-07-01")
# squad snapshots extended one month past the data end, so 2026-27 has a 'July 2026' squad (copy of June 2026)
S = pd.read_parquet("squad_snapshots.parquet"); last = S[S.month == S.month.max()].copy(); last["month"] = END
pd.concat([S, last]).to_parquet("squad_snapshots_ext.parquet")
r = pd.read_csv("ratings_full.csv"); cs = r[(r.tier == 1) & (r.season >= 2012)][["club_id", "season", "country", "tier"]].drop_duplicates().reset_index(drop=True)
pre = cs.assign(phase="pre", start=[min(pd.Timestamp(f"{s}-08-01"), END) for s in cs.season])
mid = cs[cs.season <= 2025].assign(phase="mid", start=[pd.Timestamp(f"{s}-12-01") for s in cs[cs.season <= 2025].season])   # mid-season = 1 December (2026-27: no data yet)
cs = pd.concat([pre, mid], ignore_index=True)
cs["spell_id"] = -(cs.index + 1); cs["manager_id"] = np.nan
cs.to_csv("ctx_rows.csv", index=False)
subprocess.run([sys.executable, "-W", "ignore", "hire_vars.py", "ctx_rows.csv", "ctx_vars.csv", "squad_snapshots_ext.parquet"], check=True)
C = cs.merge(pd.read_csv("ctx_vars.csv"), on="spell_id", how="left")
C = C.merge(pd.DataFrame([dict(spell_id=x.spell_id, **F.window_context(x.club_id, x.start)) for x in cs.itertuples()]), on="spell_id", how="left")
C = DD.prepare(C)
keep = ["club_id", "season", "phase", "country", "start"] + [c for c in DD.SIT if c not in ("mid_season", "bottom", "top", "pre_form", "strong_team")]
C[keep].rename(columns={"start": "as_of"}).to_csv("out/decision_club_context.csv", index=False)
print("club contexts:", len(C), "missing share per column (top 6):", C[keep].isna().mean().sort_values(ascending=False).head(6).round(2).to_dict())

if "--profiles" not in sys.argv: sys.exit(0)        # manager inputs are now rebuilt as of any date by the app (asof_tables.py); profiles kept for reference
# manager profiles at the data end: style from Transfermarkt games (pseudo rows at his last club), money history from transfer windows
sp = pd.read_csv("spells_op.csv", parse_dates=["start", "end"]); sp = sp[~sp.interim_inside_spell.astype(bool)]
lastsp = sp.sort_values("end").groupby("manager_id").tail(1)
lastsp = lastsp[lastsp.end >= "2015-07-01"].reset_index(drop=True)
mr = pd.DataFrame({"spell_id": -(lastsp.index + 100001), "manager_id": lastsp.manager_id.astype(int), "club_id": lastsp.club_id, "country": lastsp.country, "tier": 1, "start": END})
mr.to_csv("mgr_rows.csv", index=False)
subprocess.run([sys.executable, "-W", "ignore", "hire_vars.py", "mgr_rows.csv", "mgr_vars.csv", "squad_snapshots_ext.parquet"], check=True)
M = mr.merge(pd.read_csv("mgr_vars.csv"), on="spell_id", how="left")
M["style_prev_games_log"] = np.log1p(M.style_prev_games)
P = pd.read_csv("manager_profiles_now.csv")
M = M[["manager_id", "style_prev_games_log", "style_mgr_back3", "style_mgr_two_strikers", "style_mgr_u21_share", "style_mgr_age_used", "style_mgr_formations_used"]].merge(P, on="manager_id", how="outer")
M.to_csv("out/decision_manager_profiles.csv", index=False)
print("manager profiles:", len(M), "with style:", int(M.style_mgr_back3.notna().sum()), "with backing history:", int(M.mgr_windows.gt(0).sum()))
