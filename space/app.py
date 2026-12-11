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

with gr.Blocks(title="managerlab: hiring simulator") as demo:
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
    gr.Markdown(FOOT)

    for c in (lg, se):
        c.change(clubs_for, [lg, se], cl)
    for c in (cl, si, av):
        c.change(ranking, [lg, se, cl, si, av], [note, table])
    demo.load(clubs_for, [lg, se], cl).then(ranking, [lg, se, cl, si, av], [note, table])

if __name__ == "__main__":
    demo.launch(theme=gr.themes.Soft())
