import pandas as pd
from processing.merge_same_person import plan

T = pd.Timestamp
def mg(rows): return pd.DataFrame(rows, columns=["manager_id", "canonical_name", "wikidata_id", "date_of_birth", "team_matches"])

def test_same_name_same_dob_merges_into_wikidata_record():
    m, rows = plan(mg([(1, "Alan Pardew", None, "1961-07-18", 698), (2, "Alan Pardew", "Q360491", "1961-07-18", 8)]), {})
    assert m == [(2, 1)]

def test_missing_dob_is_review_only():
    m, rows = plan(mg([(1, "Gary Johnson", None, None, 388), (2, "Gary Johnson", "Q461835", "1955-09-28", 109)]), {})
    assert m == [] and rows[0]["action"].startswith("review")

def test_two_clubs_same_week_blocks_merge():
    busy = {1: [(T("2010-01-02"), 10)], 2: [(T("2010-01-03"), 20)]}
    m, rows = plan(mg([(1, "John Smith", None, "1970-01-01", 50), (2, "John Smith", None, "1970-01-01", 40)]), busy)
    assert m == [] and "two clubs" in rows[0]["action"]

def test_different_qids_never_merge():
    m, _ = plan(mg([(1, "X Y", "Q1", "1970-01-01", 5), (2, "X Y", "Q2", "1970-01-01", 5)]), {})
    assert m == []
