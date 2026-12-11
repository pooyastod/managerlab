"""Load the dated manager spells parsed from Wikipedia 'list of managers' pages (source 'wikipedia_manager_lists', CC BY-SA 4.0).
Input (downloaded by ingestion.fetch_wiki_manager_lists): data/raw/wikipedia_managers/index.csv, the saved pages, person_qids.csv.
Per club one page is used: the one with the most day-precise spells since 1990 (list pages before club articles, English before native).
People: Wikidata id from the linked article -> existing manager (also through stored merges); else the same name among people already recorded at
that club; else a unique same-named manager of the right age/era; else a new manager (keyed by the Wikidata id when there is one).
These spells supersede imprecise LMA/Wikidata spells at the same club (see processing.manager_match_mapping.supersede); manual_review spells stay.
Run: python -m processing.load_wiki_lists   (idempotent; re-attributes the clubs it touches; writes data/processed/research/wiki_lists_*.csv)"""
import json, pathlib, re, sys, unicodedata
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
RAW = ROOT / "data/raw/wikipedia_managers"
SOURCE = "wikipedia_manager_lists"
FROM = pd.Timestamp("1988-01-01")
GENERIC = {"fc", "cf", "ac", "as", "ss", "afc", "sc", "list", "of", "managers", "head", "coaches", "club", "football", "de", "del", "the", "f", "c", "a"}


def _fold(s):
    s = "".join(ch for ch in unicodedata.normalize("NFKD", str(s)) if not unicodedata.combining(ch)).lower()
    for a, b in (("ø", "o"), ("ß", "ss"), ("ı", "i"), ("æ", "ae"), ("œ", "oe"), ("ð", "d"), ("þ", "th"), ("ł", "l"), ("đ", "d")): s = s.replace(a, b)
    return re.sub(r"[^a-z ]+", " ", s).split()


def pname(s):
    return " ".join(_fold(re.sub(r"\s*\(.*?\)", "", str(s))))


def source_id(conn):
    sid = conn.execute(text("SELECT source_id FROM data_sources WHERE source_name=:n"), {"n": SOURCE}).scalar()
    if sid is None:
        sid = conn.execute(text("""INSERT INTO data_sources(source_name, source_url, license, collection_date, reliability_notes)
            VALUES (:n, 'https://www.wikipedia.org/', 'CC BY-SA 4.0', CURRENT_DATE,
            'Wikipedia club manager lists (en + native language), day-precise dates; caretakers as marked on the page; revision ids in data/raw/wikipedia_managers/index.csv') RETURNING source_id"""),
            {"n": SOURCE}).scalar_one()
    return sid


def choose_pages(idx):
    """club_id -> parsed, end-filled spells of the best page"""
    from processing.wiki_lists import parse_page, fill_ends
    out, log = {}, []
    for cid, g in idx.dropna(subset=["file"]).groupby("club_id"):
        best = None
        for r in g.itertuples():
            f = RAW / str(r.file)
            if not f.exists(): continue
            try: d = parse_page(f.read_text(encoding="utf-8"), r.lang, strict=(r.kind == "club"))
            except Exception as e: log.append(dict(club_id=cid, lang=r.lang, title=r.title, n=0, note="parse error " + str(e)[:80])); continue
            n = int(((d.start >= FROM) & d.start_prec.isin(["day", "month"])).sum()) if len(d) else 0
            log.append(dict(club_id=cid, lang=r.lang, title=r.title, n=n, note=""))
            score = (n, r.kind == "list", r.lang == "en")
            if n >= 3 and (best is None or score > best[0]): best = (score, d, r)
        if best:
            d = fill_ends(best[1]); r = best[2]
            d = d[(d.end.isna() & d.open_end) | (d.end >= FROM) | (d.start >= FROM)]
            out[cid] = d.assign(lang=r.lang, title=r.title, revid=getattr(r, "revid", ""), club=r.club, country=r.country)
    # a page chosen for two clubs (a wrong Wikidata id on one of them, e.g. Lazio carrying Roma's) is kept only where the club name fits the page
    from collections import defaultdict
    by = defaultdict(list)
    for cid, d in out.items(): by[d.title.iloc[0]].append(cid)
    for t, cids in by.items():
        if len(cids) < 2: continue
        tt = set(_fold(t)) - GENERIC
        keep = [c for c in cids if set(_fold(out[c].club.iloc[0])) - GENERIC & tt]
        for c in cids:
            if c not in keep or len(keep) != 1:
                log.append(dict(club_id=c, lang=out[c].lang.iloc[0], title=t, n=0, note="page shared with another club: dropped")); del out[c]
    return out, pd.DataFrame(log)


