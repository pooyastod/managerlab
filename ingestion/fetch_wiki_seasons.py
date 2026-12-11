"""Download English Wikipedia pages that date manager changes, as wikitext -> data/raw/wikipedia_seasons/ (CC BY-SA 4.0, revision ids kept):
  * club season articles ("2005–06 Yeovil Town F.C. season"): the infobox names the manager(s), often "X (until 23 September) / Y (from 23 September)"
  * division season articles ("2005–06 Football League Championship"): the "Managerial changes" table, with vacancy and appointment dates
  * "List of Premier League managers" and every English "List of <club> managers" page
for every English club with league matches in the database, every season it played (1990 onwards). Then the Wikidata id of every person linked
from those manager fields and tables. Polite: batches of 50 titles per request, about one request a second, resumable (pages already saved are skipped).
Run on the machine with the database and internet:  python -m ingestion.fetch_wiki_seasons"""
import gzip, json, pathlib, re, sys, time, urllib.error, urllib.parse, urllib.request
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
OUT = ROOT / "data/raw/wikipedia_seasons"
import os
# Wikimedia asks scripted clients to identify themselves with a way to contact the operator: set FMAP_CONTACT (an email or URL) to include it
UA = "managerlab-football-research/1.0 (personal research project; polite, one request every few seconds" + (f"; {os.environ['FMAP_CONTACT']}" if os.environ.get("FMAP_CONTACT") else "") + ") python-urllib"
API = "https://en.wikipedia.org/w/api.php"
LAST = [0.0]


def get(params, tries=30):
    params = dict(params, format="json", formatversion="2")
    url = API + "?" + urllib.parse.urlencode(params)
    for i in range(tries):
        wait = 3.0 - (time.time() - LAST[0])
        if wait > 0: time.sleep(wait)
        LAST[0] = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            return json.loads(urllib.request.urlopen(req, timeout=90).read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 503):
                ra = e.headers.get("Retry-After"); w = int(ra) if ra and ra.isdigit() else 30 * (i + 1)
                print(f"  HTTP {e.code}, waiting {w}s", flush=True); time.sleep(w); continue
            raise
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"  network: {str(e)[:60]}, retry", flush=True); time.sleep(10 * (i + 1))
    raise RuntimeError("gave up: " + url[:200])


def label(y): return f"{y}–{str(y + 1)[2:]}" if y != 1999 else "1999–2000"


def division_titles(y, tier):
    L = label(y)
    if tier == 1:
        return [f"{L} FA Premier League", f"{L} Premier League"] if y >= 1992 else [f"{L} Football League First Division", f"{L} Football League"]
    if y < 1992:
        return [f"{L} Football League {['', '', 'Second', 'Third', 'Fourth'][tier]} Division", f"{L} Football League"]
    if y < 2004:
        return [f"{L} Football League {['', '', 'First', 'Second', 'Third'][tier]} Division", f"{L} Football League"]
    names = {2: "Championship", 3: "One", 4: "Two"}
    t = [f"{L} Football League {names[tier]}", f"{L} EFL {'Championship' if tier == 2 else 'League ' + names[tier]}"]
    if tier == 2: t.append(f"{L} Football League Championship")
    return t


def fetch_wikitext(titles, store, save=None, n=80):
    """titles not yet in store -> store[requested title] = dict(title, pageid, revid, text) or None when the page does not exist. Follows one redirect."""
    todo = [t for t in dict.fromkeys(titles) if t not in store]
    print(f"fetching {len(todo)} pages ({len(store)} already saved)", flush=True)
    for i in range(0, len(todo), n):
        batch = todo[i:i + n]
        got = export(batch)
        redir = {}
        for t in batch:
            v = got.get(t.replace("_", " "))
            if v is None: store[t] = None; continue
            m = REDIR.match(v[2])
            if m: redir[t] = m.group(1).strip(); continue
            store[t] = dict(title=t, pageid=v[0], revid=v[1], text=v[2])
        if redir:
            g2 = export(sorted(set(redir.values())))
            for t, tgt in redir.items():
                v = g2.get(tgt[0].upper() + tgt[1:]) or g2.get(tgt)
                store[t] = dict(title=tgt, pageid=v[0], revid=v[1], text=v[2]) if v else None
        print(f"  {min(i + n, len(todo))}/{len(todo)}", flush=True)
        if save: save()


def load_store(f):
    if not f.exists(): return {}
    with gzip.open(f, "rt", encoding="utf-8") as fh: return json.load(fh)


