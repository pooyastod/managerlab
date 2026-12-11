import pandas as pd
from processing.manager_match_mapping import attribute
from processing.normalize_clubs import ClubResolver, norm
D = pd.Timestamp
def appts(rows): return pd.DataFrame(rows, columns=["appointment_id","manager_id","club_id","start","end","start_prec","end_prec","role","conf"])
def ms(dates): return pd.DataFrame({"match_id": range(len(dates)), "date": [D(d) for d in dates], "club_id": 1})

def test_gap_and_window():
    a = appts([(1,10,1,D("2000-01-01"),D("2000-06-30"),"day","day","permanent","HIGH")])
    r = attribute(ms(["1999-12-01","2000-03-01","2000-09-01"]), a)
    assert list(r.manager_id.fillna(-1)) == [-1, 10, -1] and r.confidence[1] == "HIGH" and r.confidence[0] == "UNKNOWN"

def test_boundary_day_not_definite():
    a = appts([(1,10,1,D("2000-01-01"),D("2000-06-30"),"day","day","permanent","HIGH")])
    assert attribute(ms(["2000-06-30"]), a).confidence[0] == "LOW"

def test_year_start_uncertain_inside_year_definite_after():
    a = appts([(1,10,1,D("2000-01-01"),D("2002-12-31"),"year","day","permanent","MEDIUM")])
    r = attribute(ms(["2000-03-01","2001-03-01"]), a)
    assert list(r.confidence) == ["LOW", "MEDIUM"]

def test_open_end_is_never_definite():
    a = appts([(1,10,1,D("2000-01-01"),None,"day","unknown","permanent","HIGH")])
    assert attribute(ms(["2005-01-01"]), a).confidence[0] == "LOW"

def test_caretaker_overlap_prefers_single_permanent_low():
    a = appts([(1,10,1,D("2000-01-01"),D("2001-01-01"),"day","day","permanent","HIGH"),
               (2,11,1,D("2000-02-01"),D("2000-02-28"),"day","day","caretaker","MEDIUM")])
    r = attribute(ms(["2000-02-10"]), a)
    assert r.confidence[0] == "LOW" and r.manager_id[0] == 10

def test_conflict_keeps_both():
    a = appts([(1,10,1,D("2000-01-01"),D("2001-01-01"),"day","day","caretaker","HIGH"),(2,11,1,D("2000-01-20"),D("2000-06-01"),"day","day","caretaker","HIGH")])
    r = attribute(ms(["2000-02-10"]), a)
    assert len(r) == 2 and set(r.method) == {"overlap_conflict"}       # identical spells would be joint managers instead

def test_same_manager_two_sources_not_a_conflict():
    a = appts([(1,10,1,D("2000-01-01"),D("2001-01-01"),"day","day","permanent","HIGH"),(2,10,1,D("2000-01-01"),D("2001-01-01"),"year","year","permanent","MEDIUM")])
    r = attribute(ms(["2000-05-05"]), a)
    assert len(r) == 1 and r.confidence[0] == "HIGH"

def test_club_resolver_no_auto_merge():
    r = ClubResolver({1: "Manchester United", 2: "Manchester City"})
    assert r.resolve("Man Utd")[:2] == (1, "normalized")
    assert r.resolve("Manchester Unitd")[0] is None
    assert r.resolve("Totally Other FC")[1] == "unmatched"
    assert norm("Atlético de Madrid") == "atletico de madrid" and norm("Arsenal F.C.") == "arsenal"

def test_unverified_staff_never_competes_with_head_coach():
    a = appts([(1,10,1,D("2000-01-01"),D("2005-01-01"),"day","day","permanent","HIGH"),
               (2,11,1,D("2001-01-01"),D("2003-01-01"),"year","year","coach_unverified","LOW")])
    r = attribute(ms(["2002-02-02"]), a)
    assert len(r) == 1 and r.manager_id[0] == 10 and r.confidence[0] == "HIGH"

def test_unverified_alone_is_low():
    a = appts([(2,11,1,D("2001-01-01"),D("2003-01-01"),"day","day","coach_unverified","LOW")])
    assert attribute(ms(["2002-02-02"]), a).confidence[0] == "LOW"


