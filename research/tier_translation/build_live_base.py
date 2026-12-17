"""Frozen inputs for the live hot-seat layer (space/live.py) -> space/data/live_base.json.

Only aggregates leave the research data: per club its pre-season strength and the manager in charge at the end of 2025-26
with his games, record at the club and earlier record; per manager his career points against expectation and games; per
club the number of permanent appointments in the three years before the season; the sacking model and the expectation model.
No match rows. Run in the research folder after sack_model.py:  python build_live_base.py   (writes space/data/live_base.json)
"""
import json, sys, pathlib, numpy as np, pandas as pd

SEASON, CUT = 2026, pd.Timestamp("2026-07-01")          # current season; everything before the cut is "frozen history"
REL = ["verified", "high", "medium"]
ROOT = pathlib.Path(__file__).resolve().parents[2]          # repository root (research/tier_translation/ -> ..)
dest = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "space/data"

M = json.load(open("out/sack_model.json"))
ol = pd.read_csv("ologit.csv", index_col=0).iloc[:, 0]; ha = pd.read_csv("ha.csv", index_col=0).iloc[:, 0]
te = pd.read_csv("team_season_expect.csv"); te = te[te.season == SEASON].set_index("club_id")
cl = pd.read_csv("data/clubs.csv.gz").set_index("club_id")
mg = pd.read_csv("data/managers.csv.gz").set_index("manager_id")
wc = pd.read_csv(sys.argv[2] if len(sys.argv) > 2 else ROOT / "space/data/wiki_clubs.csv")   # Wikipedia article link -> club_id, by hand-checked match
sp = pd.read_csv("data/spells.csv.gz", parse_dates=["first_match", "last_match"])
tm = pd.read_parquet("tmr_x.parquet")
# centre "points against expectation" by the league's previous-season mean, exactly as sack_model.py does
off = pd.read_csv("out/sack_league_offsets.csv")
tm["lgk"] = tm.country + ":" + tm.division_level.astype("Int64").astype(str)
tm = tm.merge(off.rename(columns={"applies_to_season": "season"}), on=["lgk", "season"], how="left")
tm["off_op"] = tm.off_op.fillna(tm.groupby("lgk").off_op.transform("mean")).fillna(0)
tm["op"] = tm.op - tm.off_op
tm = tm[tm.reliability.isin(REL) & tm.manager_id.notna() & tm.op.notna() & (tm.match_date < CUT)]

# managers: career record before the season (points per game above expectation, summed, and games)
car = tm.groupby("manager_id").agg(op_sum=("op", "sum"), n=("op", "size"))
managers = [dict(manager_id=int(i), name=mg.canonical_name.get(i, ""), op_sum=round(float(r.op_sum), 3), n=int(r.n)) for i, r in car.iterrows() if i in mg.index]

clubs = []
for r in wc.itertuples():
    c = int(r.club_id)
    row = dict(club_id=c, league=r.league, wiki_link=r.link, wiki_name=r.name, name=cl.canonical_name.get(c, r.name),
               s_exp=float(te.s_exp.get(c, np.nan)), base_manager=None, base_spell_games=0, base_spell_op=0.0, base_prior=0.0, base_prior_n=0)
    if np.isnan(row["s_exp"]): raise SystemExit(f"no 2026 pre-season strength for {row['name']}")
    last = tm[(tm.club_id == c) & (tm.season == SEASON - 1)].sort_values("match_date")
    if len(last):
        mid = last.manager_id.iloc[-1]
        s = sp[(sp.club_id == c) & (sp.manager_id == mid) & (sp.first_match <= last.match_date.iloc[-1]) & (sp.last_match >= last.match_date.iloc[-1])]
        start = s.first_match.min() if len(s) else last.match_date.iloc[-1]
        mine = tm[(tm.club_id == c) & (tm.manager_id == mid) & (tm.match_date >= start)]
        before = tm[(tm.manager_id == mid) & (tm.match_date < start)]
        row.update(base_manager=mg.canonical_name.get(mid), base_spell_games=int(len(mine)), base_spell_op=round(float(mine.op.sum()), 3),
                   base_prior=round(float(before.op.sum() / (len(before) + M["shrink"]["prior"])), 4), base_prior_n=int(len(before)))
    starts = sp[(sp.club_id == c) & (sp.games >= 11) & (sp.first_match < CUT) & (sp.first_match >= CUT - pd.Timedelta(days=3 * 365))]
    row["starts_3y"] = int(len(starts))
    clubs.append(row)

model = dict(features=M["features"], mean=M["mean"], sd=M["sd"], coef=M["coef_live"], shrink=M["shrink"], gd_to_points=M["gd_to_points"],
             base_rate=M["base_rate"], horizon=M["horizon"], note=M["note"], fitted_on="2012-13 to 2025-26 (validated on a 2021-22..2025-26 hold-out; see docs/07_sacking.md)")
league_off = {r.lgk: float(r.off_xp) for r in off[off.applies_to_season == SEASON].itertuples()}
base = dict(season=SEASON, model=model, league_offset_xp=league_off, ologit=dict(b=float(ol["b"]), c1=float(ol["c1"]), c2=float(ol["c2"])),
            home_adv={k.split(":")[1]: float(v) for k, v in ha.items() if k.startswith("L:")}, clubs=clubs, managers=managers)
dest.mkdir(parents=True, exist_ok=True)
json.dump(base, open(dest / "live_base.json", "w"), ensure_ascii=False, separators=(",", ":"))
print(f"{len(clubs)} clubs, {len(managers)} managers -> {dest / 'live_base.json'} ({(dest / 'live_base.json').stat().st_size / 1e3:.0f} kB)")
print(pd.DataFrame(clubs)[["league", "name", "base_manager", "base_spell_games", "starts_3y"]].sample(8, random_state=2).to_string())
