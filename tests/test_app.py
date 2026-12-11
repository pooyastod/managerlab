import os, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tests"))
import pytest
from make_fixture import build
from streamlit.testing.v1 import AppTest

@pytest.fixture(scope="module")
def db(tmp_path_factory):
    p = tmp_path_factory.mktemp("d") / "fx.db"; build(p); os.environ["DATABASE_URL"] = f"sqlite:///{p}"; return p

PAGES = ["Home", "Manager Explorer", "Club Explorer", "Match Explorer", "Manager Comparison", "League Finishes", "Data Corrections", "Data Quality"]
@pytest.mark.parametrize("page", PAGES)
def test_page_runs(db, page):
    at = AppTest.from_file(str(ROOT / "app/streamlit_app.py"), default_timeout=60); at.run()
    assert not at.exception, [e.value for e in at.exception]
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception, (page, [e.value for e in at.exception])

def test_all_confidence_levels_and_search(db):
    at = AppTest.from_file(str(ROOT / "app/streamlit_app.py"), default_timeout=60); at.run()
    at.sidebar.radio[0].set_value("Manager Explorer"); at.sidebar.selectbox[0].set_value("HIGH + MEDIUM + LOW").run(); assert not at.exception
    at.text_input[0].set_value("zzzz").run(); assert not at.exception          # empty search result must not crash

def _metrics(at): return {m.label: m.value for m in at.metric}

def test_no_error_boxes_and_correct_numbers(db):
    import sqlite3
    con = sqlite3.connect(db)
    n_matches = con.execute("select count(*) from matches m join competitions k using(competition_id) where k.competition_type='league'").fetchone()[0]   # Home counts league matches only
    exp = con.execute("select count(*) from match_managers mm join matches m using(match_id) join competitions k using(competition_id) where k.competition_type='league' and mm.manager_id=1 and mm.attribution_confidence in ('VERIFIED','HIGH','MEDIUM')").fetchone()[0]
    at = AppTest.from_file(str(ROOT / "app/streamlit_app.py"), default_timeout=60); at.run()
    assert not at.error and _metrics(at)["Matches"] == f"{n_matches:,}"
    at.sidebar.radio[0].set_value("Manager Explorer").run()
    assert not at.error
    at.selectbox[1].set_value(1).run() if False else None
    m = _metrics(at)                                   # default selection = manager with the most attributed matches = manager 1
    assert m["Matches"] == str(exp), (m["Matches"], exp)
    for page in PAGES[2:]:
        at.sidebar.radio[0].set_value(page).run(); assert not at.error, page

def test_high_only_filter_changes_numbers(db):
    at = AppTest.from_file(str(ROOT / "app/streamlit_app.py"), default_timeout=60); at.run()
    at.sidebar.radio[0].set_value("Manager Explorer").run(); a = _metrics(at)["Matches"]
    at.sidebar.selectbox[0].set_value("HIGH only").run(); b = _metrics(at)["Matches"]
    assert int(b) < int(a)

def test_correction_flow(tmp_path):
    import sqlite3
    import streamlit as st; st.cache_resource.clear(); st.cache_data.clear()
    p = tmp_path / "c.db"; build(p); os.environ["DATABASE_URL"] = f"sqlite:///{p}"
    con = sqlite3.connect(p); con.execute("UPDATE data_sources SET source_name='wikidata' WHERE source_id=2"); con.commit(); con.close()
    at = AppTest.from_file(str(ROOT / "app/streamlit_app.py"), default_timeout=60); at.run()
    at.sidebar.radio[0].set_value("Data Corrections").run(); assert not at.exception, [e.value for e in at.exception]
    m = {x.label: x.value for x in at.metric}; assert m["Remaining"] == "1" and m["Resolved"] == "0"
    [b for b in at.button if b.label == "A is the head coach"][0].click().run(); assert not at.exception, [e.value for e in at.exception]
    m = {x.label: x.value for x in at.metric}; assert m["Remaining"] == "0" and m["Resolved"] == "1"
    con = sqlite3.connect(p); assert con.execute("select role from manager_appointments where appointment_id=10").fetchone()[0] == "assistant"
