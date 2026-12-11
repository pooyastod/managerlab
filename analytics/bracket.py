"""Knockout brackets and group tables for one cup / European competition season, built only from the stored matches.

Rounds come from the source files ('Round of 16', 'Finals, Quarterfinals', 'Group, Matchday 3', 'Sechzehntelfinale' ...). A tie is every match between the same two
clubs in the same round (two legs, replays). Who won a tie is read from the next round (the club that shows up there advanced); only when no later round exists
is it worked out from the score (aggregate, then away goals, then the shoot-out stored in match_status). Nothing is invented: a tie whose winner cannot be told stays undecided."""
import re
import pandas as pd

KO = {"preliminary round": (0, "Preliminary round"), "sechzehntelfinale": (5, "Round of 32"), "round of 32": (5, "Round of 32"), "playoffs": (5, "Play-offs"),
      "knockout round play-offs": (5, "Play-offs"), "round of 16": (6, "Round of 16"), "quarterfinals": (7, "Quarter-finals"), "semifinals": (8, "Semi-finals"), "final": (9, "Final")}

def stage(rnd):
    """('group', label) for group / league-phase rounds, else ('ko', rank, label)."""
    s = str(rnd or "").strip(); parts = [p.strip() for p in s.split(",")]; p0 = parts[0].lower(); last = parts[-1].lower()
    if p0 in ("group", "league", "league phase") or p0.startswith(("group ", "gruppe")):
        letter = re.search(r"(?:group|gruppe)\s+([A-Z])\b", s, re.I)
        return ("group", ("Group " + letter.group(1).upper()) if letter else ("League phase" if p0.startswith("league") else "Group stage"))
    if p0 == "finals": p0 = last
    if last in KO and p0 != "playoffs": p0 = last
    if p0 in KO: return ("ko",) + KO[p0]
    m = re.fullmatch(r"round (\d+)", p0)
    if m: return ("ko", int(m.group(1)) / 10, f"Round {m.group(1)}")             # numbered early rounds always come before the named ones
    return ("ko", 5.5, s or "Unknown round")

def _pens(status):
    m = re.search(r"pens\s+(\d+)-(\d+)", str(status or "")); return (int(m.group(1)), int(m.group(2))) if m else None

def _score_winner(g):
    """Fallback winner of a tie from its matches (club id or None)."""
    ids = {g.iloc[0].home_id, g.iloc[0].away_id}; tot = {i: 0 for i in ids}; away = {i: 0 for i in ids}
    for r in g.itertuples():
        tot[r.home_id] += r.hs; tot[r.away_id] += r.as_; away[r.away_id] += r.as_
    a, b = list(ids)
    if tot[a] != tot[b]: return a if tot[a] > tot[b] else b
    last = g.sort_values("date").iloc[-1]; p = _pens(last.match_status)
    if p and p[0] != p[1]: return last.home_id if p[0] > p[1] else last.away_id
    if len(g) > 1 and away[a] != away[b]: return a if away[a] > away[b] else b
    return None

