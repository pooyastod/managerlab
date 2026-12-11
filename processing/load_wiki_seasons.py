"""Load dated English manager spells built from Wikipedia season articles (source 'wikipedia_season_articles', CC BY-SA 4.0).
Input (saved by ingestion.fetch_wiki_seasons): data/raw/wikipedia_seasons/pages.json.gz, club_seasons.csv, person_qids.csv.
Spells come from processing.wiki_seasons.build_spells: the club season infobox, the division's managerial-changes table and the Premier League managers list.
People are matched like the Wikipedia lists (Wikidata id of the linked article, else the same name at the club, else a unique plausible name, else new).
Writes data/processed/research/wiki_seasons_spells.csv (every spell with its evidence pages) for checking.
Run: python -m processing.load_wiki_seasons   (idempotent; re-attributes the clubs it touches)"""
import json, pathlib, re, sys
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
RAW = ROOT / "data/raw/wikipedia_seasons"
SOURCE = "wikipedia_season_articles"


def source_id(conn):
    sid = conn.execute(text("SELECT source_id FROM data_sources WHERE source_name=:n"), {"n": SOURCE}).scalar()
    if sid is None:
        sid = conn.execute(text("""INSERT INTO data_sources(source_name, source_url, license, collection_date, reliability_notes)
            VALUES (:n, 'https://en.wikipedia.org/', 'CC BY-SA 4.0', CURRENT_DATE,
            'English Wikipedia club season articles (infobox manager field), division season articles (managerial changes tables) and the List of Premier League managers. Dates the pages do not give are bounds (precision by/after), never guessed. Revision ids in data/raw/wikipedia_seasons/pages.json.gz') RETURNING source_id"""),
            {"n": SOURCE}).scalar_one()
    return sid


def club_titles(cs):
    """Wikipedia club article title -> club_id (the club season list plus the saved manager-list index)"""
    t = {r.title: int(r.club_id) for r in cs.drop_duplicates("club_id").itertuples()}
    ix = ROOT / "data/raw/wikipedia_managers/index.csv"
    if ix.exists():
        x = pd.read_csv(ix)
        for r in x[(x.lang == "en") & (x.kind == "club")].itertuples(): t.setdefault(r.title, int(r.club_id))
    return t


def _cfold(s):
    from processing.wiki_lists import _FOLD
    s = _FOLD(str(s or "")).replace("&", "and")
    s = re.sub(r"\b(a\.?f\.?c|f\.?c|football club)\b\.?", " ", s)
    return " ".join(re.findall(r"[a-z0-9]+", s))


def club_names(cs, titles):
    """folded club name (canonical name or article title without F.C.) -> club_id, only where unambiguous"""
    cand = {}
    for r in cs.drop_duplicates("club_id").itertuples(): cand.setdefault(_cfold(r.club), set()).add(int(r.club_id))
    for t, cid in titles.items(): cand.setdefault(_cfold(t), set()).add(cid)
    return {k: next(iter(v)) for k, v in cand.items() if len(v) == 1 and k}


def match_bounds(conn, club_ids):
    """(club_id, season) -> (first, last) league match date"""
    d = pd.read_sql(text("""SELECT cl AS club_id, s.start_year AS season, MIN(m.match_date) AS first, MAX(m.match_date) AS last
        FROM (SELECT match_id, competition_id, season_id, match_date, home_team_id AS cl FROM matches UNION ALL SELECT match_id, competition_id, season_id, match_date, away_team_id FROM matches) m
        JOIN competitions k USING(competition_id) JOIN seasons s USING(season_id)
        WHERE k.competition_type = 'league' AND k.country = 'England' GROUP BY cl, s.start_year"""), conn, parse_dates=["first", "last"])
    return {(int(r.club_id), int(r.season)): (r.first, r.last) for r in d.itertuples()}


