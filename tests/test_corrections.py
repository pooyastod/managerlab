import pathlib, sys, sqlite3
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
import pandas as pd
from sqlalchemy import create_engine, text
from make_fixture import build
from analytics.conflicts import find_conflicts
from processing import decisions as DEC

def sp(rows):
    return pd.DataFrame(rows, columns=["manager_id", "club_id", "club", "key", "start_date", "end_date", "role"]).assign(
        start_date=lambda d: pd.to_datetime(d.start_date), end_date=lambda d: pd.to_datetime(d.end_date))

def test_conflict_finder():
    s = sp([(1, 1, "X", "a", "2000-01-01", "2002-01-01", "permanent"), (2, 1, "X", "b", "2001-06-01", "2003-01-01", "unknown"),
            (3, 1, "X", "c", "2002-01-05", "2004-01-01", "permanent"),          # 4-day overlap with a: ignored (<=15)
            (4, 2, "Y", "d", "2000-01-01", None, "assistant"), (5, 2, "Y", "e", "2000-01-01", None, "permanent")])  # assistant ignored
    c = find_conflicts(s, today="2010-01-01")
    assert len(c) == 2 and set(c.club_id) == {1}                                # a/b and b/c? b-c overlap 2002-01-05..2003-01-01 is long
    assert c.pair_key.is_unique

def test_decide_undo_and_reapply(tmp_path):
    p = tmp_path / "f.db"; build(p); eng = create_engine(f"sqlite:///{p}")
    with eng.begin() as c: c.execute(text("UPDATE data_sources SET source_name='wikidata' WHERE source_id=2"))
    d = lambda mid, key, a: dict(club_id=1, manager_key=key, manager_id=mid, span_start="2001-01-01", span_end=None, action=a, action_date=None)
    with eng.begin() as c:
        DEC.record(c, [d(1, "Q1", "head_coach"), d(4, "Q4", "assistant")], "k1")
        assert c.execute(text("SELECT role FROM manager_appointments WHERE appointment_id=10")).scalar() == "assistant"
        assert c.execute(text("SELECT count(*) FROM match_managers WHERE manager_id=4")).scalar() == 0
    with eng.begin() as c:                                                      # simulate re-ingestion resetting the role, then re-apply
        c.execute(text("UPDATE manager_appointments SET role='coach_unverified' WHERE appointment_id=10"))
        assert DEC.apply_all(c) == 2
        assert c.execute(text("SELECT role FROM manager_appointments WHERE appointment_id=10")).scalar() == "assistant"
    with eng.begin() as c:
        DEC.undo_last(c)
        assert c.execute(text("SELECT role FROM manager_appointments WHERE appointment_id=10")).scalar() == "coach_unverified"
        assert c.execute(text("SELECT count(*) FROM manual_decisions")).scalar() == 0

def test_names():
    from analytics.names import same_person, person_key
    assert same_person("Rafa Benítez", "Rafael Benitez") == "certain"
    assert same_person("Pep Guardiola", "Josep Guardiola Sala") == "likely"
    assert same_person("Frank de Boer", "Ronald de Boer") is None
    assert person_key("Jean-Louis Gasset") == person_key("Jean Louis Gasset")

def test_merge_moves_everything_and_reapplies(tmp_path):
    from processing import merge as MG
    p = tmp_path / "m.db"; build(p); eng = create_engine(f"sqlite:///{p}")
    with eng.begin() as c:
        n_before = c.execute(text("SELECT count(*) FROM match_managers WHERE manager_id IN (1,4)")).scalar()
        MG.record_merge(c, 1, 4, "t", reattr=False)
        assert c.execute(text("SELECT count(*) FROM managers WHERE manager_id=4")).scalar() == 0
        assert c.execute(text("SELECT manager_id FROM manager_appointments WHERE appointment_id=10")).scalar() == 1
        assert c.execute(text("SELECT alias FROM manager_aliases WHERE manager_id=1")).scalar() == "Dee Assistant"
    with eng.begin() as c:                                   # re-ingestion recreates the duplicate record
        c.execute(text("""INSERT INTO managers VALUES (4,'Dee Assistant',NULL,NULL,NULL,NULL,'{"pkey":"Q4"}')"""))
        c.execute(text("UPDATE manager_appointments SET manager_id=4 WHERE appointment_id=10"))
        assert DEC.apply_all(c) == 0 and MG.apply_merges(c) == 0     # apply_all already applied the merge
        assert c.execute(text("SELECT manager_id FROM manager_appointments WHERE appointment_id=10")).scalar() == 1

def test_merge_refuses_two_wikidata_ids(tmp_path):
    import pytest
    from processing import merge as MG
    p = tmp_path / "w.db"; build(p); eng = create_engine(f"sqlite:///{p}")
    with eng.begin() as c:
        c.execute(text("UPDATE managers SET wikidata_id='Q4' WHERE manager_id=4"))
        with pytest.raises(ValueError): MG.merge(c, 1, 4)

