"""managerlab hiring simulator: who would the data have suggested hiring?

Shows precomputed rankings (data/rankings.parquet) built by build_rankings.py from the managerlab project:
https://github.com/pooyastod/managerlab
"""
import pathlib
import gradio as gr
import pandas as pd

try:                                   # Hugging Face ZeroGPU hardware refuses to start without one @spaces.GPU function;
    import spaces                      # this app needs no GPU, so the function below is never called
    @spaces.GPU
    def _unused_gpu_hook():
        return None
except ImportError:
    pass

HERE = pathlib.Path(__file__).resolve().parent
D = HERE / "data" if (HERE / "data" / "scenarios.parquet").exists() else HERE   # data/ or next to app.py
S = pd.read_parquet(D / "scenarios.parquet")
W = pd.read_parquet(D / "rankings.parquet")

SIT = {"Pre-season (1 August)": "pre", "Mid-season (1 December)": "mid"}
AVAIL = {"Anyone": "any", "Free or at a smaller club": "free_or_smaller", "Free only": "free"}
STATUS = {"free": "free", "smaller": "at a smaller club", "bigger": "at a bigger club"}

LEAGUES = sorted(S.league.unique(), key=lambda l: (l != "Premier League", l))
SEASONS = sorted(S.label.unique(), reverse=True)


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def clubs_for(league, season):
    c = sorted(S[(S.league == league) & (S.label == season)].club.unique())
    return gr.update(choices=c, value=("Manchester United" if "Manchester United" in c else (c[0] if c else None)))


def ranking(league, season, club, situation, avail):
    sit = SIT[situation]
    s = S[(S.league == league) & (S.label == season) & (S.club == club) & (S.situation == sit)]
    if s.empty:
        return "No list for this choice (the data may end before this decision date).", pd.DataFrame()
    s = s.iloc[0]
    w = W[(W.club_id == s.club_id) & (W.season == s.season) & (W.situation == sit)].sort_values("rank")
    if avail != "Anyone" and w.status.notna().any():
        keep = {"free_or_smaller": ["free", "smaller"], "free": ["free"]}[AVAIL[avail]]
        w = w[w.status.isin(keep)]
    w = w.head(25)
    out = pd.DataFrame({
        "#": range(1, len(w) + 1),
        "Manager": w.name.values,
        "Age": w.age.round(0).astype("Int64").values,
        "Games": w.games.values,
        "Record": [f"{v:+.2f}" for v in w.track],
        "Pts above exp., first 19": [f"{v:+.1f}" for v in w.pts19],
        "80% range": [f"{lo:+.0f} to {hi:+.0f}" for lo, hi in zip(w.pts19_lo, w.pts19_hi)],
        "Band": w.band.values,
        "Last club": [f"{c} ({l})" if c else l for c, l in zip(w.last_club, w.last_league)],
        "Available": [STATUS.get(v, "not known") for v in w.status],
    })
    pos = f", {ordinal(int(s.position))} of {int(s.clubs_in_league)} after {int(s.games_played)} games" if pd.notna(s.position) and s.games_played else ""
    note = (f"**{s.club}, {s.label}**, decision on **{s.decision_date}**{pos}. "
            f"{int(s.candidates)} candidates passed the realistic-level filter.")
    if s.capped:
        note += (" \n⚠️ The data ends before this decision date, so the list uses everything up to the end of the data, "
                 "and who is free or employed can't be told reliably.")
    if avail != "Anyone" and s.capped:
        note += " The availability filter is ignored here."
    return note, out


INTRO = """
# managerlab: who would the data have hired?

Pick a club, a season and a decision point. The list ranks managers by how many points above expectation the model predicts in their **first 19 league games**, using only what was known on that date.

**How to read it.** *Record* is the manager's points per game above expectation before the decision, shrunk towards zero when he has few games. *Pts above exp.* is the predicted points above what the club's strength predicts over his first 19 games, not total points. *Band*: "stands out" means the top fifth of real hires. The gaps between candidates are small: tested on later hires, the model's top fifth beat its bottom fifth by about **2 points over 19 games**. Any single manager's 19-game result is far noisier than that (see the 80% range). Treat the list as a nudge, not a verdict.

**What it doesn't know:** the squad, injuries, tactics and style, a manager's personal qualities, contracts and who was really gettable, the club's structure, and anything that isn't league points. National-team jobs and leagues outside the 18 rated ones are not in the data.
"""