def save_store(f, store):
    tmp = f.with_suffix(".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as fh: json.dump(store, fh, ensure_ascii=False)
    tmp.replace(f)


LINK = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")


def person_links(txt):
    """links in the infobox manager fields and in tables of sections about managers"""
    out = set()
    for m in re.finditer(r"\|\s*(?:manager|head coach|managers)\s*=([^\n]*(?:\n(?!\s*\|)[^\n]*)*)", txt, re.I):
        out |= {l.strip() for l in LINK.findall(m.group(1))}
    for sec in re.split(r"\n==+", txt):
        head = sec.split("\n", 1)[0]
        if re.search(r"manager|coach", head, re.I):
            out |= {l.strip() for l in LINK.findall(sec)}
    return {l for l in out if l and ":" not in l and not re.search(r"F\.C\.|A\.F\.C\.|United|City|Town|Rovers|Athletic|Albion|Wanderers|season|League|Division|Cup|football", l)}


def plan(engine=None, wikidata=True):
    """-> dict(seasons=[club season titles], divisions=[...], lists=[...]); writes club_seasons.csv"""
    if engine is None: from database.connection import engine
    OUT.mkdir(parents=True, exist_ok=True)
    with engine.connect() as c:
        cs = pd.read_sql(text("""SELECT DISTINCT cl.club_id, cl.canonical_name AS club, cl.wikidata_id AS qid, s.start_year AS season, k.historical_division_level AS tier
            FROM matches m JOIN competitions k USING(competition_id) JOIN seasons s USING(season_id) JOIN clubs cl ON cl.club_id IN (m.home_team_id, m.away_team_id)
            WHERE k.country = 'England' AND k.competition_type = 'league' AND s.start_year >= 1990"""), c)
    print(f"English club-seasons: {len(cs)}, clubs: {cs.club_id.nunique()}", flush=True)
    # club article titles: the saved index first, then Wikidata sitelinks
    idx = ROOT / "data/raw/wikipedia_managers/index.csv"
    titles = {}
    if idx.exists():
        ix = pd.read_csv(idx)
        for r in ix[(ix.lang == "en") & (ix.kind == "club")].itertuples(): titles[int(r.club_id)] = r.title
    prev = OUT / "club_seasons.csv"
    if prev.exists():
        for r in pd.read_csv(prev).drop_duplicates("club_id").itertuples(): titles.setdefault(int(r.club_id), r.title)
    need = cs[~cs.club_id.isin(titles) & cs.qid.notna()].drop_duplicates("club_id")
    for i in range(0, len(need) if wikidata else 0, 50):
        b = need.iloc[i:i + 50]
        try: d = json.loads(urllib.request.urlopen(urllib.request.Request("https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(
            dict(action="wbgetentities", ids="|".join(b.qid), props="sitelinks", sitefilter="enwiki", format="json")), headers={"User-Agent": UA}), timeout=60).read())
        except Exception as e: print("  Wikidata sitelinks failed:", str(e)[:80], flush=True); continue
        for r in b.itertuples():
            t = d.get("entities", {}).get(r.qid, {}).get("sitelinks", {}).get("enwiki", {}).get("title")
            if t: titles[int(r.club_id)] = t
        time.sleep(1)
    print(f"club articles known for {sum(1 for c in cs.club_id.unique() if c in titles)} of {cs.club_id.nunique()} clubs", flush=True)
    cs["title"] = cs.club_id.map(titles)
    cs = cs.dropna(subset=["title"])
    cs["season_title"] = [f"{label(int(y))} {t} season" for y, t in zip(cs.season, cs.title)]
    cs.to_csv(OUT / "club_seasons.csv", index=False)

    div = []
    for y in range(1990, 2027):
        for tier in (1, 2, 3, 4): div += division_titles(y, tier)
    lists = ["List of Premier League managers"]
    if idx.exists():
        ix = pd.read_csv(idx)
        lists += ix[(ix.lang == "en") & (ix.kind == "list") & ix.club_id.isin(set(cs.club_id))].title.tolist()
    lists += [f"List of {t} managers" for t in sorted(set(cs.title))]
    lists += sorted(set(cs.title))                                          # the club articles themselves ('Managerial history' sections)
    return dict(seasons=cs.season_title.tolist(), divisions=div, lists=list(dict.fromkeys(lists)))


