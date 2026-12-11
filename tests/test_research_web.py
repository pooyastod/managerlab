"""Research endpoints (web/research.py) on a small synthetic database: math helpers, every endpoint, empty-table fallbacks."""
import pathlib, sys, types
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd, pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient


def _db():
    rng = np.random.default_rng(1)
    rows = []
    for season in (2020, 2021):
        for country, tier, base in (("England", 1, 0.0), ("England", 2, -1.0), ("Spain", 1, -0.2)):
            for k in range(12):
                cid = {("England", 1): 0, ("England", 2): 100, ("Spain", 1): 200}[(country, tier)] + k
                s = base + rng.normal(0, .4)
                rows.append(dict(club_id=cid, season=season, country=country, tier=float(tier), strength=s, move="stay", strength_expected_preseason=s + rng.normal(0, .2), strength_prev_filtered=s))
    R = pd.DataFrame(rows)
    sp = pd.DataFrame([dict(spell_id=1, manager_id=1, club_id=0, country="England", tier=1, games=80, pts_above_exp_per_game=0.3, gd_above_exp_per_game=0.2, start="2020-08-10", end="2022-05-20", ppg=2.0, expected_ppg=1.7,
                            op_even=0.3, op_odd=0.3, interim_inside_spell=False, joint_games=0, pts_above_exp_shrunk=0.19),
                       dict(spell_id=2, manager_id=2, club_id=100, country="England", tier=2, games=120, pts_above_exp_per_game=-0.1, gd_above_exp_per_game=-0.1, start="2020-08-10", end="2022-05-20", ppg=1.2, expected_ppg=1.3,
                            op_even=-0.1, op_odd=-0.1, interim_inside_spell=False, joint_games=0, pts_above_exp_shrunk=-0.07),
                       dict(spell_id=3, manager_id=2, club_id=101, country="England", tier=2, games=5, pts_above_exp_per_game=1.0, gd_above_exp_per_game=1.0, start="2019-02-01", end="2019-03-01", ppg=2.0, expected_ppg=1.0,
                            op_even=1, op_odd=1, interim_inside_spell=True, joint_games=0, pts_above_exp_shrunk=0.1)])
    comp = pd.DataFrame([dict(spell_id=1, manager_id=1, club_id=0, country="England", tier=1, n=80, start="2020-08-10", end="2022-05-20", interim=False, total=0.3, budget=0.1, selection=0.02, coaching=0.18)])
    sq = pd.DataFrame([dict(club_id=0, season=2020, squad_value_eur=5e8, players_counted=25)])
    return {"team_season_ratings": R, "manager_spell_performance": sp, "manager_spell_components": comp, "club_squad_values": sq}


@pytest.fixture()
def client():
    from web import research as RS
    from web.api import clean
    RS._cache.clear()
    T = _db()
    D = types.SimpleNamespace(q=lambda sql: T[sql.split()[-1]].copy(),
                              clubs=lambda: pd.DataFrame({"club_id": list(range(12)) + list(range(100, 112)) + list(range(200, 212)), "canonical_name": [f"C{i}" for i in range(36)]}),
                              managers=lambda: pd.DataFrame({"manager_id": [1, 2], "canonical_name": ["Alpha", "Beta"]}))
    # per-match history for the as-of candidate rebuild: manager 1 at club 0 (tier 1, +0.3 a game), manager 2 at club 100 (tier 2, -0.1)
    dates1 = pd.date_range("2020-08-10", "2022-05-20", periods=80); dates2 = pd.date_range("2020-08-10", "2022-05-20", periods=120)
    RS._cache["matches"] = pd.concat([pd.DataFrame(dict(manager_id=1, spell_id=1, club_id=0, country="England", tier=1, season=[d.year if d.month >= 7 else d.year - 1 for d in dates1], match_date=dates1, op=0.3)),
                                      pd.DataFrame(dict(manager_id=2, spell_id=2, club_id=100, country="England", tier=2, season=[d.year if d.month >= 7 else d.year - 1 for d in dates2], match_date=dates2, op=-0.1))])
    for k in ("windows", "level", "style", "phase"): RS._cache[k] = None
    app = FastAPI(); RS.register(app, D, clean)
    yield TestClient(app)
    RS._cache.clear()


def test_math_helpers():
    from web.research import ppg_vs, strength_for, post
    field = np.zeros(10)
    assert abs(ppg_vs(0.0, field, 0.35) - 1.37) < 0.1                       # an average side gets about an average points rate
    r = strength_for(2.0, field, 0.35); assert abs(ppg_vs(r, field, 0.35) - 2.0) < 1e-3
    est, sd = post(0.3, 46); assert abs(est - 0.15) < 0.01 and sd < 0.178    # k = 46 games -> half the raw value
    assert post(0.5, 0) == (0.0, 0.178)


