"""Manager->match attribution, precision-aware. Pure pandas.
Each appointment has an uncertainty interval for its start and end (day => exact, month => that month, year => that year, unknown => open).
A match is DEFINITELY coached only if it falls after the latest possible start and before the earliest possible end.
Matches inside an uncertain window are POSSIBLE only (LOW). Matches with no covering appointment stay unassigned (UNKNOWN).
Open-ended appointments (no end date) may carry an `end_floor` (see end_floors): the source still listed the person in charge on that date, so the spell
cannot have ended before it. Without a floor an open end stays fully uncertain."""
import pandas as pd

def _bounds(d, prec, is_end):
    if pd.isna(d): return (pd.Timestamp.min, pd.Timestamp.max)
    if prec == "day": return (d, d)
    if prec == "month": return (d.replace(day=1), d + pd.offsets.MonthEnd(0))
    if prec == "year": return (d.replace(month=1, day=1), d.replace(month=12, day=31))
    # season articles: 'by' = in charge by d (the club's first match of a season), 'after' = still in charge on d (its last match of a season).
    # The record claims nothing beyond d, so it neither covers nor competes with matches outside it; d counts like a day (MEDIUM: not 'exact').
    if prec in ("by", "after"): return (d, d)
    return (pd.Timestamp.min, pd.Timestamp.max)

def attribute(matches: pd.DataFrame, appts: pd.DataFrame) -> pd.DataFrame:
    """matches: match_id, date, club_id. appts: appointment_id, manager_id, club_id, start, end, start_prec, end_prec, role, conf.
    Returns one row per (match, club, candidate): match_id, club_id, manager_id, appointment_id, confidence, method."""
    a = appts.copy()
    a[["s_lo", "s_hi"]] = [_bounds(r.start, r.start_prec, False) for r in a.itertuples()]
    a[["e_lo", "e_hi"]] = [_bounds(r.end, r.end_prec, True) for r in a.itertuples()]
    if "end_floor" in a:                                               # open end, but the source still listed them on end_floor
        f = a.end.isna() & a.end_floor.notna()
        a.loc[f, "e_lo"] = a.loc[f, "end_floor"]
    a["floored"] = a["end_floor"].notna() & a.end.isna() if "end_floor" in a else False
    if "end_lo" in a:                                                 # end inferred from a successor's start: the real end lies between end_lo and that date
        f = a.end_lo.notna() & a.end.notna() & (a.end_lo < a.e_lo)
        a.loc[f, "e_lo"] = a.loc[f, "end_lo"]
    by_club = {c: g.reset_index(drop=True) for c, g in a.groupby("club_id")}
    out = []
    for club, m in matches.groupby("club_id"):
        g = by_club.get(club)
        if g is None:
            out += [(mid, club, None, None, "UNKNOWN", "no_appointment") for mid in m.match_id]; continue
        d = m.date.values.astype("datetime64[ns]")[:, None]
        poss_m = (g.s_lo.values.astype("datetime64[ns]")[None, :] <= d) & (g.e_hi.values.astype("datetime64[ns]")[None, :] >= d)
        def_m = poss_m & (g.s_hi.values.astype("datetime64[ns]")[None, :] < d) & (g.e_lo.values.astype("datetime64[ns]")[None, :] > d)
        cache = {}                                                       # decision depends only on (which appointments are possible, which are definite)
        for mid, pm, dm in zip(m.match_id.values, poss_m, def_m):
            key = (pm.tobytes(), dm.tobytes())
            if key not in cache: cache[key] = _decide(g, pm, dm)
            for res in cache[key]: out.append((mid, club) + res)
    return pd.DataFrame(out, columns=["match_id", "club_id", "manager_id", "appointment_id", "confidence", "method"])

