import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from ingestion.openfootball_parser import parse
from processing.build_appointments import resolve_club
from processing.normalize_clubs import norm

OLD = "▪ Matchday 1\nSat Aug 6\n  15:00  Arsenal  2-1 (1-0)  Chelsea FC   \n"
V = "▪ Matchday 1\n  Fri Aug 8 2025\n    20:00  Birmingham City FC      v Ipswich Town FC          1-1 (0-0)\n           Coventry City FC        v Hull City AFC            0-0\n"
def test_old_format_trailing_spaces_keep_away_team():
    r = parse(OLD, 2022); assert len(r) == 1 and r[0][1:] == ("Arsenal", "Chelsea FC", 2, 1)
def test_v_format_with_and_without_time():
    r = parse(V, 2025); assert [(x[1], x[2], x[3], x[4]) for x in r] == [("Birmingham City FC", "Ipswich Town FC", 1, 1), ("Coventry City FC", "Hull City AFC", 0, 0)]
def test_resolve_alias_wins_then_exact_in_own_country_only():
    countries = {"Italy": {norm("Inter"): 1}, "Spain": {norm("Valencia CF"): 2}}
    assert resolve_club("Inter Milan", "Q1", "Italy", None, countries, {"Q1": 1}) == 1       # reviewed alias
    assert resolve_club("Valencia CF", "Q9", "Spain", None, countries, {}) == 2              # exact normalized
    assert resolve_club("Valencia CF", "Q9", "Italy", None, countries, {}) is None            # wrong country never matches
    assert resolve_club("Unknown FC", "Q8", "Spain", None, countries, {}) is None
