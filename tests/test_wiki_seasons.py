"""Wikipedia season-article parsing and spell building (no network, no database)."""
import pandas as pd
from processing import wiki_seasons as W
from processing.manager_match_mapping import _bounds

INFOBOX = """{{Infobox football club season
| club = [[Example F.C.]]
| season = 2005–06
| manager = {{nowrap|[[Gary Johnson (footballer, born 1955)|Gary Johnson]] (until 23 September)}}<br />[[Steve Thompson (footballer)|Steve Thompson]] (caretaker, 23 September – 2 October)<br>[[Russell Slade]] (from 2 October)<ref>x</ref>
| chairman = [[Somebody Else]]
}}"""

CHANGES = """==Managerial changes==
{| class="wikitable sortable"
!Team!!Outgoing manager!!Manner of departure!!Date of vacancy!!Position in table!!Incoming manager!!Date of appointment
|-
|[[Example F.C.|Example]]
|{{flagicon|ENG}} [[Russell Slade]]
|rowspan='2'|Sacked
|rowspan="2"|{{dts|format=dmy|2006|March|10}}
|20th
|{{flagicon|ENG}} [[Ann Other]]
|15 March 2006
|-
|Other Town
|[[Bob Smith]]
|19th
|[[Carl Jones]] (caretaker)
|11 March 2006
|}"""


def test_infobox_dates_and_caretaker():
    e = W.parse_infobox(INFOBOX, 2005)
    assert [x["name"] for x in e] == ["Gary Johnson", "Steve Thompson", "Russell Slade"]
    assert e[0]["until"] == pd.Timestamp(2005, 9, 23) and e[0]["frm"] is None
    assert e[1]["caretaker"] and e[1]["frm"] == pd.Timestamp(2005, 9, 23) and e[1]["until"] == pd.Timestamp(2005, 10, 2)
    assert e[2]["frm"] == pd.Timestamp(2005, 10, 2) and not e[2]["caretaker"]
    assert e[0]["link"] == "Gary Johnson (footballer, born 1955)"


def test_changes_table_with_rowspans():
    d = W.parse_changes(CHANGES, 2005)
    assert len(d) == 2
    assert d.vacancy.tolist() == [pd.Timestamp(2006, 3, 10)] * 2           # the rowspan carries the date to the second row
    assert d.iloc[1].in_name == "Carl Jones" and d.iloc[1].in_caretaker and d.iloc[1].appointed == pd.Timestamp(2006, 3, 11)


def test_spells_stitch_seasons_and_bound_unknown_dates():
    e05 = W.parse_infobox(INFOBOX, 2005)
    e06 = [dict(name="Ann Other", link="Ann Other", frm=None, frm_prec=None, until=None, until_prec=None, caretaker=False, group=0)]
    ch = W.parse_changes(CHANGES, 2005).assign(season=2005)
    sp = W.build_spells({2005: e05, 2006: e06}, ch[ch.club_link == "Example F.C."], None, {2005: (pd.Timestamp(2005, 8, 6), pd.Timestamp(2006, 5, 6)), 2006: (pd.Timestamp(2006, 8, 5), pd.Timestamp(2007, 5, 5))})
    by = {x["name"]: x for x in sp}
    assert by["Gary Johnson"]["start_prec"] == "by" and by["Gary Johnson"]["end"] == pd.Timestamp(2005, 9, 23)
    assert by["Russell Slade"]["start"] == pd.Timestamp(2005, 10, 2) and by["Russell Slade"]["end"] == pd.Timestamp(2006, 3, 10)   # from the changes table
    assert by["Ann Other"]["start"] == pd.Timestamp(2006, 3, 15)        # appointed in 2005-06 (changes table) though that season's infobox omits her
    assert by["Ann Other"]["end_prec"] == "after" and by["Ann Other"]["end"] > pd.Timestamp(2007, 5, 5)


def test_bounds_for_by_and_after():
    d = pd.Timestamp(2000, 8, 1)
    assert _bounds(d, "by", False) == (d, d) and _bounds(d, "after", True) == (d, d)        # no claim beyond d


def test_wrong_year_on_page_is_replaced_by_the_season():
    e = W.parse_infobox("| manager = [[A B]] (caretaker, 28 November 2016 – 3 December)<br>[[C D]]\n}}", 2013)
    assert e[0]["frm"] == pd.Timestamp(2013, 11, 28)
