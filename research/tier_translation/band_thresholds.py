"""Cut-offs for the Hiring page bands: the candidate's (calibrated) predicted part at the 20th and 80th percentile of real hires, per model.
On hires the models never saw, only the top fifth by this measure beat the rest; the middle and bottom were not reliably different."""
import json, sys, numpy as np, pandas as pd
sys.path.insert(0, "/home/claude/proj/fmap"); import pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from web import decision_design as DD
out = {}
# full decision model (top flights 2012+)
EX = json.load(open("out/decision_model.json")); D = DD.prepare(pd.read_csv("decision_data.csv", parse_dates=["start"]))
for t in ("y19", "y19_sq"):
    m = EX["models"][t]; P = DD.predict(D, m)
    out[f"extended:{t}"] = dict(lo=float(P.manager.quantile(0.2)), hi=float(P.manager.quantile(0.8)), n=int(len(P)))
# simple simulator
SM = json.load(open("out/simulator_model.json")); S = pd.read_csv("simulator_data.csv")
GROUPS = {"record": ["prior", "prior x mid_season", "prior x bottom", "prior x strong_team", "prior x lower_tier"],
          "experience": ["exp_games", "first_job", "step_up", "age_c", "exp x bottom", "exp x strong_team", "first_job x mid_season", "age x bottom", "step_up x strong_team", "step_up x lower_tier"],
          "path": ["level_gap", "years_out_c", "same_country", "prev_club_here", "level_gap x strong_team"]}
for t in ("y19", "y19_sq"):
    co = SM["models"][t]["coef"]
    for scope, rows in (("top_flight", S.tier == 1), ("lower_tiers", S.tier > 1)):
        if t == "y19_sq" and scope == "lower_tiers": continue
        cal = SM["calibration"][t][scope]; d = S[rows]
        mp = cal * sum(co.get(k, 0) * d[k] for ks in GROUPS.values() for k in ks if k in co and k in d)
        out[f"simulator:{t}:{scope}"] = dict(lo=float(mp.quantile(0.2)), hi=float(mp.quantile(0.8)), n=int(len(d)))
json.dump(out, open("out/band_thresholds.json", "w"), indent=1); print(json.dumps(out, indent=1))