def test_open_end_floor_rules():
    import pandas as pd
    from processing.manager_match_mapping import attribute, end_floors
    T = pd.Timestamp
    row = lambda i, m, c, s, e, sp="day", role="unknown", conf="MEDIUM", src=6: dict(appointment_id=i, manager_id=m, club_id=c, start=T(s), end=T(e) if e else pd.NaT,
                                                                                   start_prec=sp, end_prec="day" if e else "unknown", role=role, conf=conf, source_id=src)
    ap = pd.DataFrame([row(1, 10, 1, "2023-01-20", None), row(2, 11, 2, "2014-10-13", None, role="permanent", conf="HIGH", src=5),
                       row(3, 13, 3, "2009-05-20", None), row(4, 99, 9, "2015-03-01", "2015-03-20", role="permanent", conf="HIGH", src=5),
                       row(5, 12, 5, "2020-01-01", None), row(6, 15, 5, "2021-06-01", "2022-06-01"),       # successor at the same club -> no floor
                       row(7, 16, 6, "2020-01-01", None), row(8, 16, 7, "2022-01-01", "2023-01-01"),       # same person starts elsewhere -> no floor
                       row(9, 17, 8, "2024-01-01", "2026-10-01")])
    fl, rev = end_floors(ap, today="2026-11-20")
    got = dict(zip(ap.appointment_id, fl))
    from processing.manager_match_mapping import source_snapshots
    snap = source_snapshots(ap[~ap.role.isin(("assistant", "coach_unverified"))], today="2026-11-20")
    assert got[1] == snap[6] and got[2] == snap[5] and snap[5] < T("2015-03-02")   # floor = the source's own snapshot (99.9th pct of its start dates)
    assert pd.isna(got[3]) and pd.isna(got[5]) and pd.isna(got[7])        # too long / successor / moved on
    ap["end_floor"] = fl
    m = pd.DataFrame(dict(match_id=[1, 2, 3, 4], date=[T("2023-06-01"), T("2015-02-01"), T("2015-06-01"), T("2024-03-01")], club_id=[1, 2, 2, 3]))
    # an end inferred from a successor is only an upper bound: definite until end_lo, possible after
    inf = pd.DataFrame([row(20, 30, 9, "2010-01-01", "2020-01-01", role="permanent", conf="HIGH", src=5)]).drop(columns="source_id")
    inf["end_floor"] = pd.NaT; inf["end_lo"] = T("2015-03-01")
    q = attribute(pd.DataFrame(dict(match_id=[7, 8], date=[T("2014-01-01"), T("2018-01-01")], club_id=[9, 9])), inf).set_index("match_id")
    assert q.loc[7, "confidence"] == "HIGH" and q.loc[8, "confidence"] == "LOW"
    r = attribute(m, ap.drop(columns="source_id")).set_index("match_id")
    assert (r.loc[1, "confidence"], r.loc[1, "method"]) == ("MEDIUM", "date_window_open_end")   # single source -> MEDIUM, never more
    assert r.loc[2, "confidence"] == "HIGH" and r.loc[3, "confidence"] == "LOW"                 # after the snapshot: still only possible
    assert r.loc[4, "confidence"] == "LOW"

def test_joint_managers_both_credited():
    a = appts([(1,10,1,D("1991-07-01"),D("1995-06-01"),"day","day","permanent","HIGH"),
               (2,11,1,D("1991-07-01"),D("1995-06-01"),"day","day","permanent","HIGH")])
    r = attribute(ms(["1993-01-01"]), a)
    assert sorted(r.manager_id) == [10, 11] and set(r.confidence) == {"HIGH"} and set(r.method) == {"joint"}

def test_same_start_different_end_is_not_joint():
    # month-precision list: caretaker then permanent in the same month, different ends -> still a conflict, not joint
    a = appts([(1,10,1,D("2011-01-01"),D("2011-01-31"),"month","month","permanent","MEDIUM"),
               (2,11,1,D("2011-01-01"),D("2014-03-01"),"month","month","permanent","MEDIUM")])
    r = attribute(ms(["2011-01-15", "2012-06-01"]), a)
    assert "joint" not in set(r.method)

def test_month_precision_identical_rows_not_joint():
    a = appts([(1,10,1,D("2007-08-01"),D("2008-05-31"),"month","month","permanent","MEDIUM"),
               (2,11,1,D("2007-08-01"),D("2008-05-31"),"month","month","permanent","MEDIUM")])
    assert set(attribute(ms(["2008-01-15"]), a).method) == {"overlap_conflict"}
