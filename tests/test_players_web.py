"""Players endpoints on small synthetic tables (no database, no Transfermarkt files)."""
import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient
PL = None  # imported in setup_module: importing web.api at collection time breaks the streamlit AppTest tests


class StubD:
    @staticmethod
    def clubs(): return pd.DataFrame({"club_id": [1, 2], "canonical_name": ["Alpha FC", "Beta FC"]})
    @staticmethod
    def managers(): return pd.DataFrame({"manager_id": [10, 11], "canonical_name": ["Ann Boss", "Bo Coach"]})


def setup_module(_):
    global PL
    from web import players as PL
    from web.api import clean
    T = pd.Timestamp
    prof = pd.DataFrame({"player_id": [100, 101], "name": ["Sam Striker", "Dan Defender"], "date_of_birth": [T("2000-01-01"), T("1990-06-01")],
        "country_of_birth": ["England", "Spain"], "country_of_citizenship": ["England", "Spain"], "position": ["Attack", "Defender"], "sub_position": ["Centre-Forward", "Centre-Back"],
        "foot": ["right", "left"], "height_in_cm": [185, 190], "international_caps": [5, 0], "contract_expiration_date": [T("2028-06-30"), pd.NaT],
        "market_value_in_eur": [5e7, 1e6], "highest_market_value_in_eur": [6e7, 2e7], "current_our_club_id": [1, None], "current_club": ["Alpha FC", None],
        "apps": [50, 300], "minutes": [4000, 25000], "goals": [20, 5], "assists": [5, 3], "first_app": [T("2018-08-01"), T("2012-08-01")], "last_app": [T("2026-05-01"), T("2020-05-01")],
        "peak_date": [T("2025-01-01"), T("2016-01-01")], "peak_value_market_2025": [6e7, 3.5e7]})
    prof["age"] = 26.0; prof["search"] = prof.name.str.lower()
    PL._cache.update({
        "profiles": prof.set_index("player_id", drop=False),
        "values": pd.DataFrame({"player_id": [100, 100], "date": [T("2024-01-01"), T("2025-01-01")], "market_value_in_eur": [4e7, 6e7], "value_market_2025": [4.4e7, 6e7]}),
        "transfers": pd.DataFrame({"player_id": [100], "player_name": ["Sam Striker"], "transfer_date": [T("2024-07-10")], "transfer_season": ["24/25"], "from_club_name": ["Beta"], "to_club_name": ["Alpha"],
            "from_our_club_id": [2], "to_our_club_id": [1], "transfer_fee": [3e7], "fee_known": [True], "fee_market_2025": [3.3e7], "market_value_in_eur": [4e7], "future_dated": [False]}),
        "seasons": pd.DataFrame({"player_id": [100, 100], "season": [2024, 2024], "club_id": [1, None], "club": ["Alpha FC", None], "apps": [30, 2], "starts": [25, 2], "minutes": [2500, 180],
            "goals": [12, 1], "assists": [3, 0], "league_apps": [28, 0], "league_minutes": [2400, 0], "cup_apps": [2, 0], "europe_apps": [0, 0], "age": [24.5, 24.5], "value": [6e7, 6e7]}),
        "managers": pd.DataFrame({"player_id": [100, 100], "manager_id": [10, 11], "games": [30, 2], "starts": [25, 2], "minutes": [2500, 180], "goals": [12, 1], "assists": [3, 0],
            "first": [T("2024-08-01"), T("2025-06-01")], "last": [T("2025-05-01"), T("2025-06-20")], "clubs": ["Alpha FC", "3299"]}),
        "signings": pd.DataFrame({"manager_id": [10], "player_id": [100], "player_name": ["Sam Striker"], "transfer_date": [T("2024-07-10")], "season": [2024], "from_club_name": ["Beta"],
            "to_club_name": ["Alpha"], "transfer_fee": [3e7], "fee_known": [True], "fee_market_2025": [3.3e7], "market_value_in_eur": [4e7], "value_1y": [6e7], "growth_1y": [0.5]}),
        "debuts": pd.DataFrame({"player_id": [100], "manager_id": [10], "date": [T("2018-08-01")], "club": ["Alpha FC"], "club_id": [1], "age": [18.6]}),
    })
    global c
    app = FastAPI(); PL.register(app, StubD, clean); c = TestClient(app)


def teardown_module(_): PL._cache.clear()


def test_search_and_filters():
    d = c.get("/api/players?active=false").json()
    assert d["total"] == 2 and d["rows"][0]["name"] == "Sam Striker"  # highest value first
    assert c.get("/api/players?q=dan").json()["total"] == 1
    assert c.get("/api/players?position=Centre-Back&active=false").json()["rows"][0]["player_id"] == 101
    assert c.get("/api/players?active=true").json()["total"] == 1  # Dan last played in 2020
    assert c.get("/api/players?age_max=20&active=false").json()["total"] == 0


def test_player_page():
    p = c.get("/api/player/100").json()
    assert p["info"]["club_id"] == 1 and len(p["values"]) == 2 and p["transfers"][0]["fee"] == 3e7
    assert {s["club"] for s in p["seasons"]} == {"Alpha FC", PL.OTHER}
    assert [m["name"] for m in p["managers"]] == ["Ann Boss", "Bo Coach"] and p["managers"][1]["clubs"] == PL.OTHER
    assert c.get("/api/player/999").status_code == 404


def test_squad_and_manager_players():
    sq = c.get("/api/club/1/season/2024/squad").json()
    assert [x["player_id"] for x in sq["players"]] == [100] and sq["spent"] == 3e7 and sq["arrivals"][0]["club"] == "Beta"
    m = c.get("/api/manager/10/players").json()
    assert m["summary"]["paid_signings"] == 1 and m["summary"]["median_growth_1y"] == 0.5 and m["summary"]["debuts"] == 1
    assert m["debuts"][0]["peak_market_2025"] == 6e7