FOOT = """
---
Model: the results-based hiring simulator from [managerlab](https://github.com/pooyastod/managerlab) (method in `docs/03_method.md`, results in `docs/04_results.md`). This demo leaves out every input built from Transfermarkt data and the betting odds, so its numbers can differ slightly from the full app.

Only model output is published here; no match data. Sources, credits and licences: [NOTICE.md](https://github.com/pooyastod/managerlab/blob/main/NOTICE.md). Results include data from engsoccerdata (James P. Curley, non-commercial use), OpenFootball, footballcsv / David Schoch (ODC-By), Wikipedia (CC BY-SA 4.0), Wikidata (CC0) and the team sheets in David Cariboo's Transfermarkt datasets. Built by Pouya Sotoudeh. Non-commercial demo.
"""

# ---------------------------------------------------------------- hot seat (live, rebuilt from Wikipedia)
import datetime as _dt, json as _json, threading as _th, time as _time
import live as LIVE

LIVE_FILE = LIVE.CACHE / "live_state.json"
_live = {"state": None, "running": False, "log": [], "error": None}
REFRESH_HOURS = 24


def _load_saved():
    try:
        _live["state"] = _json.loads(LIVE_FILE.read_text())
    except Exception:
        pass


def _refresh_loop():
    while True:
        st = _live["state"]
        age = None
        if st and st.get("_built"):
            age = (_dt.datetime.now(_dt.timezone.utc) - _dt.datetime.fromisoformat(st["_built"])).total_seconds() / 3600
        if age is None or age >= REFRESH_HOURS:
            _live["running"] = True; _live["log"] = []
            try:
                new = LIVE.build_all(log=lambda *a: _live["log"].append(" ".join(map(str, a))))
                LIVE.CACHE.mkdir(exist_ok=True); LIVE_FILE.write_text(_json.dumps(new))
                _live["state"] = new; _live["error"] = None
            except Exception as e:
                _live["error"] = repr(e)[:300]
            _live["running"] = False
        _time.sleep(1800)


def _pct(x):
    return "" if x is None else f"{100 * x:.0f}%"


def hot_seat(league_name):
    st = _live["state"]
    lg = next((k for k, v in LIVE.LEAGUES.items() if v == league_name), None)
    if not st or lg not in st:
        msg = "Building the season from Wikipedia: the first build takes a few minutes. Press **Refresh** in a moment."
        if _live["log"]: msg += f" ({len(_live['log'])} of {len(LIVE.LEAGUES)} leagues done)"
        if _live["error"]: msg = f"The last update failed: {_live['error']}"
        return msg, pd.DataFrame(), pd.DataFrame()
    d = st[lg]
    if not d or "table" not in d:
        return f"No data for this league right now ({(d or {}).get('error', 'not built')}).", pd.DataFrame(), pd.DataFrame()
    T = pd.DataFrame(d["table"])
    T = T.sort_values("risk5", ascending=False, na_position="last")
    out = pd.DataFrame({
        "Club": T.club, "Manager": [m + (" (caretaker)" if i else "") if m else "" for m, i in zip(T.manager, T.interim)],
        "Pos": T.pos, "Expected pos": T.exp_pos, "Played": T.played, "Pts": T.pts,
        "Pts/game vs exp.": [("" if pd.isna(v) else f"{v:+.2f}") for v in T.get("vs_exp", pd.Series(index=T.index, dtype=float))],
        "Last 5 vs exp.": [("" if pd.isna(v) else f"{v:+.2f}") for v in T.get("last5", pd.Series(index=T.index, dtype=float))],
        "Games in charge": T.get("in_charge", pd.Series(index=T.index)).astype("Int64"),
        "Gone within 5 games": [("caretaker" if i else _pct(r if pd.notna(r) else None)) for r, i in zip(T.get("risk5", pd.Series(index=T.index)), T.interim)],
    })
    dep = pd.DataFrame(d["departures"])
    if len(dep):
        dep = pd.DataFrame({"Week of": dep.week_of, "Club": dep.club, "Manager who left": dep.manager, "Replaced by": dep.replaced_by,
                            "Model's risk the week before": [_pct(x) for x in dep.risk5_before],
                            "Rank in league that week": [(f"{int(r)} of {int(n)}" if pd.notna(r) else "") for r, n in zip(dep.rank_before, dep["of"])]})
    built = st.get("_built", "")[:16].replace("T", " ")
    art = d["article"].replace(" ", "_")
    note = (f"**{league_name} {LIVE.LABEL}**: {d['matches']} matches. Rebuilt {built} UTC from the Wikipedia articles "
            f"[{d['article']}](https://en.wikipedia.org/w/index.php?oldid={d['revs'][0]})"
            + (f" and [{d['results_page']}](https://en.wikipedia.org/w/index.php?oldid={d['revs'][1]})" if d['results_page'] != d['article'] else "")
            + " (CC BY-SA 4.0). Refreshes once a day.")
    if d.get("unmapped"): note += f" Teams not recognised: {', '.join(d['unmapped'])}."
    return note, out, dep