def api_fetch(titles, store, save=None, n=50, retry_missing=False):
    """Same as fetch_wikitext, through the API (50 titles per request, Retry-After honoured). Several requested titles may redirect to one page."""
    todo = [t for t in dict.fromkeys(titles) if t not in store or (retry_missing and store[t] is None)]
    print(f"fetching {len(todo)} pages ({len(store)} already saved)", flush=True)
    for i in range(0, len(todo), n):
        batch = todo[i:i + n]
        d = get(dict(action="query", prop="revisions", rvprop="content|ids", rvslots="main", redirects=1, titles="|".join(batch)))
        q = d.get("query", {}); back = {t: [t] for t in batch}
        for x in q.get("normalized", []) + q.get("redirects", []): back.setdefault(x["to"], []).extend(back.get(x["from"], [x["from"]]))
        got = set()
        for p in q.get("pages", []):
            for req in back.get(p["title"], [p["title"]]):
                if req not in batch: continue
                got.add(req)
                if p.get("missing") or "revisions" not in p: store[req] = None; continue
                rv = p["revisions"][0]
                store[req] = dict(title=p["title"], pageid=p.get("pageid"), revid=rv.get("revid"), text=rv["slots"]["main"]["content"])
        for t in batch:
            if t not in got: store[t] = None
        print(f"  {min(i + n, len(todo))}/{len(todo)}", flush=True)
        if save: save()


def main():
    p = plan(wikidata=True)
    store_f = OUT / "pages.json.gz"
    store = load_store(store_f)
    sv = lambda: save_store(store_f, store)
    for k in ("seasons", "divisions", "lists"):
        api_fetch(p[k], store, sv, retry_missing=(k != "seasons" or "--retry" in sys.argv)); sv()
    have = sum(1 for v in store.values() if v)
    print(f"pages saved: {have} of {len(store)} requested", flush=True)

    # people linked from manager fields -> Wikidata ids
    q_f = OUT / "person_qids.csv"
    known = pd.read_csv(q_f) if q_f.exists() else pd.DataFrame(columns=["link", "title", "qid"])
    done = set(known.link)
    links = set()
    for v in store.values():
        if v: links |= person_links(v["text"])
    sp_f = ROOT / "data/processed/research/wiki_seasons_spells.csv"          # every person linked from a spell (list pages included)
    if sp_f.exists(): links |= {l for l in pd.read_csv(sp_f).link.dropna() if isinstance(l, str)}
    todo = sorted(links - done)
    print(f"person links: {len(links)}, to resolve: {len(todo)}", flush=True)
    rows = []
    for i in range(0, len(todo), 50):
        b = todo[i:i + 50]
        d = get(dict(action="query", prop="pageprops", ppprop="wikibase_item", redirects=1, titles="|".join(b)))
        q = d.get("query", {}); back = {t: t for t in b}
        for n in q.get("normalized", []): back[n["to"]] = back.get(n["from"], n["from"])
        for r in q.get("redirects", []): back[r["to"]] = back.get(r["from"], r["from"])
        for p in q.get("pages", []):
            rows.append(dict(link=back.get(p["title"], p["title"]), title=p["title"], qid=(p.get("pageprops") or {}).get("wikibase_item")))
        if (i // 50) % 10 == 0: print(f"  {min(i + 50, len(todo))}/{len(todo)}", flush=True)
    pd.concat([known, pd.DataFrame(rows)], ignore_index=True).drop_duplicates("link").to_csv(q_f, index=False)
    print("== finished", flush=True)


def html_pages():
    """Rendered HTML of the division season pages and list pages that exist (their tables use templates for dates and names) -> html.json.gz"""
    store = load_store(OUT / "pages.json.gz")
    f = OUT / "html.json.gz"; html = load_store(f)
    want = [v["title"] for k, v in store.items() if v and (k.startswith("List of") or re.search(r"(Premier League|Football League|EFL|First Division)$", k))]
    want = [t for t in dict.fromkeys(want) if t not in html]
    print(f"rendering {len(want)} pages", flush=True)
    for i, t in enumerate(want):
        d = get(dict(action="parse", page=t, prop="text|revid", disableeditsection=1))
        p = d.get("parse")
        html[t] = dict(title=t, revid=p.get("revid"), html=p.get("text")) if p else None
        if i % 25 == 0:
            print(f"  {i + 1}/{len(want)}", flush=True); save_store(f, html)
    save_store(f, html)
    print("== finished html", flush=True)


if __name__ == "__main__":
    html_pages() if "--html" in sys.argv else main()