def test_endpoints(client):
    st = client.get("/api/research/status").json(); assert st["team_season_ratings"] == 72
    m = client.get("/api/research/manager/1").json()
    assert m["career"]["games"] == 80 and m["career"]["coaching"] is not None and m["spells"][0]["budget"] == 0.1
    m2 = client.get("/api/research/manager/2").json(); assert len(m2["spells"]) == 1      # stand-in spell left out
    c = client.get("/api/research/club/0").json(); assert c["available"] and c["seasons"][0]["squad_value"] == 5e8
    lg = client.get("/api/research/leagues?s0=2020&s1=2021").json()
    assert lg["leagues"][0]["league"] == "Premier League" and lg["leagues"][0]["rel"] == 0
    tr = client.get("/api/research/translate?country=England&tier=2&season=2021&ppg=1.8").json()
    same = [x for x in tr["results"] if x["same"]][0]; up = [x for x in tr["results"] if x["league"] == "Premier League"][0]
    assert abs(same["ppg"] - 1.8) < 0.02 and up["ppg"] < 1.8
    assert client.get("/api/research/translate?country=England&tier=2&season=2021&ppg=4").status_code == 400
    assert client.get("/api/research/translate?country=England&tier=3&season=2021&ppg=1").status_code == 404
    rk = client.get("/api/research/rankings?min_games=50").json(); assert [r["name"] for r in rk["rows"]] == ["Alpha", "Beta"]
    s = client.get("/api/research/season/0/2021").json(); assert s["available"] and 0 < s["expected_ppg"] < 3
    h = client.get("/api/research/hire?cid=101&season=2021&min_games=20&pool=any&realism=all&avail=any").json()
    assert h["available"] and {r["name"] for r in h["rows"]} == {"Alpha", "Beta"} and h["decision_date"] == "2021-08-01"
    games = {r["name"]: r["games"] for r in h["rows"]}; assert games["Alpha"] < 80 and games["Beta"] < 120      # only matches before the decision date
    st = {r["name"]: r["status"] for r in h["rows"]}; assert st["Alpha"] == "bigger"            # still in charge of tier-1 club 0 on 1 Aug 2021
    dflt = client.get("/api/research/hire?cid=101&season=2021&min_games=20&pool=any").json()   # default: out of work or at a smaller club
    assert "Alpha" not in {r["name"] for r in dflt["rows"]} and dflt["avail"] == "free_or_smaller"
    br = client.get("/api/research/hire?cid=101&season=2021&min_games=20&pool=any&realism=all&avail=any&brief=record:3&sort=brief").json()
    assert br["brief_weights"] == {"record": 3} and [r["name"] for r in br["rows"]][0] == "Alpha" and br["rows"][0]["brief"] == 100
    young = client.get("/api/research/hire?cid=101&season=2021&min_games=20&pool=any&realism=all&avail=any&max_age=30").json()
    assert young["candidates"] == 0 or all(r["age"] is None or r["age"] <= 30 for r in young["rows"])
    early = client.get("/api/research/hire?cid=100&season=2020&min_games=1&pool=any&realism=all&avail=any").json()                       # 1 Aug 2020: no history yet
    assert early["available"] is False and "No manager history" in early["reason"]
    assert h["view"] == "rating" and h["tier"] == 2 and set(h["rows"][0]["why"]) == {"record", "experience", "path"}
    assert h["rows"][0]["pts19_lo"] < h["rows"][0]["pts19"] < h["rows"][0]["pts19_hi"]
    hs = client.get("/api/research/hire?cid=100&season=2021&min_games=20&pool=any&view=squad&realism=all&avail=any").json(); assert hs["view"] == "rating"     # squad view: top flights only
    t1 = client.get("/api/research/hire?cid=1&season=2021&min_games=20&pool=any&view=squad&realism=all&avail=any").json()
    assert t1["view"] == "squad" and {r["name"]: r["step_up"] for r in t1["rows"]} == {"Alpha": False, "Beta": True}
    b = client.get("/api/research/hire?cid=0&season=2021&min_games=20&pool=any&situation=bottom&realism=all&avail=any").json()
    assert b["situation"] == "bottom" and b["decision_date"] == "2021-12-01"
    assert "Alpha" in b["incumbent"] and "Alpha" not in {r["name"] for r in b["rows"]}      # club 0's own manager at 1 Dec 2021 is left out


def test_missing_tables():
    from web import research as RS
    from web.api import clean
    RS._cache.clear()
    def q(sql): raise RuntimeError("no such table")
    D = types.SimpleNamespace(q=q, clubs=lambda: pd.DataFrame(columns=["club_id", "canonical_name"]), managers=lambda: pd.DataFrame(columns=["manager_id", "canonical_name"]))
    app = FastAPI(); RS.register(app, D, clean); c = TestClient(app)
    for u in ("/api/research/manager/1", "/api/research/club/1", "/api/research/leagues", "/api/research/rankings", "/api/research/translate/options"):
        assert c.get(u).json()["available"] is False, u
    RS._cache.clear()
