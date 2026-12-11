"""Precompute the hiring rankings shown in the Hugging Face Space (space/app.py).

Runs the app's own hiring simulator (web/research.py) for every club-season and two decision points,
with the results-based model only:
  - no extended decision model (it uses Transfermarkt squad, transfer and line-up data);
  - no budget / coaching split and no money or style history (also Transfermarkt);
  - nothing from the betting odds.
What is written is model output only: one ranked candidate list per club, season and decision point.
No match rows, spells or other source data leave the database.

Run from the project root, with research/tier_translation/out built and data/processed/export written:
    python3 space/build_rankings.py              # everything
    python3 space/build_rankings.py 2012 2016    # one block of seasons (written as a part file)
    python3 space/build_rankings.py merge        # join the part files
"""
import sys, time, pathlib
import numpy as np, pandas as pd

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from web import research as R

OUT = ROOT / "research/tier_translation/out"
EXP = ROOT / "data/processed/export"
DEST = pathlib.Path(__file__).resolve().parent / "data"

FIRST_SEASON, LAST_SEASON = 2012, 2026      # the models are fitted on 2012-13 onwards
KEEP = 40                                   # candidates kept per list


def ratings_table():
    r = pd.read_csv(OUT / "ratings_full.csv").merge(
        pd.read_csv(OUT / "team_season_expect.csv")[["club_id", "season", "move", "s_exp", "s_prev_filt"]], on=["club_id", "season"], how="left")
    return r.rename(columns={"s": "strength", "s_exp": "strength_expected_preseason", "s_prev_filt": "strength_prev_filtered"})


class Data:
    """stands in for the database: only the tables the results-based simulator needs"""
    def __init__(self):
        self._m = pd.read_csv(EXP / "managers.csv.gz")
        self._c = pd.read_csv(EXP / "clubs.csv.gz")
        self._r = ratings_table()
    def managers(self): return self._m
    def clubs(self): return self._c
    def q(self, sql):
        if "team_season_ratings" in sql: return self._r
        return pd.DataFrame()                # manager_spell_components etc.: left out on purpose


class App:
    def __init__(self): self.routes = {}
    def get(self, path):
        def deco(f): self.routes[path] = f; return f
        return deco
    post = get


def main(first=FIRST_SEASON, last=LAST_SEASON, tag=""):
    D = Data(); app = App()
    # switch off every input built from Transfermarkt data before anything is loaded
    for k in ("model", "context", "profiles", "windows", "level", "style"): R._cache[k] = None
    R.register(app, D, lambda x: x)
    hire = app.routes["/api/research/hire"]

    r = D._r
    r = r[r.tier.notna()]
    r = r[(r.season >= first) & (r.season <= last) & ((r.tier == 1) | ((r.country == "England") & (r.tier == 2)))]
    jobs = [(int(c), int(s), sit) for s in sorted(r.season.unique()) for sit in ("pre", "mid") for c in sorted(r[r.season == s].club_id)]
    print(f"{len(jobs)} lists to build", flush=True)

    scen, rows = [], []
    t0 = time.time()
    for k, (cid, season, sit) in enumerate(jobs, 1):
        try:
            j = hire(cid=cid, season=season, situation=sit, view="rating", min_games=60, recent_years=3, limit=KEEP, q="", pool="all",
                     realism="realistic", avail="any", sort="pred", max_age=0, nat="any", brief="")
        except Exception as e:
            print("skip", cid, season, sit, repr(e)[:80]); continue
        if not j.get("available") or j.get("model") != "simulator": continue
        if sit == "mid" and j["capped"] and j["decision_date"] <= f"{season}-08-01": continue
        # when the decision date is cut at the end of the data, a manager whose last game came just before it looks "free": don't say
        st = j.get("state") or {}
        scen.append(dict(club_id=cid, club=j["club"], league=j["league"], season=season, label=j["label"], situation=sit,
                         decision_date=j["decision_date"], capped=j["capped"], candidates=j["candidates"], range80=j["range80"],
                         position=st.get("position"), clubs_in_league=st.get("clubs"), games_played=st.get("games_played")))
        for n, w in enumerate(j["rows"], 1):
            rows.append(dict(club_id=cid, season=season, situation=sit, rank=n, manager_id=w["manager_id"], name=w["name"], age=w["age"],
                             games=w["games"], track=w["track"], pred=w["pred"], pts19=w["pts19"], pts19_lo=w["pts19_lo"], pts19_hi=w["pts19_hi"],
                             band=w["band"], status=(None if j["capped"] else w["status"]), step_up=w["step_up"], last_club=w["last_club"], last_league=w["last_league"], last=w["last"]))
        if k % 200 == 0: print(f"{k}/{len(jobs)}  {time.time() - t0:.0f}s", flush=True)

    DEST.mkdir(exist_ok=True)
    S = pd.DataFrame(scen); W = pd.DataFrame(rows)
    S.to_parquet(DEST / f"scenarios{tag}.parquet", index=False)
    W.to_parquet(DEST / f"rankings{tag}.parquet", index=False)
    print(f"done: {len(S)} lists, {len(W)} rows, {time.time() - t0:.0f}s")


def merge():
    for name in ("scenarios", "rankings"):
        parts = sorted(DEST.glob(f"{name}_*.parquet"))
        pd.concat([pd.read_parquet(p) for p in parts], ignore_index=True).to_parquet(DEST / f"{name}.parquet", index=False)
        print(name, [p.name for p in parts])


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["merge"]: merge()
    elif len(a) == 2: main(int(a[0]), int(a[1]), f"_{a[0]}_{a[1]}")
    else: main()