HOT_INTRO = """
# Hot seat: who's next to go?

For every club in six leagues, the chance that the manager is **gone within the next five league games**, from a model of
**1,345 in-season departures** in 11 countries (2012-13 to 2025-26). Tested on the last five seasons it never saw, it ranks well
(AUC 0.84, against 0.71 for league position alone): the three highest-risk managers in a league in a given week left within five games
**13%** of the time, against 5% for everyone.

**What drives it:** the last five games against expectation (the strongest signal), the manager's record at the club, how far
the club sits below its expected position, tenure (the longer in charge, the higher the risk once results turn), how often the club
changed manager lately, and top-flight pressure.

**The finding behind it: clubs react to luck.** Split points into what a club's goal difference usually brings and the rest
(winning or losing the close games), and clubs respond to the lucky or unlucky part about as strongly as to real performance,
even though that part predicts almost nothing about the next ten games. Details: `docs/07_sacking.md` on GitHub.

**What it can't see:** board politics, a manager about to resign or leave for another job, injuries, and everything off the pitch.
Caretakers are shown but not scored. Results and managers come from Wikipedia, dated by its weekly page history, so a result
counts from the week it first appeared.
"""


with gr.Blocks(title="managerlab: hiring simulator and hot seat") as demo:
    with gr.Tabs():
        with gr.Tab("Hiring simulator"):
            gr.Markdown(INTRO)
            with gr.Row():
                lg = gr.Dropdown(LEAGUES, value="Premier League", label="League")
                se = gr.Dropdown(SEASONS, value=SEASONS[0], label="Season")
                cl = gr.Dropdown([], label="Club")
            with gr.Row():
                si = gr.Radio(list(SIT), value="Mid-season (1 December)", label="Decision point")
                av = gr.Radio(list(AVAIL), value="Anyone", label="Who counts as available")
            note = gr.Markdown()
            table = gr.Dataframe(interactive=False, wrap=True)
        with gr.Tab("Hot seat (updated daily)"):
            gr.Markdown(HOT_INTRO)
            with gr.Row():
                hl = gr.Dropdown(list(LIVE.LEAGUES.values()), value="Premier League", label="League", scale=3)
                hb = gr.Button("Refresh", scale=1)
            hnote = gr.Markdown()
            htable = gr.Dataframe(interactive=False, wrap=True)
            gr.Markdown("### Managers who left this season, and what the model said the week before")
            hdep = gr.Dataframe(interactive=False, wrap=True)
    gr.Markdown(FOOT + "\nHot seat: results and managers from Wikipedia (CC BY-SA 4.0), current season; the model and pre-season strengths are frozen from managerlab.")

    for c in (lg, se):
        c.change(clubs_for, [lg, se], cl)
    for c in (cl, si, av):
        c.change(ranking, [lg, se, cl, si, av], [note, table])
    hl.change(hot_seat, hl, [hnote, htable, hdep])
    hb.click(hot_seat, hl, [hnote, htable, hdep])
    demo.load(clubs_for, [lg, se], cl).then(ranking, [lg, se, cl, si, av], [note, table]).then(hot_seat, hl, [hnote, htable, hdep])

_load_saved()
_th.Thread(target=_refresh_loop, daemon=True).start()

if __name__ == "__main__":
    demo.launch(theme=gr.themes.Soft())