def _decide(g, pm, dm):
    """Pure decision for one pattern of possible/definite appointments -> list of (manager_id, appointment_id, confidence, method)."""
    if not pm.any(): return [(None, None, "UNKNOWN", "no_appointment")]
    poss = g[pm].assign(definite=dm[pm])
    poss = poss.assign(exact=(poss.start_prec == "day") & ((poss.end_prec == "day") | poss.end.isna()))
    if (poss.role != 'coach_unverified').any(): poss = poss[poss.role != 'coach_unverified']   # staff records never compete with head coaches
    if poss.manager_id.nunique() == 1:                               # same person (several sources/records): best record wins
        h = poss.sort_values(["definite", "exact"], ascending=False).iloc[0]
        if h.role == 'coach_unverified': conf = "LOW"
        elif h.definite: conf = "HIGH" if (h.exact and h.conf == "HIGH") else "MEDIUM"
        else: conf = "LOW"
        meth = ("date_window_open_end" if bool(h.floored) else "date_window") if h.definite else "date_window_uncertain"
        return [(h.manager_id, h.appointment_id, conf, meth)]
    d = poss[poss.definite]; perm = d[d.role == "permanent"]
    j = _joint(poss, d)
    if j is not None: return j
    if len(d) >= 1 and perm.manager_id.nunique() == 1:               # one definite permanent; others only interim/possible
        h = perm.iloc[0]; return [(h.manager_id, h.appointment_id, "LOW", "overlap_prefer_permanent")]
    return [(h.manager_id, h.appointment_id, "LOW", "overlap_conflict") for h in poss.drop_duplicates("manager_id").itertuples()]


def _joint(poss, d):
    """Joint managers (Curbishley & Gritt at Charlton, joint caretakers): every possible candidate is definite, and the candidates share one spell
    signature (same start, end, precisions and role, i.e. the source lists them on one row). Each is credited at his own spell's confidence."""
    if d.manager_id.nunique() < 2 or set(poss.manager_id) != set(d.manager_id): return None
    # only day-precise rows: month/season-level tables often list successive coaches on one row (RC Lens 'Roux, Papin' 2007), which looks identical
    d = d[(d.start_prec == "day") & ((d.end_prec == "day") | d.end.isna())]
    if d.manager_id.nunique() < 2 or set(poss.manager_id) != set(d.manager_id): return None
    sig = d.assign(sk=d.start.astype(str) + "|" + d.end.astype(str) + "|" + d.start_prec.astype(str) + "|" + d.end_prec.astype(str) + "|" + d.role.astype(str))
    n = d.manager_id.nunique()
    shared = [k for k, g in sig.groupby("sk") if g.manager_id.nunique() == n]
    if not shared: return None
    rows = sig[sig.sk == shared[0]].drop_duplicates("manager_id")
    if (rows.role == "coach_unverified").any(): return None
    return [(h.manager_id, h.appointment_id, "HIGH" if (h.exact and h.conf == "HIGH") else "MEDIUM", "joint") for h in rows.itertuples()]


EXCL = ("assistant", "coach_unverified")

def source_snapshots(ev: pd.DataFrame, today=None) -> dict:
    """Per source, the last date it reliably knows about: the 99.9th percentile of its start dates, capped at today (robust to stray or inferred dates)."""
    today = pd.Timestamp(today or pd.Timestamp.today().normalize())
    return {sid: min(pd.Timestamp(g.quantile(0.999)), today) for sid, g in ev.dropna(subset=["start"]).groupby("source_id").start}


