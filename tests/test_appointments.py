import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import pandas as pd
from analytics.appointments import consolidate
def R(m, c, s, e, src, conf="MEDIUM", role="unknown", sp="day", ep="day"):
    return dict(appointment_id=len(src), manager_id=m, club_id=c, start_date=pd.Timestamp(s), end_date=pd.Timestamp(e) if e else pd.NaT, start_precision=sp, end_precision=ep, role=role, confidence=conf, source=src)
def test_conte_style_overlap_merges_to_one_spell():
    d = pd.DataFrame([R(1, 1, "2019-05-31", "2021-05-26", "wikidata"), R(1, 1, "2019-07-01", "2021-06-30", "wikidata"), R(1, 1, "2019-08-26", "2021-05-23", "transfermarkt_games")])
    c = consolidate(d); assert len(c) == 1
    r = c.iloc[0]; assert r.start_date == pd.Timestamp("2019-05-31") and r.end_date == pd.Timestamp("2021-06-30") and r.n_records == 3 and r.source == "transfermarkt_games, wikidata"
def test_separate_spells_and_open_end_and_other_club_stay_separate():
    d = pd.DataFrame([R(1, 1, "2000-01-01", "2001-01-01", "a"), R(1, 1, "2005-01-01", None, "a"), R(1, 1, "2025-08-01", "2026-05-23", "b"), R(1, 2, "2000-01-01", "2001-01-01", "a"), R(2, 1, "2000-01-01", "2001-01-01", "a")])
    c = consolidate(d); assert len(c) == 4                       # 2000-01 spell, 2005-open merged with 2025 spell (open end swallows), other club, other manager
    assert c[(c.manager_id == 1) & (c.club_id == 1)].shape[0] == 2
def test_best_confidence_and_informative_role_win():
    d = pd.DataFrame([R(1, 1, "2010-01-01", "2011-01-01", "a", "LOW", "coach_unverified"), R(1, 1, "2010-03-01", "2010-12-01", "b", "VERIFIED", "permanent")])
    r = consolidate(d).iloc[0]; assert r.confidence == "VERIFIED" and r.role == "permanent"
