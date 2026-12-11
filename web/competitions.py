"""Competitions tab: every competition with its winners per season, searchable, and a season page with the knockout bracket and group tables."""
import numpy as np, pandas as pd
from fastapi import HTTPException
from analytics import bracket as B
from web.research import LEAGUE

_cache = {}

def label(y): return f"{y}-{str(y + 1)[2:]}"

def register(app, D, clean):
    def comps():
        c = D.q("SELECT competition_id AS comp_id, competition_name AS name, country, competition_type AS ctype, historical_division_level AS tier FROM competitions")
        # leagues by their real names ("Premier League", not "England league, tier 1")
        lg = c.ctype == "league"
        c.loc[lg, "name"] = [LEAGUE.get((co, int(t)), n) if pd.notna(t) else n for co, t, n in zip(c[lg].country, c[lg].tier, c[lg].name)]
        return c

    def trophy_rows():
        t = D.trophies()
        if t.empty: return t
        t = t[(t.ctype != "league") | (t.tier == 1)].copy()
        t = t.sort_values(["comp_id", "season", "trophy_id"]).drop_duplicates(["comp_id", "season"])
        if "fill" not in _cache: _cache["fill"] = fill_managers(t)
        return _cache["fill"]

    def fill_managers(t):
        """Winners with no manager on record: use the manager in charge of the winning club for most of its matches from March to the
        end of that season (high, medium or verified attributions only). Marked manager_source = "matches"."""
        t = t.copy(); t["manager_source"] = np.where(t.manager.notna(), "record", None)
        miss = t.manager.isna() & t.club_id.notna()
        if not miss.any(): return t
        tmx = D.team_matches()
        tmx = tmx[tmx.manager_id.notna() & tmx.confidence.isin(["VERIFIED", "HIGH", "MEDIUM"])][["club_id", "date", "manager_id", "manager"]].copy()
        tmx["date"] = pd.to_datetime(tmx.date)
        by = {k: g for k, g in tmx.groupby("club_id")}
        for i in t.index[miss]:
            g = by.get(t.at[i, "club_id"])
            if g is None: continue
            y = int(t.at[i, "season"]); g = g[(g.date >= f"{y + 1}-03-01") & (g.date <= f"{y + 1}-06-30")]
            if len(g) < 3: continue
            top = g.groupby(["manager_id", "manager"]).size().sort_values().index[-1]
            t.at[i, "manager_id"], t.at[i, "manager"], t.at[i, "manager_source"] = top[0], top[1], "matches"
        return t

    def match_seasons():
        m = D.cup_matches()
        if m.empty: return {}
        return {(int(k[0]), int(k[1])): len(g) for k, g in m.groupby(["comp_id", "season"])}

    @app.get("/api/competitions")
    def competitions():
        """One row per competition, plus every (competition, season) with its winner, for the searchable index."""
        c = comps(); t = trophy_rows(); ms = match_seasons(); rows = []
        win = {(int(r.comp_id), int(r.season)): r for r in t.itertuples()} if len(t) else {}
        keys = set(win) | set(ms)
        keep = {int(r.comp_id) for r in c.itertuples() if r.ctype != "league" or any(k[0] == r.comp_id for k in keys)}
        info = {int(r.comp_id): r for r in c.itertuples()}
        for (cid, y) in sorted(keys, key=lambda k: (-k[1], k[0])):
            if cid not in info: continue
            k = info[cid]; w = win.get((cid, y))
            if k.ctype == "league" and k.tier != 1: continue
            rows.append(dict(comp_id=cid, competition=k.name, country=k.country, ctype=k.ctype, season=y, label=label(y), winner=getattr(w, "club", None), winner_id=getattr(w, "club_id", None),
                             manager=getattr(w, "manager", None), manager_id=getattr(w, "manager_id", None), matches=ms.get((cid, y), 0)))
        comp_list = []
        for cid in sorted({r["comp_id"] for r in rows}):
            rs = [r for r in rows if r["comp_id"] == cid]; k = info[cid]
            comp_list.append(dict(comp_id=cid, name=k.name, country=k.country, ctype=k.ctype, first=min(r["season"] for r in rs), last=max(r["season"] for r in rs),
                                  winners=sum(1 for r in rs if r["winner"]), with_matches=sum(1 for r in rs if r["matches"])))
        order = {"continental": 0, "domestic_cup": 1, "league_cup": 2, "super_cup": 3, "league": 4}
        comp_list.sort(key=lambda x: (order.get(x["ctype"], 9), x["country"] if isinstance(x["country"], str) else "", x["name"]))
        return clean(dict(competitions=comp_list, rows=rows))

    def info_for(cid):
        c = comps(); r = c[c.comp_id == cid]
        if r.empty: raise HTTPException(404, "No such competition")
        return r.iloc[0]

    def bracket_for(cid, season):
        key = (cid, season)
        if key not in _cache:
            m = D.cup_matches(); m = m[(m.comp_id == cid) & (m.season == season)]
            _cache[key] = B.build(m) if len(m) else None
        return _cache[key]

    def club_ladder(cid, season, club_id):
        """Round ladder for one club in one competition season: labels, the index it reached and how its run ended."""
        res = bracket_for(cid, season)
        if res is None: return None
        r = B.club_result(res, club_id)
        if r is None: return None
        grp = res["groups"][0]["name"] if res["groups"] else None
        if grp and len(res["groups"]) > 1: grp = "Group stage"
        labels = ([grp] if grp else []) + [x["label"] for x in res["rounds"]]
        off = 1 if grp else 0
        node = next((n for n in res["nodes"] if n["id"] == r["node"]), None) if r["node"] is not None else None
        idx = (off + node["round"]) if node else 0
        played = sorted({off + n["round"] for n in res["nodes"] if any(t["club_id"] == club_id for t in n["teams"])} |
                        ({0} if grp and any(x["club_id"] == club_id for g in res["groups"] for x in g["rows"]) else set()))
        status, txt = r["status"], r["text"]
        k = comps(); nm = k.loc[k.comp_id == cid, "name"]
        if len(nm) and str(nm.iloc[0]).endswith("qualifying") and status == "unknown" and idx == len(labels) - 1:
            status, txt = "winner", "Qualified (won the last qualifying round)"
        return dict(labels=labels, index=idx, played=played, status=status, text=txt, stage=r["stage"])
    app.state.club_ladder = club_ladder

    @app.get("/api/competition/{cid}")
    def competition(cid: int):
        k = info_for(cid); t = trophy_rows(); t = t[t.comp_id == cid] if len(t) else t; ms = match_seasons()
        seasons = sorted({int(x) for x in t.season} | {y for (c, y) in ms if c == cid}, reverse=True)
        win = {int(r.season): r for r in t.itertuples()} if len(t) else {}
        out = []
        for y in seasons:
            w = win.get(y); runner = None; score = None; fw = None
            res = bracket_for(cid, y) if ms.get((cid, y)) else None
            if res and res["final"] is not None:
                n = next(n for n in res["nodes"] if n["id"] == res["final"]); lo = next((x for x in n["teams"] if x["win"] is False), None); hi = next((x for x in n["teams"] if x["win"]), None)
                if lo and hi:
                    fw = (hi["club_id"], hi["name"]); runner = lo["name"]; score = f"{hi['goals']}-{lo['goals']}" + (" (pens)" if n["pens"] else " (a.e.t.)" if n["aet"] else "")
            out.append(dict(season=y, label=label(y), winner=getattr(w, "club", None) or (fw[1] if fw else None), winner_id=getattr(w, "club_id", None) or (fw[0] if fw else None), manager=getattr(w, "manager", None), manager_id=getattr(w, "manager_id", None),
                            runner_up=runner, final_score=score, matches=ms.get((cid, y), 0), source=getattr(w, "source", None)))
        clubs = pd.Series([r["winner"] for r in out if r["winner"]]).value_counts()
        mans = pd.Series([r["manager"] for r in out if r["manager"]]).value_counts()
        return clean(dict(info=dict(comp_id=cid, name=k["name"], country=k.country, ctype=k.ctype), seasons=out,
                          top_clubs=[dict(name=n, titles=int(v)) for n, v in clubs.head(10).items()], top_managers=[dict(name=n, titles=int(v)) for n, v in mans.head(10).items()]))

    @app.get("/api/competition/{cid}/season/{season}")
    def competition_season(cid: int, season: int, club: int | None = None):
        k = info_for(cid); t = trophy_rows(); t = t[(t.comp_id == cid) & (t.season == season)] if len(t) else t
        w = t.iloc[0] if len(t) else None
        res = bracket_for(cid, season) if k.ctype != "league" else None
        ms = match_seasons(); seasons = sorted({int(x) for x in trophy_rows().query("comp_id == @cid").season} | {y for (c, y) in ms if c == cid}) if len(trophy_rows()) else sorted(y for (c, y) in ms if c == cid)
        lg = None
        if k.ctype == "league":
            # results by club from stored matches; no points or positions: official deductions and tie-break rules are not in the data
            F = D.finishes(); F = F[(F.competition_id == cid) & (F.season == season)].copy()
            F["gd"] = F.goals_for - F.goals_against; F = F.sort_values(["wins", "gd", "goals_for"], ascending=False)
            lg = [dict(club_id=int(x.club_id), club=x.club, played=int(x.played), wins=int(x.wins), draws=int(x.draws), losses=int(x.losses), gf=int(x.goals_for), ga=int(x.goals_against), gd=int(x.gd)) for x in F.itertuples()]
        result = None; fin = None
        if club is not None and res: result = B.club_result(res, club)
        if w is None and res and res["final"] is not None:
            n = next(n for n in res["nodes"] if n["id"] == res["final"]); hi = next((x for x in n["teams"] if x["win"]), None)
            fin = dict(club=hi["name"], club_id=hi["club_id"], manager=None, manager_id=None, source="final in match data") if hi else None
        return clean(dict(info=dict(comp_id=cid, name=k["name"], country=k.country, ctype=k.ctype, season=season, label=label(season), prev=max([y for y in seasons if y < season], default=None), next=min([y for y in seasons if y > season], default=None)),
                          winner=fin if w is None else dict(club=w.club, club_id=int(w.club_id), manager=w.manager, manager_id=None if pd.isna(w.manager_id) else int(w.manager_id), source=w.source),
                          bracket=res, league=lg, result=result, has_matches=res is not None))