def end_floors(ap: pd.DataFrame, evidence: pd.DataFrame | None = None, today=None, max_years: float = 6.0):
    """For appointments with no end date, the latest date their source still listed the person in charge, or NaT.
    ap / evidence: appointment_id, manager_id, club_id, start, end, role, source_id. Evidence = every known appointment (all sources); defaults to ap.
    The floor is the last date the source knows about at all (max start/end over that source's records, capped at today). It is only given when
      * no other head coach at the same club starts after this spell and on/before the floor (in any source), and
      * the person has no appointment at another club starting after this spell and on/before the floor, and
      * the spell would not exceed max_years (long open-ended spells are the most likely to be stale; they stay uncertain).
    Returns (floors Series aligned with ap.index, review DataFrame with one row per open-ended appointment and the reason)."""
    ev = ap if evidence is None else evidence
    ev = ev[~ev.role.isin(EXCL)]
    today = pd.Timestamp(today or pd.Timestamp.today().normalize())
    last = source_snapshots(ev, today)
    floors = pd.Series(pd.NaT, index=ap.index, dtype="datetime64[ns]"); review = []
    by_club = {c: g for c, g in ev.groupby("club_id")}; by_mgr = {m: g for m, g in ev.groupby("manager_id")}
    for i, r in ap[ap.end.isna() & ap.start.notna() & ~ap.role.isin(EXCL)].iterrows():
        fl = last.get(r.source_id); why = ""
        if fl is None or fl <= r.start: why = "source has no later date"
        else:
            here = by_club.get(r.club_id, ev.iloc[0:0]); nxt = here[(here.manager_id != r.manager_id) & (here.start > r.start) & (here.start <= fl)]
            mine = by_mgr.get(r.manager_id, ev.iloc[0:0]); away = mine[(mine.club_id != r.club_id) & (mine.start > r.start) & (mine.start <= fl)]
            if len(nxt): why = f"another head coach at the club from {str(nxt.start.min())[:10]}"
            elif len(away): why = f"person starts elsewhere {str(away.start.min())[:10]}"
            elif (fl - r.start).days > max_years * 365.25: why = f"open spell longer than {max_years:g} years (possibly stale)"
        if not why: floors[i] = fl
        review.append(dict(appointment_id=r.appointment_id, manager_id=r.manager_id, club_id=r.club_id, start=r.start, source_id=r.source_id,
                           floor=fl if not why else pd.NaT, years=round(((fl or r.start) - r.start).days / 365.25, 1) if fl is not None else None, skipped=why))
    return floors, pd.DataFrame(review)


def supersede(ap: pd.DataFrame, list_sid, keep_sids=(), today=None, cover=0.8, same_person=True):
    """A club's Wikipedia manager list (source list_sid, day-precise) replaces imprecise spells of other sources at that club, from the list's first date on.
    Another source's spell is dropped from attribution when
      * the same person has a list spell there overlapping it (the list has his exact dates), or
      * list spells of other people cover >= `cover` of its possible window (the list says someone else was in charge: usually an assistant or a stale end).
    Spells from keep_sids (hand-checked) and spells outside the list's period are kept. Returns (kept ap, dropped rows with reason)."""
    if list_sid is None or not (ap.source_id == list_sid).any(): return ap, ap.iloc[0:0].assign(reason=[])
    today = pd.Timestamp(today or pd.Timestamp.today().normalize())
    W = ap[ap.source_id == list_sid]
    drop, why = [], []
    for club, w in W.groupby("club_id"):
        lo = w.start.min()
        iv = sorted((r.start, r.end if pd.notna(r.end) else today) for r in w.itertuples())
        oth = ap[(ap.club_id == club) & (ap.source_id != list_sid) & ~ap.source_id.isin(keep_sids) & ~ap.role.isin(EXCL)]
        for i, r in oth.iterrows():
            s = max(_bounds(r.start, r.start_prec, False)[0], lo)
            e = min(_bounds(r.end, r.end_prec, True)[1], today)
            if s >= e: continue                                          # before the list's period: nothing to compare
            mine = w[(w.manager_id == r.manager_id) & (w.start <= e + pd.Timedelta(days=120)) & (w.end.fillna(today) >= s - pd.Timedelta(days=120))]
            if same_person and len(mine): drop.append(i); why.append("same person: list dates"); continue
            if len(mine): continue
            covered, cur = 0, s
            for a, b in iv:
                a, b = max(a, cur), min(b, e)
                if b > a: covered += (b - a).days; cur = b
            if covered >= cover * max((e - s).days, 1): drop.append(i); why.append("list names other people")
    return ap.drop(index=drop), ap.loc[drop].assign(reason=why)
