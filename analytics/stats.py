"""Manager statistics. Pure pandas. Points: 3 for a win, 1 for a draw (conventional), as the brief specifies for PPG.
Input frame (one row per team-match attributed to a manager): match_id, club_id, manager_id, confidence, date, season, tier, country, home (bool), gf, ga."""
import pandas as pd

CONF_RANK = {"UNKNOWN": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "VERIFIED": 4}

def prep(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    d["res"] = (d.gf > d.ga).map({True: "W", False: ""}) + ((d.gf == d.ga).map({True: "D", False: ""})) + ((d.gf < d.ga).map({True: "L", False: ""}))
    d["pts"] = d.res.map({"W": 3, "D": 1, "L": 0})
    return d

def summarize(d: pd.DataFrame) -> dict:
    n = len(d)
    if n == 0: return dict(matches=0)
    w, dr, l = (d.res == "W").sum(), (d.res == "D").sum(), (d.res == "L").sum()
    gf, ga = int(d.gf.sum()), int(d.ga.sum())
    return dict(matches=n, wins=int(w), draws=int(dr), losses=int(l), win_pct=100 * w / n, draw_pct=100 * dr / n, loss_pct=100 * l / n,
                goals_for=gf, goals_against=ga, goal_diff=gf - ga, ppg=d.pts.sum() / n, avg_goals=(gf + ga) / n,
                verified=int((d.confidence == "VERIFIED").sum()), high=int((d.confidence == "HIGH").sum()), medium=int((d.confidence == "MEDIUM").sum()), low=int((d.confidence == "LOW").sum()),
                **odds_summary(d))

def odds_summary(d: pd.DataFrame) -> dict:
    """Points against the bookmakers' pre-match expectation (only matches that have odds). xpts = 3 x P(win) + P(draw)."""
    if "xpts" not in d: return {}
    o = d[d.xpts.notna()]
    if not len(o): return dict(odds_matches=0)
    return dict(odds_matches=int(len(o)), ppg_odds=float(o.pts.mean()), xppg=float(o.xpts.mean()), vs_odds=float(o.pts.mean() - o.xpts.mean()))

def grouped(d: pd.DataFrame, by) -> pd.DataFrame:
    rows = []
    for k, g in d.groupby(by):
        s = summarize(g); s.update(dict(zip(by if isinstance(by, list) else [by], k if isinstance(k, tuple) else (k,)))); rows.append(s)
    out = pd.DataFrame(rows)
    return out[[c for c in (by if isinstance(by, list) else [by])] + [c for c in out.columns if c not in (by if isinstance(by, list) else [by])]] if len(out) else out

def reliability(s: dict) -> str:
    """Human-readable data-quality note shown next to statistics."""
    n = s.get("matches", 0)
    if n == 0: return "No attributed matches."
    parts = [f"{s[k]:,} {k}" for k in ("verified", "high", "medium", "low") if s.get(k, 0)]
    note = "Matches by attribution level: " + ", ".join(parts)
    if n < 30: note += ". Small sample (under 30 matches)"
    if s["low"] / n > 0.2: note += ". Over 20% low-confidence: treat with caution"
    return note

def career_span(d: pd.DataFrame):
    return None if d.empty else (d.date.min(), d.date.max(), (d.date.max() - d.date.min()).days / 365.25)

def standings(m: pd.DataFrame, season: int, tier: int, win_pts: int) -> pd.DataFrame:
    """Approximate league table from results. m: date, season, tier, home_id, away_id, hs, as_. Tie-break: points, goal diff, goals for (head-to-head not applied)."""
    x = m[(m.season == season) & (m.tier == tier)]
    h = x.assign(club=x.home_id, gf=x.hs, ga=x.as_); a = x.assign(club=x.away_id, gf=x.as_, ga=x.hs)
    t = pd.concat([h, a])
    t["w"] = (t.gf > t.ga).astype(int); t["d"] = (t.gf == t.ga).astype(int); t["l"] = (t.gf < t.ga).astype(int)
    g = t.groupby("club").agg(played=("gf", "size"), wins=("w", "sum"), draws=("d", "sum"), losses=("l", "sum"), gf=("gf", "sum"), ga=("ga", "sum")).reset_index()
    g["gd"] = g.gf - g.ga; g["points"] = g.wins * win_pts + g.draws
    g = g.sort_values(["points", "gd", "gf"], ascending=False).reset_index(drop=True); g["position"] = g.index + 1
    return g

# Season (start year) from which a win is worth 3 points, per country. ASSUMPTION - not verified against a source; shown in the UI.
THREE_POINT_FROM = {"England": 1981, "Italy": 1994, "France": 1994, "Spain": 1995, "Germany": 1995,
                  "Scotland": 1994, "Netherlands": 1995, "Belgium": 1995, "Portugal": 1995, "Turkey": 1987, "Greece": 1992}
def win_points(country: str, season: int) -> int:
    return 3 if season >= THREE_POINT_FROM.get(country, 1995) else 2


def takeovers(tm: pd.DataFrame, m: pd.DataFrame, fin: pd.DataFrame, manager_id: int) -> pd.DataFrame:
    """Mid-season arrivals of one manager, with the club's league position before his first game vs its final position.
    tm: attributed team-matches already filtered to the accepted confidence levels (club_id, season, tier, date, manager_id, gf, ga; unattributed rows must be dropped by the caller
        but the club's full fixture list is taken from m). m: all matches (date, season, tier, country, home_id, away_id, hs, as_). fin: derived final tables (club_id, season, tier, position, n_clubs).
    A takeover = the manager's first attributed league match of the season came after the club had already played, AND the previous match of the club is attributed to someone else
    (so a gap in manager coverage is never mistaken for a takeover). Only seasons with a derived final table are returned. position_before uses points, goal difference, goals for (approximate tie-break)."""
    mine = tm[tm.manager_id == manager_id]; rows = []
    if mine.empty or fin.empty: return pd.DataFrame()
    for (club, season, tier), g in mine.groupby(["club_id", "season", "tier"]):
        f = fin[(fin.club_id == club) & (fin.season == season) & (fin.tier == tier)]
        if f.empty: continue
        first = g.date.min()
        country = f.country.iat[0]; lg = m[(m.country == country) & (m.season == season) & (m.tier == tier)]
        cm = lg[(lg.home_id == club) | (lg.away_id == club)]
        before = cm[cm.date < first].sort_values("date")
        if before.empty: continue                                           # he started the season with the club
        prev = tm[(tm.club_id == club) & (tm.date == before.date.iat[-1])]
        if prev.empty or (prev.manager_id == manager_id).any(): continue   # previous match unattributed (coverage gap) or already his
        wp = win_points(country, season)
        t = standings(lg[lg.date < first], season, tier, wp); r = t[t.club == club]
        if r.empty: continue
        r = r.iloc[0]; after = g[g.date >= first]; n = len(after)
        w = int((after.gf > after.ga).sum()); d_ = int((after.gf == after.ga).sum())
        left = int((cm.date >= first).sum())
        rows.append(dict(season=int(season), club_id=club, tier=int(tier), first_game=first, played_before=int(r.played), position_before=int(r.position), n_clubs=int(f.n_clubs.iat[0]),
                         final_position=int(f.position.iat[0]), places_gained=int(r.position) - int(f.position.iat[0]), ppg_before=r.points / r.played if r.played else float("nan"),
                         ppg_under_manager=(w * wp + d_) / n if n else float("nan"), matches_managed=n, matches_remaining=left))
    return pd.DataFrame(rows).sort_values("first_game") if rows else pd.DataFrame()
