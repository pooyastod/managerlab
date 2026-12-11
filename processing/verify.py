"""Data verification: automated consistency checks over the whole database. Read-only: nothing is changed.
Writes one CSV per check to data/processed/verification/ and a summary (summary.md) with counts and the worst cases.

Checks
  M1 league completeness  : per division-season, clubs and matches per club against a double round robin (2 x (clubs - 1)); split formats flagged
  M2 duplicate matches    : the same two clubs on the same day (or within 2 days) more than once in a league
  M3 same-day clashes     : a club with two matches on the same day (any competition)
  M4 extreme scores       : a side scoring 10 or more
  M5 score disagreements  : matches where another source has a different score (match_scores_by_source)
  P1 duplicate managers   : several manager records with the same canonical name (career split across records)
  P2 two clubs at once    : one manager attributed (VERIFIED/HIGH/MEDIUM) to two different clubs within 7 days
  P3 implausible ages     : age under 25 or over 80 on a match day (birth date or attribution may be wrong)
  P4 A-B-A flips          : within a club-season, manager A, then B, then A again (often a caretaker, sometimes noise between sources)
  P5 attribution conflicts: team-matches with two different managers attributed (overlapping spells)
  C1 cup advancement      : a club that 'lost' a knockout tie but appears in a later round of the same competition season
  C2 cup winners          : Wikipedia finals list winner vs the winner of the stored final, where both exist
  O1 odds sanity          : bookmaker margin outside 0-30%, or a favourite priced below 1.01
  O2 odds calibration     : predicted vs observed result frequency by probability band and era (a check that odds are attached to the right match)
Run: python -m processing.verify"""
import collections, pathlib, sys, time
import numpy as np, pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
OUT = ROOT / "data/processed/verification"
BEST = """SELECT DISTINCT ON (match_id, club_id) match_id, club_id, manager_id, attribution_confidence AS conf, attribution_method AS method FROM match_managers
          ORDER BY match_id, club_id, CASE attribution_confidence WHEN 'VERIFIED' THEN 4 WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2 WHEN 'LOW' THEN 1 ELSE 0 END DESC"""