def test_tm_evidence():
    from analytics.conflicts import tm_evidence
    d = pd.date_range("2016-08-01", periods=10, freq="7D")
    conf = pd.DataFrame([dict(club_id=1, overlap_start=d[0], overlap_end=d[-1], a_manager_id=1, b_manager_id=2)])
    mt = pd.DataFrame(dict(club_id=1, date=d)); ver = pd.DataFrame(dict(match_id=range(10), club_id=1, manager_id=1, date=d))
    assert tm_evidence(conf, ver, mt).tm_winner.iloc[0] == "a"
    assert tm_evidence(conf, ver.assign(manager_id=[1] * 5 + [2] * 5), mt).tm_winner.iloc[0] is None      # both coached: no verdict
    assert tm_evidence(conf, ver.iloc[:4], mt).tm_winner.iloc[0] is None                                    # thin coverage: no verdict

def test_purge_assistants(tmp_path):
    p = tmp_path / "p.db"; build(p); eng = create_engine(f"sqlite:///{p}")
    with eng.begin() as c:
        c.execute(text("UPDATE manager_appointments SET role='assistant' WHERE appointment_id=10"))
        assert DEC.assistant_counts(c) == (1, 1)
        assert DEC.purge_assistants(c) == (1, 1)
        assert c.execute(text("SELECT count(*) FROM manager_appointments WHERE appointment_id=10")).scalar() == 0
        assert c.execute(text("SELECT count(*) FROM managers WHERE manager_id=4")).scalar() == 0
        assert c.execute(text("SELECT count(*) FROM managers WHERE manager_id=1")).scalar() == 1      # others untouched

def test_real_head_coach_never_demoted_or_purged(tmp_path):
    p = tmp_path / "s.db"; build(p); eng = create_engine(f"sqlite:///{p}")
    with eng.begin() as c:
        c.execute(text("UPDATE manager_appointments SET role='assistant' WHERE appointment_id=10"))
        c.execute(text("INSERT INTO match_managers VALUES (1,1,4,10,'VERIFIED',1,'tm')"))          # Transfermarkt names manager 4 for a match of club 1
        assert len(DEC.suspect_assistants(c)) == 1
        assert DEC.purge_assistants(c)[0] == 0                                                      # not deleted
        assert DEC.restore_suspects(c) == 1
        assert c.execute(text("SELECT role FROM manager_appointments WHERE appointment_id=10")).scalar() == "unknown"

def test_tm_evidence_skips_manager_who_coached_elsewhere():
    from analytics.conflicts import tm_evidence
    d = pd.date_range("2016-01-01", periods=12, freq="7D")
    conf = pd.DataFrame([dict(club_id=1, overlap_start=d[0], overlap_end=d[5], a_manager_id=1, b_manager_id=2)])
    mt = pd.DataFrame(dict(club_id=1, date=d)); ver = pd.DataFrame(dict(match_id=range(12), club_id=1, manager_id=[1] * 6 + [2] * 6, date=d))
    assert tm_evidence(conf, ver, mt).tm_winner.iloc[0] is None

def test_research_roundtrip(tmp_path, monkeypatch):
    from processing import research_io as RS
    monkeypatch.setattr(RS, "DIR", tmp_path / "r")
    p = tmp_path / "r.db"; build(p); eng = create_engine(f"sqlite:///{p}")
    d = pd.date_range("2001-02-01", periods=2)
    conf = pd.DataFrame([dict(pair_key="k", club="Aston", club_id=1, overlap_start=d[0], overlap_end=d[1], n_matches=3, a_manager="Alex Test", a_manager_id=1, a_key="Q1", a_start_date=d[0], a_end_date=pd.NaT, a_role="permanent", a_source="x",
                              b_manager="Dee Assistant", b_manager_id=4, b_key="Q4", b_start_date=pd.Timestamp("2001-01-01"), b_end_date=pd.NaT, b_role="coach_unverified", b_source="y")])
    assert RS.export_conflicts(conf) == 1 and (tmp_path / "r" / "open_conflicts.csv").exists()
    with eng.begin() as c:
        assert RS.apply_conflict_verdicts(c, conf, pd.DataFrame([dict(pair_key="k", verdict="a_head", confidence="high", evidence_url="u", note="n")]))["applied"] == 1
        assert c.execute(text("SELECT role FROM manager_appointments WHERE appointment_id=10")).scalar() == "assistant"
        assert RS.export_assistants(c) == 1
        assert RS.apply_assistant_verdicts(c, pd.DataFrame([dict(appointment_id=10, verdict="head_coach")])) == 1
        assert c.execute(text("SELECT role FROM manager_appointments WHERE appointment_id=10")).scalar() == "unknown"


