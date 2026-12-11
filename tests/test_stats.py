import pandas as pd
from analytics.stats import prep, summarize, grouped, standings, win_points
def mk(rows): return pd.DataFrame(rows, columns=["match_id","manager_id","club_id","confidence","date","season","tier","country","home","gf","ga"]).assign(date=lambda d: pd.to_datetime(d.date))
def test_summary_numbers():
    d = prep(mk([(1,1,1,"HIGH","2000-01-01",2000,1,"England",True,2,0),(2,1,1,"HIGH","2000-01-08",2000,1,"England",False,1,1),(3,1,1,"MEDIUM","2000-01-15",2000,1,"England",True,0,3),(4,1,1,"LOW","2000-01-22",2000,1,"England",True,1,0)]))
    s = summarize(d)
    assert (s["matches"], s["wins"], s["draws"], s["losses"]) == (4, 2, 1, 1)
    assert s["goals_for"] == 4 and s["goals_against"] == 4 and s["goal_diff"] == 0
    assert abs(s["ppg"] - 7/4) < 1e-9 and abs(s["win_pct"] - 50) < 1e-9 and (s["high"], s["medium"], s["low"]) == (2, 1, 1)
def test_grouped_has_keys():
    d = prep(mk([(1,1,1,"HIGH","2000-01-01",2000,1,"England",True,2,0),(2,1,2,"HIGH","2001-01-01",2001,2,"England",True,0,2)]))
    g = grouped(d, "tier"); assert list(g.tier) == [1, 2] and list(g.wins) == [1, 0]
def test_standings_and_points():
    m = pd.DataFrame({"season":[2000]*2,"tier":[1]*2,"home_id":[1,2],"away_id":[2,1],"hs":[1,1],"as_":[0,1]})
    t = standings(m, 2000, 1, 3); assert list(t.club) == [1, 2] and list(t.points) == [4, 1]
    assert win_points("England", 1990) == 3 and win_points("Italy", 1990) == 2


def test_takeovers():
    import itertools, pandas as pd
    from analytics.stats import takeovers
    clubs = list(range(1, 9)); rows = []; d = pd.Timestamp("2005-08-01"); i = 0
    for h, a in itertools.permutations(clubs, 2):        # complete double round robin; club 1 wins everything, club 8 loses everything
        gh, ga = (3, 0) if h == 1 else (0, 3) if a == 1 else (0, 2) if h == 8 else (2, 0) if a == 8 else (1, 1)
        rows.append(dict(date=d + pd.Timedelta(days=i), season=2005, tier=1, country="England", home_id=h, away_id=a, hs=gh, as_=ga)); i += 1
    m = pd.DataFrame(rows)
    fin = pd.DataFrame(dict(club_id=clubs, season=2005, tier=1, country="England", position=[1, 2, 3, 4, 5, 6, 7, 8], n_clubs=8))
    c8 = m[(m.home_id == 8) | (m.away_id == 8)].sort_values("date").reset_index(drop=True); t = []
    for k, r in c8.iterrows():                            # club 8: manager 10 for its first 6 matches, manager 11 afterwards
        gf, ga = (r.hs, r.as_) if r.home_id == 8 else (r.as_, r.hs)
        t.append(dict(club_id=8, season=2005, tier=1, date=r.date, manager_id=10 if k < 6 else 11, gf=gf, ga=ga))
    tm = pd.DataFrame(t)
    out = takeovers(tm, m, fin, 11); assert len(out) == 1
    r = out.iloc[0]; assert r.played_before == 6 and r.final_position == 8 and r.matches_managed == len(c8) - 6
    assert takeovers(tm, m, fin, 10).empty                       # started the season there -> not a takeover
    assert takeovers(tm[tm.manager_id == 11], m, fin, 11).empty  # previous match unattributed (coverage gap) -> not a takeover