def main(eng=None):
    if eng is None:
        from database.connection import engine as eng
    OUT.mkdir(parents=True, exist_ok=True)
    q = lambda s, **p: pd.read_sql(text(s), eng, params=p)
    res = []                                                                     # (id, title, n, note)
    def save(key, title, df, note=""):
        df.to_csv(OUT / f"{key}.csv", index=False); res.append((key, title, len(df), note, df.head(8))); print(f"{key} {title}: {len(df)}", flush=True)

    m = q("""SELECT m.match_id, m.match_date AS d, s.start_year AS season, k.country, k.historical_division_level AS tier, k.competition_type AS ctype, k.competition_name AS comp,
                    m.competition_id, m.home_team_id AS h, m.away_team_id AS a, m.home_score AS hs, m.away_score AS aws, m.round, ds.source_name AS src
             FROM matches m JOIN competitions k USING(competition_id) JOIN seasons s USING(season_id) JOIN data_sources ds ON ds.source_id=m.source_id""")
    m["d"] = pd.to_datetime(m.d)
    cn = q("SELECT club_id, canonical_name AS club, country AS club_country FROM clubs").set_index("club_id")
    name = cn.club.to_dict()
    lg = m[m.ctype == "league"]

    # ---------- M1 completeness
    rows = []
    for (c, t, y), g in lg.groupby(["country", "tier", "season"]):
        clubs = pd.concat([g.h, g.a]).value_counts(); n = len(clubs); exp = 2 * (n - 1)
        pairs = collections.Counter(tuple(sorted(p)) for p in zip(g.h, g.a))
        extra = sum(1 for v in pairs.values() if v > 2)
        rows.append(dict(country=c, tier=t, season=y, clubs=n, matches=len(g), expected=n * (n - 1), min_per_club=int(clubs.min()), max_per_club=int(clubs.max()),
                         expected_per_club=exp, pairs_met_more_than_twice=extra,
                         status="ok" if clubs.min() == exp and clubs.max() == exp else ("split/extra rounds" if extra else ("incomplete" if clubs.min() < exp else "more than a double round robin"))))
    d = pd.DataFrame(rows)
    save("M1_league_completeness", "division-seasons that are not a plain complete double round robin", d[d.status != "ok"].sort_values(["status", "country", "tier", "season"]),
         f"{(d.status == 'ok').sum()} of {len(d)} division-seasons are complete double round robins")
    # ---------- M2 duplicates
    x = lg.sort_values("d"); dup = []
    for (h, a, comp), g in x.groupby(["h", "a", "competition_id"]):
        if len(g) < 2: continue
        dd = g.d.diff().dt.days
        for i in np.where(dd.fillna(99).values <= 2)[0]:
            r0, r1 = g.iloc[i - 1], g.iloc[i]
            dup.append(dict(date1=r0.d.date(), date2=r1.d.date(), country=r1.country, tier=r1.tier, home=name.get(h), away=name.get(a), score1=f"{r0.hs}-{r0.aws}", score2=f"{r1.hs}-{r1.aws}",
                            src1=r0.src, src2=r1.src, match_id1=r0.match_id, match_id2=r1.match_id))
    save("M2_duplicate_league_matches", "same league fixture stored twice within 2 days", pd.DataFrame(dup))
    # ---------- M3 same-day clashes
    long = pd.concat([m[["match_id", "d", "h", "comp", "src"]].rename(columns={"h": "club"}), m[["match_id", "d", "a", "comp", "src"]].rename(columns={"a": "club"})])
    cl = long[long.duplicated(["club", "d"], keep=False)].sort_values(["club", "d"])
    cl = cl.assign(club_name=cl.club.map(name))
    save("M3_same_day_clashes", "a club with two matches on the same day", cl)
    # ---------- M4 extreme scores
    save("M4_extreme_scores", "a side scoring 10+", m[(m.hs >= 10) | (m.aws >= 10)].assign(home=lambda z: z.h.map(name), away=lambda z: z.a.map(name))[["d", "comp", "season", "home", "away", "hs", "aws", "src"]])
    # ---------- M5 disagreements
    sd = q("""SELECT b.match_id, ds.source_name AS other_source, b.home_score AS other_hs, b.away_score AS other_as, m.home_score AS hs, m.away_score AS aws, m.match_date AS d,
                     k.competition_name AS comp, h.canonical_name AS home, a.canonical_name AS away
              FROM match_scores_by_source b JOIN matches m USING(match_id) JOIN competitions k USING(competition_id) JOIN data_sources ds ON ds.source_id=b.source_id
              JOIN clubs h ON h.club_id=m.home_team_id JOIN clubs a ON a.club_id=m.away_team_id
              WHERE b.home_score IS DISTINCT FROM m.home_score OR b.away_score IS DISTINCT FROM m.away_score""")
    save("M5_score_disagreements", "a second source gives a different score (ours kept unless a whole season was off)", sd)

    # ---------- managers
    mg = q("SELECT manager_id, canonical_name, wikidata_id, date_of_birth, external_ids->>'pkey' AS pkey FROM managers")
    from analytics.names import person_key
    mg["key"] = mg.canonical_name.map(person_key)
    bm = q(BEST); bm = bm[bm.manager_id.notna()]
    cnt = bm.groupby("manager_id").size().rename("team_matches")
    p1 = mg[mg.duplicated("key", keep=False)].merge(cnt, left_on="manager_id", right_index=True, how="left").fillna({"team_matches": 0}).sort_values(["key", "team_matches"], ascending=[True, False])
    p1["wikidata_ids_in_group"] = p1.groupby("key").wikidata_id.transform(lambda s: s.dropna().nunique())
    save("P1_duplicate_manager_names", "manager records sharing a name (one person split, or two people with one name)", p1.drop(columns=["key"]),
         "groups with 2+ Wikidata ids are different people with the same name; the rest are probably one person")
    t = bm[bm.conf.isin(["VERIFIED", "HIGH", "MEDIUM"])].merge(m[["match_id", "d", "comp", "ctype"]], on="match_id")
    t = t.sort_values(["manager_id", "d"])
    p2 = []
    for mid, g in t.groupby("manager_id"):
        if g.club_id.nunique() < 2: continue
        gg = g[["d", "club_id"]].values
        for i in range(1, len(gg)):
            if gg[i][1] != gg[i - 1][1] and (gg[i][0] - gg[i - 1][0]).days <= 7:
                p2.append(dict(manager_id=mid, manager=mg.set_index("manager_id").canonical_name.get(mid), date1=gg[i - 1][0].date(), club1=name.get(gg[i - 1][1]), date2=gg[i][0].date(), club2=name.get(gg[i][1])))
    p2 = pd.DataFrame(p2)
    if len(p2): p2 = p2.drop_duplicates(["manager_id", "club1", "club2"])
    save("P2_two_clubs_within_7_days", "one manager attributed to two clubs within 7 days (job change, or a wrong attribution)", p2,
         "a real job change can take a few days; anything with both clubs active over weeks is an error")
    dob = mg.set_index("manager_id").date_of_birth
    t2 = t.assign(dob=pd.to_datetime(t.manager_id.map(dob), errors="coerce")).dropna(subset=["dob"])
    t2["age"] = (t2.d - t2.dob).dt.days / 365.25
    p3 = t2[(t2.age < 25) | (t2.age > 80)].groupby(["manager_id", "club_id"]).agg(first=("d", "min"), last=("d", "max"), matches=("d", "size"), age_min=("age", "min"), age_max=("age", "max")).reset_index()
    p3["manager"] = p3.manager_id.map(mg.set_index("manager_id").canonical_name); p3["club"] = p3.club_id.map(name)
    save("P3_implausible_ages", "manager younger than 25 or older than 80 on a match day", p3.round(1))
    lt = bm[bm.conf.isin(["VERIFIED", "HIGH", "MEDIUM"])].merge(lg[["match_id", "d", "season"]], on="match_id").sort_values(["club_id", "d"])
    p4 = []
    for (c, y), g in lt.groupby(["club_id", "season"]):
        seq = [k for k, _ in __import__("itertools").groupby(g.manager_id.tolist())]
        for i in range(2, len(seq)):
            if seq[i] == seq[i - 2] and seq[i] != seq[i - 1]:
                mid_run = g[g.manager_id == seq[i - 1]]
                p4.append(dict(club=name.get(c), season=y, manager_a=mg.set_index("manager_id").canonical_name.get(seq[i]), manager_b=mg.set_index("manager_id").canonical_name.get(seq[i - 1]),
                               b_matches=len(mid_run), b_from=mid_run.d.min().date(), b_to=mid_run.d.max().date()))
    save("P4_A_B_A_flips", "manager A, then B, then A again in one club-season", pd.DataFrame(p4), "B with 1-3 matches is usually a caretaker; long B runs are likely source noise")
    p5 = q("""SELECT mm.match_id, mm.club_id, count(DISTINCT mm.manager_id) AS managers, string_agg(DISTINCT g.canonical_name, ' | ') AS names, max(mm.attribution_method) AS method
              FROM match_managers mm JOIN managers g USING(manager_id) GROUP BY 1, 2 HAVING count(DISTINCT mm.manager_id) > 1""")
    p5 = p5.merge(m[["match_id", "d", "season", "country"]], on="match_id"); p5["club"] = p5.club_id.map(name)
    agg = p5.groupby(["club", "season", "names"]).agg(team_matches=("match_id", "size"), first=("d", "min"), last=("d", "max")).reset_index().sort_values("team_matches", ascending=False)
    save("P5_attribution_conflicts", "club-seasons where two managers are both possible (grouped)", agg, f"{len(p5)} team-matches in total")

    # ---------- cups
    from analytics import bracket as B
    cm = m[m.ctype != "league"].copy()
    c1 = []
    for (comp, y), g in cm.groupby(["comp", "season"]):
        g = g.rename(columns={"d": "date"}).assign(home=g.h.map(name), away=g.a.map(name), home_id=g.h, away_id=g.a, as_=g.aws, match_status=None)
        try: r = B.build(g[["date", "round", "home_id", "away_id", "home", "away", "hs", "as_", "match_status"]])
        except Exception as e: c1.append(dict(competition=comp, season=y, problem=f"bracket could not be built: {e}")); continue
        later = collections.defaultdict(set)
        for n in r["nodes"]:
            for tm in n["teams"]: later[tm["club_id"]].add(n["round"])
        for n in r["nodes"]:
            for tm in n["teams"]:
                if tm["win"] is False and any(rr > n["round"] for rr in later[tm["club_id"]]):
                    c1.append(dict(competition=comp, season=y, club=tm["name"], lost_in=r["rounds"][n["round"]]["label"], problem="lost a tie but plays a later round"))
                if tm["win"] is None and n["teams"][0]["goals"] == n["teams"][1]["goals"] and r["rounds"][n["round"]]["label"] == "Final":
                    c1.append(dict(competition=comp, season=y, club=tm["name"], lost_in="Final", problem="final level on goals and no shoot-out recorded"))
    save("C1_cup_advancement", "knockout ties that contradict a later round", pd.DataFrame(c1).drop_duplicates() if c1 else pd.DataFrame(c1))
    tr = q("""SELECT k.competition_name AS comp, s.start_year AS season, t.club_id, ds.source_name AS src FROM trophies t JOIN competitions k USING(competition_id) JOIN seasons s USING(season_id)
              JOIN data_sources ds ON ds.source_id=t.source_id WHERE ds.source_name IN ('wikipedia_finals','derived_cup_finals','transfermarkt_cups')""")
    fin = cm[cm["round"].fillna("").str.contains(r"(?:^|, )Final$", regex=True)]
    fw = {}
    for (comp, y), g in fin.groupby(["comp", "season"]):
        if len(g) == 1:
            r = g.iloc[0]
            if r.hs != r.aws: fw[(comp, y)] = r.h if r.hs > r.aws else r.a
    c2 = [dict(competition=r.comp, season=r.season, trophy_winner=name.get(r.club_id), final_winner=name.get(fw[(r.comp, r.season)]), trophy_source=r.src)
          for r in tr.itertuples() if (r.comp, r.season) in fw and fw[(r.comp, r.season)] != r.club_id]
    save("C2_cup_winner_mismatch", "trophy winner differs from the winner of the stored final", pd.DataFrame(c2),
         "a stored final decided on penalties shows level or (Transfermarkt) shoot-out goals, so check those by hand")

    # ---------- odds
    try: od = q("SELECT o.match_id, o.home_odds, o.draw_odds, o.away_odds, o.p_home, o.p_draw, o.p_away, o.odds_from FROM match_odds o")
    except Exception: od = pd.DataFrame()
    if len(od):
        od["margin"] = 1 / od.home_odds + 1 / od.draw_odds + 1 / od.away_odds - 1
        bad = od[(od.margin < 0) | (od.margin > 0.30) | (od[["home_odds", "draw_odds", "away_odds"]].min(axis=1) < 1.01)].merge(m[["match_id", "d", "country", "h", "a", "hs", "aws"]], on="match_id")
        save("O1_odds_sanity", "odds with a margin outside 0-30% or a price under 1.01", bad.assign(home=bad.h.map(name), away=bad.a.map(name)).drop(columns=["h", "a"]))
        j = od.merge(m[["match_id", "season", "country", "hs", "aws"]], on="match_id")
        j["res"] = np.where(j.hs > j.aws, "H", np.where(j.hs == j.aws, "D", "A"))
        rows = []
        for col, k in (("p_home", "H"), ("p_draw", "D"), ("p_away", "A")):
            z = j.assign(p=j[col], hit=(j.res == k).astype(int), band=(j[col] * 10).clip(0, 9.99).astype(int) / 10, era=(j.season // 5) * 5)
            for (era, band), g in z.groupby(["era", "band"]):
                if len(g) >= 200: rows.append(dict(outcome=k, era=era, band=f"{band:.1f}-{band + 0.1:.1f}", matches=len(g), predicted=round(g.p.mean(), 3), observed=round(g.hit.mean(), 3)))
        cal = pd.DataFrame(rows); cal["gap"] = (cal.observed - cal.predicted).round(3)
        brier = ((j.p_home - (j.res == "H")) ** 2 + (j.p_draw - (j.res == "D")) ** 2 + (j.p_away - (j.res == "A")) ** 2).mean()
        save("O2_odds_calibration", "predicted vs observed result frequency (bands with 200+ matches)", cal,
             f"Brier score {brier:.3f} (a random 1/3-1/3-1/3 guess scores 0.667; bookmaker odds usually ~0.58-0.60). Largest gap: {cal.gap.abs().max():.3f}")

    # ---------- summary
    lines = [f"# Data verification report ({time.strftime('%Y-%m-%d %H:%M')})", "", "Read-only checks; each has a CSV in this folder.", ""]
    for key, title, n, note, head in res:
        lines += [f"## {key}: {title}", f"**{n}** rows" + (f". {note}" if note else ""), ""]
        if n:
            try: txt = head.to_markdown(index=False)
            except ImportError: txt = "```\n" + head.to_string(index=False) + "\n```"
            lines += [txt, ""]
    (OUT / "summary.md").write_text("\n".join(lines))
    print("written", OUT / "summary.md")

if __name__ == "__main__": main()