class People:
    def __init__(self, conn):
        from processing.decisions import key_to_id
        from processing.merge import merge_map
        self.c = conn; self.redirect = merge_map(conn); self.k2i = key_to_id(conn)
        m = pd.read_sql(text("SELECT manager_id, canonical_name, wikidata_id, date_of_birth FROM managers"), conn, parse_dates=["date_of_birth"])
        al = pd.read_sql(text("SELECT manager_id, alias FROM manager_aliases"), conn)
        self.qid = {q: int(i) for q, i in zip(m.wikidata_id, m.manager_id) if isinstance(q, str)}
        self.dob = {int(i): b for i, b in zip(m.manager_id, m.date_of_birth) if pd.notna(b)}
        names = pd.concat([m[["manager_id", "canonical_name"]].rename(columns={"canonical_name": "n"}), al.rename(columns={"alias": "n"})])
        names["k"] = names.n.map(pname)
        self.byname = names.groupby("k").manager_id.agg(lambda s: sorted(set(int(x) for x in s))).to_dict()
        ap = pd.read_sql(text("SELECT manager_id, club_id, start_date, end_date FROM manager_appointments"), conn, parse_dates=["start_date", "end_date"])
        self.at_club = ap.groupby("club_id").manager_id.agg(lambda s: set(int(x) for x in s)).to_dict()
        self.era = ap.groupby("manager_id").agg(f=("start_date", "min"), l=("start_date", "max")).to_dict("index")
        self.created, self.adopted = [], []
        self.has_qid = set(self.qid.values())

    def _era(self, mid, d):
        e = self.era.setdefault(mid, {"f": d, "l": d})
        e["f"] = d if pd.isna(e["f"]) else min(e["f"], d); e["l"] = d if pd.isna(e["l"]) else max(e["l"], d)

    def _adopt(self, mid, qid, start):
        """a name match for a linked Wikipedia person: the record gets his Wikidata id if it has none (and nobody else has it)"""
        self._era(mid, start)
        if qid and mid not in self.has_qid and qid not in self.qid:
            self.c.execute(text("UPDATE managers SET wikidata_id=:q WHERE manager_id=:m AND wikidata_id IS NULL"), {"q": qid, "m": mid})
            self.qid[qid] = mid; self.has_qid.add(mid); self.adopted.append(dict(manager_id=mid, qid=qid))
        return mid

    def _alive(self, mid):
        while True:
            row = self.c.execute(text("SELECT external_ids->>'pkey' FROM managers WHERE manager_id=:m"), {"m": mid}).scalar()
            if row is None: return None
            k = self.redirect.get(row, row)
            nid = self.k2i.get(k, mid)
            if nid == mid: return mid
            mid = nid

    def plausible(self, mid, d):
        b = self.dob.get(mid)
        if b is not None: return 25 <= (d - b).days / 365.25 <= 78
        e = self.era.get(mid)
        return e is not None and pd.notna(e["f"]) and e["f"] - pd.Timedelta(days=15 * 365) <= d <= e["l"] + pd.Timedelta(days=15 * 365)

    def find(self, name, qid, club, start, lang, link):
        """-> (manager_id, how)"""
        if qid:
            k = self.redirect.get(qid, qid)
            if k in self.k2i: return self.k2i[k], "qid"
            if qid in self.qid: return self.qid[qid], "qid"
        k = pname(name); cands = self.byname.get(k, [])
        here = [m for m in cands if m in self.at_club.get(club, set())]
        if len(here) == 1: return self._adopt(here[0], qid, start), "name@club"
        ok = [m for m in cands if self.plausible(m, start) and (not qid or m not in self.has_qid)]
        if len(ok) == 1: return self._adopt(ok[0], qid, start), "name+era"
        # new person
        key = qid or (f"wpl:{lang}:{link}" if link else f"wpl:{lang}:{club}:{k}")
        k2 = self.redirect.get(key, key)
        if k2 in self.k2i: return self.k2i[k2], "wpl_key"
        mid = self.c.execute(text("INSERT INTO managers(canonical_name, wikidata_id, external_ids) VALUES (:n,:q,CAST(:e AS jsonb)) RETURNING manager_id"),
                             {"n": name, "q": qid or None, "e": json.dumps({"pkey": key, "created_by": SOURCE})}).scalar_one()
        self.k2i[key] = mid; self.byname.setdefault(k, []).append(mid)
        if qid: self.qid[qid] = mid; self.has_qid.add(mid)
        self._era(mid, start)
        self.created.append(dict(manager_id=mid, name=name, qid=qid, key=key))
        return mid, "new"


def _drop_created(conn):
    """Managers this loader created last time and that nothing else now refers to are removed before the reload (so a better match this time
    does not leave a duplicate person behind)."""
    ids = {int(r[0]) for r in conn.execute(text("SELECT manager_id FROM managers WHERE external_ids->>'created_by' = :s"), {"s": SOURCE})}
    f = ROOT / "data/processed/research/wiki_lists_new_managers.csv"           # first run had no created_by marker
    if f.exists() and f.stat().st_size > 5:
        try: ids |= {int(x) for x in pd.read_csv(f).manager_id}
        except Exception: pass
    if not ids: return 0
    keep = {int(r[0]) for r in conn.execute(text("""SELECT manager_id FROM manager_appointments WHERE manager_id = ANY(:i)
        UNION SELECT manager_id FROM match_managers WHERE manager_id = ANY(:i) AND attribution_confidence = 'VERIFIED'
        UNION SELECT manager_id FROM trophies WHERE manager_id = ANY(:i) UNION SELECT manager_id FROM manager_season_claims WHERE manager_id = ANY(:i)"""), {"i": list(ids)})}
    gone = [i for i in ids if i not in keep]
    if gone:
        conn.execute(text("DELETE FROM match_managers WHERE manager_id = ANY(:i)"), {"i": gone})
        conn.execute(text("DELETE FROM manager_aliases WHERE manager_id = ANY(:i)"), {"i": gone})
        conn.execute(text("DELETE FROM managers WHERE manager_id = ANY(:i)"), {"i": gone})
    print(f"wikipedia lists: removed {len(gone)} managers created by the previous load")
    return len(gone)