def test_league_finishes(tmp_path):
    """Derived final tables: complete 8-club double round robin is derived, an incomplete one is skipped, promotion/relegation flags only when the next season exists."""
    import itertools, os, sqlite3
    from make_fixture import build
    from sqlalchemy import create_engine, text
    from ingestion.derive_standings import build as derive
    p = tmp_path / "f.db"; build(p); con = sqlite3.connect(p)
    con.execute("INSERT INTO competitions VALUES (9,'Spain league, tier 1','Spain','league',1)")
    for i in range(20, 28): con.execute("INSERT INTO clubs VALUES (?,?,?,?,?)", (i, f"Club{i}", "Spain", None, None))
    for si, y in ((20, 2010), (21, 2011)):
        con.execute("INSERT INTO seasons VALUES (?,?,?,?)", (si, f"{y}-{y+1}", y, y + 1))
        for h, a in itertools.permutations(range(20, 28), 2):
            # Club20 always wins, Club27 always loses
            hs, aws = (2, 0) if h == 20 else (0, 1) if a == 20 else (0, 2) if h == 27 else (1, 0) if a == 27 else (1, 1)
            if si == 21 and (h, a) == (21, 22): continue            # season 2 is incomplete -> must be skipped
            con.execute("INSERT INTO matches(match_date,competition_id,season_id,home_team_id,away_team_id,home_score,away_score,source_id) VALUES (?,?,?,?,?,?,?,?)", (f"{y}-10-01", 9, si, h, a, hs, aws, 1))
    con.commit(); con.close()
    eng = create_engine(f"sqlite:///{p}"); r = derive(eng)
    assert r["tables"] == 1 and r["skipped_reasons"]["incomplete or split format"] >= 1
    with eng.connect() as c:
        t = c.execute(text("SELECT club_id, position, points FROM standings WHERE competition_id=9 ORDER BY position")).fetchall()
        assert len(t) == 8 and t[0][0] == 20 and t[-1][0] == 27
        assert c.execute(text("SELECT count(*) FROM team_seasons WHERE promoted IS NOT NULL OR relegated IS NOT NULL")).scalar() == 0   # next season not derived -> unknown, not guessed


def test_manager_profiles(tmp_path):
    """Wikidata profile fill: format as returned by wbgetentities; fills only gaps, keeps precision, skips end-dated citizenships and 'unknown value' dates."""
    import sqlite3
    from make_fixture import build
    from sqlalchemy import create_engine, text
    from ingestion import manager_profiles as MP
    p = tmp_path / "p.db"; build(p); con = sqlite3.connect(p)
    con.execute("ALTER TABLE managers ADD COLUMN dob_precision TEXT")
    con.execute("UPDATE managers SET wikidata_id='Q1' WHERE manager_id=1"); con.execute("UPDATE managers SET wikidata_id='Q2', nationality='Kept' WHERE manager_id=2")
    con.execute("UPDATE managers SET wikidata_id='Q3' WHERE manager_id=3"); con.commit(); con.close()
    def claim(t, prec, rank="normal"): return {"rank": rank, "mainsnak": {"snaktype": "value", "datavalue": {"value": {"time": t, "precision": prec}}}}
    def cit(q, end=False): return {"rank": "normal", "mainsnak": {"datavalue": {"value": {"entity-type": "item", "id": q}}}, **({"qualifiers": {"P582": [{}]}} if end else {})}
    ents = {"Q1": {"claims": {"P569": [{"rank": "normal", "mainsnak": {"snaktype": "somevalue"}}, claim("+1964-05-12T00:00:00Z", 11)], "P27": [cit("Q29"), cit("Q145", end=True)]}},
            "Q2": {"claims": {"P569": [claim("+1950-00-00T00:00:00Z", 9)], "P27": [cit("Q142")]}},          # nationality already on record -> kept; year-only date
            "Q3": {"missing": ""}}
    def get(params):
        if "labels" in params["props"]: return {"entities": {"Q29": {"labels": {"en": {"value": "Spain"}}}, "Q142": {"labels": {"en": {"value": "France"}}}}}
        return {"entities": ents}
    eng = create_engine(f"sqlite:///{p}"); r = MP.build(eng, get)
    assert r["queried"] == 3 and r["birth_dates_added"] == 2 and r["nationalities_added"] == 1
    with eng.connect() as c:
        a = c.execute(text("SELECT date_of_birth, dob_precision, nationality FROM managers WHERE manager_id=1")).fetchone(); assert tuple(a) == ("1964-05-12", "day", "Spain")
        b = c.execute(text("SELECT date_of_birth, dob_precision, nationality FROM managers WHERE manager_id=2")).fetchone(); assert tuple(b) == ("1950-01-01", "year", "Kept")
        d = c.execute(text("SELECT date_of_birth, nationality FROM managers WHERE manager_id=3")).fetchone(); assert tuple(d) == (None, None)
