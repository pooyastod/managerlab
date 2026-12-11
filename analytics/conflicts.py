"""Find conflicting manager spells: two different managers at the same club whose (consolidated) spells overlap by more than `min_overlap_days`.
Spells already marked 'assistant' are ignored. Pure pandas."""
import pandas as pd

def find_conflicts(spells: pd.DataFrame, today=None, min_overlap_days: int = 15, since="1990-01-01") -> pd.DataFrame:
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.today().normalize()
    s = spells[(spells.role != "assistant") & spells.start_date.notna()].copy()
    s["end_eff"] = s.end_date.fillna(today)
    s = s[s.end_eff >= pd.Timestamp(since)]
    rows = []
    for club, g in s.groupby("club_id"):
        g = g.sort_values("start_date").to_dict("records")
        for i, a in enumerate(g):
            for b in g[i + 1:]:
                if b["start_date"] >= a["end_eff"]: break                       # sorted by start: nothing later can overlap a
                if a["manager_id"] == b["manager_id"]: continue
                o0, o1 = max(a["start_date"], b["start_date"]), min(a["end_eff"], b["end_eff"])
                if (o1 - o0).days <= min_overlap_days: continue
                ka, kb = sorted([a["key"], b["key"]])
                rows.append(dict(club_id=club, club=a["club"], overlap_start=o0, overlap_end=o1, overlap_days=(o1 - o0).days,
                                 pair_key=f"{club}|{ka}|{kb}|{o0:%Y%m%d}", **{f"a_{k}": v for k, v in a.items() if k not in ("club", "club_id")},
                                 **{f"b_{k}": v for k, v in b.items() if k not in ("club", "club_id")}))
    return pd.DataFrame(rows)


def tm_evidence(conf: pd.DataFrame, verified: pd.DataFrame, matches: pd.DataFrame, min_coverage=0.8, min_share=0.9, min_matches=5) -> pd.DataFrame:
    """Automate the manual 'who coached in that window?' check with data we already trust.
    verified: match_id, club_id, manager_id, date for VERIFIED rows (a source names the manager of that exact match).
    matches: club_id, date for every league match of the club (one row per team-match).
    Verdict 'a' or 'b' (the head coach) when, inside the overlap, the verified rows cover >= min_coverage of the club's matches (>= min_matches),
    one conflict manager has >= min_share of them and the other has none. Otherwise None (no evidence: stays for a human)."""
    out = []
    vby = {c: g for c, g in verified.groupby("club_id")}; mby = {c: g.date.values for c, g in matches.groupby("club_id")}
    for r in conf.itertuples():
        v, m = vby.get(r.club_id), mby.get(r.club_id)
        res = (None, 0, 0)
        if v is not None and m is not None:
            n_all = int(((m >= r.overlap_start.to_datetime64()) & (m <= r.overlap_end.to_datetime64())).sum())
            w = v[(v.date >= r.overlap_start) & (v.date <= r.overlap_end)]
            na, nb = int((w.manager_id == r.a_manager_id).sum()), int((w.manager_id == r.b_manager_id).sum())
            if n_all and len(w) >= min_matches and len(w) / n_all >= min_coverage:
                # a manager who is named by the source for ANY match of this club is a real head coach there: the overlap is a date inaccuracy
                # (e.g. a year-precision start), not an assistant, so never demote him
                a_any, b_any = int((v.manager_id == r.a_manager_id).sum()), int((v.manager_id == r.b_manager_id).sum())
                if na / len(w) >= min_share and nb == 0 and b_any == 0: res = ("a", na, n_all)
                elif nb / len(w) >= min_share and na == 0 and a_any == 0: res = ("b", nb, n_all)
        out.append(res)
    return pd.DataFrame(out, columns=["tm_winner", "tm_matches", "overlap_matches"], index=conf.index)
