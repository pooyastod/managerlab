"""Extended decision model: the reasons shown in the app add up to the candidate's part, and scoring is stable with missing inputs."""
import json, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd, pytest
from web import decision_design as DD
OUT = ROOT / "research/tier_translation/out"

@pytest.mark.skipif(not ((OUT / "decision_model.json").exists() and (OUT / "decision_club_context.csv").exists()), reason="decision model not built")
def test_contributions_add_up_and_missing_inputs():
    M = json.loads((OUT / "decision_model.json").read_text())
    ctx = pd.read_csv(OUT / "decision_club_context.csv").iloc[0]
    rng = np.random.default_rng(0); n = 6
    raw = pd.DataFrame({c: [ctx[c] if c in ctx else np.nan] * n for c in DD.SIT})
    raw[["mid_season", "bottom", "top", "pre_form", "strong_team"]] = [1, 0, 0, 0, 0.1]
    for c in DD.MGR: raw[c] = rng.normal(0, 0.3, n)
    raw.loc[0, DD.MGR[9:]] = np.nan                       # a candidate with no money or style history
    for target in ("y19", "y19_sq"):
        m = M["models"][target]; P = DD.predict(raw, m); W = DD.contributions(raw, m)
        assert np.allclose(W.sum(axis=1).values, P.manager.values, atol=1e-9)
        assert np.ptp(P.situation.values) < 1e-12 and P.notna().all().all()
        assert 0 < m["calibration"] <= 1
