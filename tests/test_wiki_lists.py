import pandas as pd
from processing.wiki_lists import parse_date, parse_page, fill_ends, _period
from processing.manager_match_mapping import supersede
T = pd.Timestamp

def test_dates_multilang():
    assert parse_date("3 June 2023")[:2] == (T("2023-06-03"), "day")
    assert parse_date("June 3, 2023")[:2] == (T("2023-06-03"), "day")
    assert parse_date("3. Juni 2023")[:2] == (T("2023-06-03"), "day")
    assert parse_date("3 de junio de 2023")[:2] == (T("2023-06-03"), "day")
    assert parse_date("1er juillet 2001")[:2] == (T("2001-07-01"), "day")
    assert parse_date("03.06.2023")[:2] == (T("2023-06-03"), "day")
    assert parse_date("12 Mart 2019")[:2] == (T("2019-03-12"), "day")
    assert parse_date("June 2023")[:2] == (T("2023-06-01"), "month")
    assert parse_date("1998")[:2] == (T("1998-01-01"), "year")
    assert parse_date("Present")[2] and parse_date("heute")[2]
    assert _period("1 July 2001 – 30 June 2003")[1][0] == T("2003-06-30")

HTML = """<p>Caretaker managers are shown in italics.</p><table class="wikitable"><tr><th>Name</th><th>From</th><th>To</th></tr>
<tr><td><a href="/wiki/A_One" title="A One">A One</a></td><td>1 July 2000</td><td>5 May 2003<sup>[1]</sup></td></tr>
<tr style="font-style:italic"><td><a href="/wiki/B_Two" title="B Two">B Two</a></td><td>5 May 2003</td><td>1 June 2003</td></tr>
<tr><td><a href="/wiki/C_Three" title="C Three">C Three</a> &amp; <a href="/wiki/D_Four" title="D Four">D Four</a></td><td>1 June 2003</td><td>9 March 2004</td></tr>
<tr><td>E Five</td><td>9 March 2003</td><td>1 May 2005</td></tr>
<tr><td><a href="/wiki/F_Six" title="F Six (footballer)">F Six</a></td><td>2 May 2005</td><td></td></tr>
<tr><td>G Seven</td><td>1 July 2006</td><td>Present</td></tr></table>"""

def test_parse_page():
    d = fill_ends(parse_page(HTML))
    assert list(d.name) == ["A One", "B Two", "C Three", "D Four", "E Five", "F Six", "G Seven"]
    assert d.set_index("name").caretaker.to_dict() == {"A One": False, "B Two": True, "C Three": False, "D Four": False, "E Five": False, "F Six": False, "G Seven": False}
    e = d.set_index("name")
    assert e.at["E Five", "start"] == T("2004-03-09") and e.at["E Five", "year_fixed"]       # year typo on the page
    assert e.at["F Six", "end"] == T("2006-07-01") and e.at["F Six", "end_inferred"]
    assert e.at["F Six", "link"] == "F Six (footballer)" and pd.isna(e.at["E Five", "link"])
    assert e.at["G Seven", "open_end"] and pd.isna(e.at["G Seven", "end"])

def test_supersede():
    ap = pd.DataFrame(dict(appointment_id=[1, 2, 3, 4, 5], manager_id=[10, 10, 11, 12, 13], club_id=1,
        start=[T("2000-07-01"), T("2000-01-01"), T("2001-01-01"), T("1980-01-01"), T("2002-01-01")],
        end=[T("2003-05-05"), T("2003-12-31"), T("2002-12-31"), T("1984-12-31"), T("2002-12-31")],
        start_prec=["day", "year", "year", "year", "year"], end_prec=["day", "year", "year", "year", "year"],
        role="permanent", source_id=[9, 1, 1, 1, 2]))
    kept, dropped = supersede(ap, 9, keep_sids=[2], today="2020-01-01")
    assert set(kept.appointment_id) == {1, 4, 5}                        # 2: same person, 3: list names someone else; 4 before the list; 5 hand-checked
    assert dict(zip(dropped.appointment_id, dropped.reason)) == {2: "same person: list dates", 3: "list names other people"}


def test_spells_standin_and_gap():
    from processing.model_views import spells_from
    rows = []
    def add(mid, dates):
        for d in dates: rows.append(dict(club_id=1, manager_id=mid, match_date=T(d), match_id=len(rows), points=3, result="W", division_level=1, reliability="high"))
    add(10, ["2013-08-01", "2013-08-08", "2013-08-15"]); add(11, ["2013-08-22"]); add(10, ["2013-08-29", "2013-09-05"])   # 1-game stand-in
    add(12, ["2014-01-01", "2014-02-01"]); add(12, ["2016-01-01"])                                                        # 2-year gap: new spell
    s = spells_from(pd.DataFrame(rows))
    a = s[s.manager_id == 10].iloc[0]
    assert len(s[s.manager_id == 10]) == 1 and a.games == 5 and a.last_match == T("2013-09-05")
    assert s[s.manager_id == 11].interim_inside_spell.all()
    assert len(s[s.manager_id == 12]) == 2 and s[s.manager_id == 12].start_uncertain.tolist() == [False, True]