def build_all(bounds=None):
    """-> DataFrame of spells for every English club (pure, given the saved pages)"""
    from ingestion.fetch_wiki_seasons import load_store
    from processing import wiki_seasons as W
    st = load_store(RAW / "pages.json.gz")
    cs = pd.read_csv(RAW / "club_seasons.csv")
    titles = club_titles(cs)
    # infoboxes
    ent, rev = {}, {}
    for r in cs.itertuples():
        v = st.get(r.season_title)
        if not v: continue
        e = W.parse_infobox(v["text"], int(r.season))
        if e: ent.setdefault(int(r.club_id), {})[int(r.season)] = e; rev[(int(r.club_id), int(r.season))] = f"{v['title']}@{v['revid']}"
    # managerial changes tables
    ch = []
    for k, v in st.items():
        if not v: continue
        m = re.match(r"(\d{4})[–-]\d{2,4} (?:FA Premier League|Premier League|Football League|EFL)", k)
        if not m: continue
        d = W.parse_changes(v["text"], int(m.group(1)))
        if len(d): ch.append(d.assign(season=int(m.group(1)), page=f"{v['title']}@{v['revid']}"))
    ch = pd.concat(ch, ignore_index=True) if ch else pd.DataFrame(columns=["club_link", "season"])
    names = club_names(cs, titles)
    ch["club_id"] = [titles.get(t) if isinstance(t, str) and t in titles else names.get(_cfold(x)) for t, x in zip(ch.club_link, ch.club_text)]
    # Premier League list
    pl = st.get("List of Premier League managers")
    pl = W.parse_pl_list(pl["text"]).assign(club_id=lambda d: d.club_link.map(titles)) if pl else pd.DataFrame(columns=["club_id"])
    # each club's own "List of <club> managers" page
    lists = []
    for t, cid in titles.items():
        v = st.get(f"List of {t} managers")
        if v and v["title"] in (f"List of {t} managers", t):            # a redirect to another club's list (old Wimbledon -> AFC Wimbledon) is not this club's
            d = W.parse_club_list(v["text"])
            if len(d): lists.append(d.assign(club_id=cid, page=f"{v['title']}@{v['revid']}"))
    for k, v in st.items():                                   # list pages found under another title (the saved index)
        if v and k.startswith("List of") and k != "List of Premier League managers" and v["title"] not in {x.page.iloc[0].split("@")[0] for x in lists}:
            cid = titles.get(re.sub(r"^List of (.*) managers$", r"\1", v["title"]))
            if cid:
                d = W.parse_club_list(v["text"])
                if len(d): lists.append(d.assign(club_id=cid, page=f"{v['title']}@{v['revid']}"))
    # club articles: the 'Managerial history' section (years only), used where nothing better covers a period
    for t, cid in titles.items():
        v = st.get(t) or st.get(f"List of {t} managers")
        if v and v["title"] == t:
            d = W.parse_history(v["text"])
            if len(d): lists.append(d.assign(club_id=cid, page=f"{v['title']}@{v['revid']}"))
    lists = pd.concat(lists, ignore_index=True) if lists else pd.DataFrame(columns=["club_id"])
    lists = lists[lists.start >= "1980-01-01"] if len(lists) else lists
    pl = pd.concat([pl, lists], ignore_index=True)
    out = []
    lpage = {int(c): p for c, p in zip(lists.club_id, lists.page)} if len(lists) else {}
    for cid in set(pl.club_id.dropna().astype(int)) - set(ent): ent[cid] = {}
    for cid, E in ent.items():
        b = {s: v for (c, s), v in (bounds or {}).items() if c == cid}
        sp = W.build_spells(E, ch[ch.club_id == cid], pl[pl.club_id == cid] if len(pl) else None, b)
        for x in sp:
            out.append(dict(club_id=cid, **{k: v for k, v in x.items() if k != "seasons"}, first_season=x["seasons"][0], last_season=x["seasons"][-1],
                            pages=(lpage.get(cid, "List of Premier League managers") if x.get("from_list") else ";".join(rev[(cid, s)] for s in x["seasons"] if (cid, s) in rev))))
    out = _merge_same(pd.DataFrame(out))
    stats = dict(club_seasons=len(cs), with_article=sum(len(v) for v in ent.values()), changes_rows=len(ch), changes_matched=int(ch.club_id.notna().sum()), exact_rows=len(pl),
                 list_clubs=int(lists.club_id.nunique()) if len(lists) else 0)
    return out, stats


def _merge_same(sp):
    """one spell per person and stint at a club: overlapping records of the same person (a season-article spell and the same spell refined by a list)
    become one, from the earliest start to the latest end, each date keeping its own precision"""
    if sp.empty: return sp
    sp = sp.assign(_k=[("w:" + l) if isinstance(l, str) else ("n:" + str(n).lower()) for l, n in zip(sp.link, sp.name)]).sort_values(["club_id", "_k", "start"])
    rows = []
    for (c, k), g in sp.groupby(["club_id", "_k"], sort=False):
        cur = None
        for r in g.to_dict("records"):
            end = r["end"] if pd.notna(r["end"]) else pd.Timestamp.max
            if cur is not None and r["start"] <= cur["_e"] + pd.Timedelta(days=1):
                if end > cur["_e"]: cur.update(end=r["end"], end_prec=r["end_prec"], _e=end)
                cur["caretaker"] = cur["caretaker"] and r["caretaker"]
                cur["pages"] = ";".join(dict.fromkeys((cur["pages"] or "").split(";") + (r["pages"] or "").split(";")))
                cur["first_season"] = min(cur["first_season"], r["first_season"]); cur["last_season"] = max(cur["last_season"], r["last_season"])
                continue
            if cur is not None: rows.append(cur)
            cur = dict(r, _e=end)
        rows.append(cur)
    return pd.DataFrame(rows).drop(columns=["_k", "_e"])