def build(m: pd.DataFrame, win_points=3):
    """m: matches of one competition season with date, round, home_id, away_id, home, away, hs, as_, match_status."""
    m = m.copy(); m = m[m.hs.notna() & m.as_.notna()]
    if m.empty: return dict(rounds=[], nodes=[], groups=[], slots=0, final=None)
    st = m["round"].map(stage); m["kind"] = [x[0] for x in st]; m["rk"] = [x[1] if x[0] == "ko" else None for x in st]; m["lab"] = [x[2] if x[0] == "ko" else x[1] for x in st]
    ko = m[m.kind == "ko"]; gr = m[m.kind == "group"]
    names = {**dict(zip(m.home_id, m.home)), **dict(zip(m.away_id, m.away))}
    order = sorted({(r, l) for r, l in zip(ko.rk, ko.lab)}); ridx = {x: i for i, x in enumerate(order)}
    rounds = [dict(key=l, label=l, rank=r) for r, l in order]
    ties = []
    for (r, l), g in ko.groupby(["rk", "lab"]):
        for _, t in g.groupby(g.apply(lambda x: frozenset((x.home_id, x.away_id)), axis=1)):
            t = t.sort_values("date"); ties.append(dict(id=len(ties), r=ridx[(r, l)], g=t, teams=[int(t.iloc[0].home_id), int(t.iloc[0].away_id)], date=t.date.min()))
    by_round = {}
    for t in ties: by_round.setdefault(t["r"], []).append(t)
    for t in ties:
        t["parent"] = None; t["winner"] = None; found = {}
        for j in sorted(k for k in by_round if k > t["r"]):
            for u in by_round[j]:
                for c in t["teams"]:
                    if c in u["teams"] and c not in found: found[c] = u
            if found: break
        if len(found) == 1: c, u = next(iter(found.items())); t["winner"] = c; t["parent"] = u["id"]
        else: t["winner"] = _score_winner(t["g"]) if len(found) == 0 or True else None
        if t["winner"] is not None and t["parent"] is None:
            for j in sorted(k for k in by_round if k > t["r"]):
                u = next((u for u in by_round[j] if t["winner"] in u["teams"]), None)
                if u: t["parent"] = u["id"]; break
    kids = {t["id"]: [] for t in ties}
    for t in ties:
        if t["parent"] is not None: kids[t["parent"]].append(t["id"])
    byid = {t["id"]: t for t in ties}; slot = [0.0]
    def place(i):
        cs = sorted(kids[i], key=lambda k: (byid[k]["date"], k))
        if not cs: byid[i]["y"] = slot[0]; slot[0] += 1; return
        for c in cs: place(c)
        byid[i]["y"] = sum(byid[c]["y"] for c in cs) / len(cs)
    roots = sorted([t for t in ties if t["parent"] is None], key=lambda t: (-t["r"], t["date"], t["id"]))
    for t in roots: place(t["id"]); slot[0] += 0.6
    nodes = []
    for t in ties:
        g = t["g"]; legs = [dict(date=str(x.date)[:10], home=x.home, away=x.away, hs=int(x.hs), as_=int(x.as_), status=x.match_status) for x in g.itertuples()]
        tot = {c: 0 for c in t["teams"]}
        for x in g.itertuples(): tot[int(x.home_id)] += int(x.hs); tot[int(x.away_id)] += int(x.as_)
        last = g.iloc[-1]; p = _pens(last.match_status); aet = "a.e.t" in str(last.match_status).lower() or "AET" in str(last.match_status)
        two = len(g) > 1
        teams = []
        for c in t["teams"]:
            row = dict(club_id=c, name=names[c], goals=tot[c], win=(None if t["winner"] is None else bool(c == t["winner"])))
            if p and not two: row["pens"] = p[0] if int(last.home_id) == c else p[1]
            teams.append(row)
        nodes.append(dict(id=t["id"], round=t["r"], y=round(t["y"], 3), parent=t["parent"], teams=teams, legs=legs, two_legs=two, aet=bool(aet), pens=bool(p), date=str(t["date"])[:10]))
    final = next((n for n in nodes if rounds and rounds[n["round"]]["label"] == "Final"), None)
    # group stage / league phase tables: groups are the connected sets of clubs that played each other
    groups = []
    if len(gr):
        par = {}
        def f(x):
            while par.setdefault(x, x) != x: par[x] = par[par[x]]; x = par[x]
            return x
        for r in gr.itertuples(): par[f(int(r.home_id))] = f(int(r.away_id))
        comps = {}
        for c in {int(x) for x in pd.concat([gr.home_id, gr.away_id])}: comps.setdefault(f(c), []).append(c)
        for cl in comps.values():
            sub = gr[gr.home_id.isin(cl)]; tab = {c: dict(club_id=c, club=names[c], p=0, w=0, d=0, l=0, gf=0, ga=0, pts=0) for c in cl}
            for r in sub.itertuples():
                for c, a, b in ((int(r.home_id), r.hs, r.as_), (int(r.away_id), r.as_, r.hs)):
                    x = tab[c]; x["p"] += 1; x["gf"] += int(a); x["ga"] += int(b)
                    if a > b: x["w"] += 1; x["pts"] += win_points
                    elif a == b: x["d"] += 1; x["pts"] += 1
                    else: x["l"] += 1
            rows = sorted(tab.values(), key=lambda x: (-x["pts"], -(x["gf"] - x["ga"]), -x["gf"]))
            for i, x in enumerate(rows): x["pos"] = i + 1; x["gd"] = x["gf"] - x["ga"]
            lab = sub.lab.mode().iloc[0] if len(sub) else "Group"
            groups.append(dict(name=lab, rows=rows))
        groups.sort(key=lambda g: (g["name"] == "Group stage", g["name"]))
        if len(groups) > 1 and all(g["name"] == "Group stage" for g in groups):
            for i, g in enumerate(groups): g["name"] = f"Group {i + 1}"
    return dict(rounds=rounds, nodes=nodes, groups=groups, slots=round(slot[0], 2), final=final["id"] if final else None)

def club_result(res, club_id, complete_hint=True):
    """Where a club's run ended in this competition season: dict(status winner|out|unknown, stage, node)."""
    mine = [n for n in res["nodes"] if any(t["club_id"] == club_id for t in n["teams"])]
    if mine:
        n = max(mine, key=lambda n: (n["round"], n["date"])); me = next(t for t in n["teams"] if t["club_id"] == club_id); lab = res["rounds"][n["round"]]["label"]
        if me["win"] is True and lab == "Final": return dict(status="winner", stage="Final", node=n["id"], text="Winner")
        if me["win"] is False: return dict(status="out", stage=lab, node=n["id"], text=("Lost the final" if lab == "Final" else f"Out in {lab}" if lab.startswith("Round ") and lab[6:7].isdigit() else f"Out in the {lab.lower()}"))
        if me["win"] is True: return dict(status="unknown", stage=lab, node=n["id"], text=f"Won {lab if lab.startswith('Round ') else 'the ' + lab.lower()}; later rounds not in the data")
        return dict(status="unknown", stage=lab, node=n["id"], text=f"Reached {lab if lab.startswith('Round ') else 'the ' + lab.lower()}")
    for g in res["groups"]:
        if any(x["club_id"] == club_id for x in g["rows"]):
            if res["nodes"]: return dict(status="out", stage=g["name"], node=None, text="Out in the league phase" if g["name"] == "League phase" else "Out in the group stage")
            return dict(status="unknown", stage=g["name"], node=None, text="Played the group stage; knockout rounds not in the data")
    return None
