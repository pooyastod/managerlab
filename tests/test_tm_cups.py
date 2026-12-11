from ingestion.tm_cups_loader import canon_round, may_include_shootout, core

def test_rounds():
    assert canon_round("FAC", 2014, "Fifth Round") == "Round of 16" and canon_round("FAC", 2014, "Sixth Round") == "Quarterfinals"
    assert canon_round("FAC", 2014, "Third Round Replay") == "Round 3" and canon_round("CDR", 2014, "4th round 1st leg") == "Round 4"
    assert canon_round("CL", 2015, "last 16 2nd leg") == "Round of 16" and canon_round("CL", 2024, "Group Stage") == "League phase"
    assert canon_round("EL", 2013, "Second Round 1st leg") == "Round of 32" and canon_round("ELQ", 2015, "4th round 1st leg") == "Playoffs"
    assert canon_round("CLQ", 2019, "intermediate stage deciders") == "Preliminary round" and canon_round("EL", 2014, "group I") == "Group I"

def test_shootout_flag():
    assert not may_include_shootout("Group A", "Group A", 4, 3)          # no shoot-outs in groups
    assert not may_include_shootout("Round of 16", "last 16 1st leg", 4, 2)
    assert not may_include_shootout("Final", "Final", 2, 1)               # a shoot-out winner always has >= 3
    assert may_include_shootout("Final", "Final", 6, 4)                   # e.g. 1-1 and 5-3 on penalties

def test_core_names():
    assert core("1.FC Kaiserslautern") == core("1. FC Kaiserslautern") == "kaiserslautern"
    assert core("Rot-Weiß Erfurt") == core("Rot-Weiss Erfurt") and core("AO Kavala") == "kavala"
    assert core("Hereford United (- 2014)") == "hereford united"

def test_preliminary_rounds():
    assert canon_round("NLP", 2016, "2.Vorrunde") == "Preliminary round" and canon_round("NLP", 2016, "First Preliminary Round") == "Preliminary round"