def load(conn, write=True):
    """(Re)insert every season-article spell. Returns the clubs touched (old and new)."""
    from processing.load_wiki_lists import People
    sid = source_id(conn)
    old = {int(r[0]) for r in conn.execute(text("SELECT DISTINCT club_id FROM manager_appointments WHERE source_id=:s"), {"s": sid})}
    conn.execute(text("UPDATE match_managers SET appointment_id=NULL WHERE appointment_id IN (SELECT appointment_id FROM manager_appointments WHERE source_id=:s)"), {"s": sid})
    conn.execute(text("DELETE FROM manager_appointments WHERE source_id=:s"), {"s": sid})
    if not (RAW / "pages.json.gz").exists(): return old
    sp, stats = build_all(match_bounds(conn, None))
    print("season articles:", stats, f"spells: {len(sp)}")
    pq = pd.read_csv(RAW / "person_qids.csv") if (RAW / "person_qids.csv").exists() else pd.DataFrame(columns=["link", "qid"])
    qmap = {l: q for l, q in zip(pq.link, pq.qid) if isinstance(q, str) and q.startswith("Q")}
    ok = {int(i) for i in pd.read_sql(text("SELECT club_id FROM clubs"), conn).club_id}
    sp = sp[sp.club_id.isin(ok)]
    ppl = People(conn); recs, rep = [], []
    for r in sp.itertuples():
        link = r.link if isinstance(r.link, str) else None
        qid = qmap.get(link) if link else None
        mid, how = ppl.find(r.name, qid, int(r.club_id), r.start if r.start_prec != "by" else r.start, "en", link)
        mid = ppl._alive(mid) or mid
        exact = r.start_prec == "day" and r.end_prec == "day"
        recs.append(dict(m=mid, c=int(r.club_id), sd=r.start.date(), sp=r.start_prec, ed=None if pd.isna(r.end) else r.end.date(), ep=None if pd.isna(r.end) else r.end_prec,
                         role="caretaker" if r.caretaker else "permanent", s=sid, conf="HIGH" if exact else "MEDIUM",
                         rec=json.dumps(dict(pages=r.pages, name=r.name, link=link, qid=qid, matched=how, joint=bool(r.joint)), ensure_ascii=False)))
        rep.append(dict(club_id=r.club_id, name=r.name, link=link, qid=qid, manager_id=mid, matched=how, start=r.start.date(), start_prec=r.start_prec,
                        end=None if pd.isna(r.end) else r.end.date(), end_prec=r.end_prec, caretaker=r.caretaker, joint=r.joint, pages=r.pages))
    # the insert keeps one record per (manager, club, start): keep the longest
    recs = sorted(recs, key=lambda r: (r["ed"] is None, r["ed"] or 0), reverse=True)
    seen, uniq = set(), []
    for r in recs:
        k = (r["m"], r["c"], r["sd"])
        if k not in seen: seen.add(k); uniq.append(r)
    recs = uniq
    for i in range(0, len(recs), 2000):
        conn.execute(text("""INSERT INTO manager_appointments(manager_id,club_id,start_date,start_precision,end_date,end_precision,role,source_id,source_record,confidence_level)
            VALUES (:m,:c,:sd,:sp,:ed,:ep,:role,:s,:rec,:conf) ON CONFLICT (manager_id,club_id,start_date,source_id) DO NOTHING"""), recs[i:i + 2000])
    if write:
        out = ROOT / "data/processed/research"; out.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(rep).to_csv(out / "wiki_seasons_spells.csv", index=False)
    r = pd.DataFrame(rep)
    if len(r): print(f"season articles: {r.club_id.nunique()} clubs, {len(recs)} spells; matched by", r.matched.value_counts().to_dict())
    return old | set(int(c) for c in sp.club_id)


def main(eng=None):
    if eng is None:
        from database.connection import engine as eng
    from processing.decisions import reattribute
    with eng.begin() as c:
        clubs = load(c)
        print(f"re-attributing {len(clubs)} clubs")
        reattribute(c, clubs)


if __name__ == "__main__":
    main()