def load(conn, write=True):
    """(Re)insert all Wikipedia-list spells. Returns the clubs touched (old and new)."""
    sid = source_id(conn)
    old = {int(r[0]) for r in conn.execute(text("SELECT DISTINCT club_id FROM manager_appointments WHERE source_id=:s"), {"s": sid})}
    conn.execute(text("UPDATE match_managers SET appointment_id=NULL WHERE appointment_id IN (SELECT appointment_id FROM manager_appointments WHERE source_id=:s)"), {"s": sid})
    conn.execute(text("DELETE FROM manager_appointments WHERE source_id=:s"), {"s": sid})
    _drop_created(conn)
    if not (RAW / "index.csv").exists(): return old
    idx = pd.read_csv(RAW / "index.csv")
    ok = {int(i) for i in pd.read_sql(text("SELECT club_id FROM clubs"), conn).club_id}
    idx = idx[idx.club_id.isin(ok)]
    pq = pd.read_csv(RAW / "person_qids.csv") if (RAW / "person_qids.csv").exists() else pd.DataFrame(columns=["lang", "title", "qid"])
    qmap = {(l, t): q for l, t, q in zip(pq.lang, pq.title, pq.qid) if isinstance(q, str) and q.startswith("Q")}
    pages, plog = choose_pages(idx)
    ppl = People(conn); recs, rep = [], []
    for cid, d in pages.items():
        for r in d.itertuples():
            qid = qmap.get((r.lang, r.link)) if isinstance(r.link, str) else None
            mid, how = ppl.find(r.name, qid, int(cid), r.start, r.lang, r.link if isinstance(r.link, str) else None)
            mid = ppl._alive(mid) or mid
            exact = r.start_prec == "day" and (r.end_prec == "day" or pd.isna(r.end))
            recs.append(dict(m=mid, c=int(cid), sd=r.start.date(), sp=r.start_prec, ed=None if pd.isna(r.end) else r.end.date(), ep=None if pd.isna(r.end) else r.end_prec,
                             role="caretaker" if r.caretaker else "permanent", s=sid, conf="HIGH" if exact else "MEDIUM",
                             rec=json.dumps(dict(lang=r.lang, page=r.title, revid=str(r.revid), name=r.name, link=r.link if isinstance(r.link, str) else None, qid=qid,
                                                 matched=how, end_inferred=bool(r.end_inferred)), ensure_ascii=False) + ("|end_inferred_from_successor" if r.end_inferred else "")))
            rep.append(dict(club_id=cid, club=r.club, page=r.title, name=r.name, link=r.link, qid=qid, manager_id=mid, matched=how, start=r.start.date(),
                            end=None if pd.isna(r.end) else r.end.date(), caretaker=r.caretaker))
    for i in range(0, len(recs), 2000):
        conn.execute(text("""INSERT INTO manager_appointments(manager_id,club_id,start_date,start_precision,end_date,end_precision,role,source_id,source_record,confidence_level)
            VALUES (:m,:c,:sd,:sp,:ed,:ep,:role,:s,:rec,:conf) ON CONFLICT (manager_id,club_id,start_date,source_id) DO NOTHING"""), recs[i:i + 2000])
    if write:
        out = ROOT / "data/processed/research"; out.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(rep).to_csv(out / "wiki_lists_spells.csv", index=False)
        plog.to_csv(out / "wiki_lists_pages.csv", index=False)
        pd.DataFrame(ppl.created).to_csv(out / "wiki_lists_new_managers.csv", index=False)
        pd.DataFrame(ppl.adopted).to_csv(out / "wiki_lists_qids_attached.csv", index=False)
    r = pd.DataFrame(rep)
    if len(r): print(f"wikipedia lists: {len(pages)} clubs, {len(recs)} spells; matched by", r.matched.value_counts().to_dict(), f"; Wikidata ids attached to {len(ppl.adopted)} records")
    dup = conn.execute(text("SELECT wikidata_id, string_agg(canonical_name, ' / ') FROM clubs WHERE wikidata_id IS NOT NULL GROUP BY 1 HAVING COUNT(*) > 1")).fetchall()
    if dup: print("clubs sharing one Wikidata id (fix the wrong one):", dup)
    return old | set(int(c) for c in pages)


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
