"""Download Wikipedia pages that list a club's managers with exact dates -> data/raw/wikipedia_managers/<lang>/<title>.html
For every club with league matches: find its Wikipedia article (Wikidata sitelinks when the club has a Wikidata id, otherwise a search
checked against Wikidata 'football club'), then look for a dedicated list page ("List of X managers", "Liste der Trainer von X",
"Allenatori del X", "Anexo:Entrenadores del X", "Liste des entraîneurs du X", "Lista de treinadores do X", "Lijst van trainers van X")
in English and in the club's own language, and save the list pages plus the club articles (many have a dated manager table).
Polite (~1 request/second, backs off on 429), resumable (index.csv), text CC BY-SA 4.0 (revision ids kept).
Run on a machine with internet and the database:  python -m ingestion.fetch_wiki_manager_lists [--limit N]"""
import csv, json, pathlib, re, sys, threading, time, unicodedata, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
from sqlalchemy import text
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
OUT = ROOT / "data/raw/wikipedia_managers"; INDEX = OUT / "index.csv"
UA = "fmap-football-analytics/1.0 (personal research project; polite, ~1 request/second)"
NATIVE = {"Germany": "de", "Italy": "it", "Spain": "es", "France": "fr", "Portugal": "pt", "Netherlands": "nl", "Belgium": "nl", "Turkey": "tr", "Greece": "el"}
LIST_QUERY = {  # lang -> (search phrase template, title must start with / contain)
    "en": ("List of {t} managers", ("List of",), ("manager", "coach")),
    "de": ("Liste der Trainer {t}", ("Liste der Trainer",), ("Trainer",)),
    "it": ("Allenatori {t}", ("Allenatori",), ("Allenatori",)),
    "es": ("Anexo:Entrenadores {t}", ("Anexo:Entrenadores",), ("Entrenadores",)),
    "fr": ("Liste des entraîneurs {t}", ("Liste des entraîneurs",), ("entraîneurs",)),
    "pt": ("Lista de treinadores {t}", ("Lista de treinadores",), ("treinadores",)),
    "nl": ("Lijst van trainers {t}", ("Lijst van trainers",), ("trainers",)),
    "tr": ("{t} teknik direktörleri", ("",), ("teknik direktör",)),
}
GENERIC = {"fc", "f", "c", "afc", "cf", "sc", "ac", "as", "ss", "us", "sv", "vfb", "vfl", "tsv", "fk", "sk", "kv", "kvc", "rc", "rcd", "cd", "ud", "sd",
           "club", "football", "futbol", "fútbol", "calcio", "de", "del", "la", "le", "les", "du", "the", "and", "city", "united", "town", "real", "athletic",
           "olympique", "sporting", "1", "04", "05", "09", "1860", "1899", "1900", "1910", "1906", "of", "van", "von", "list", "managers"}
# club Wikidata ids that a name search got wrong: (canonical_name, country) -> correct id; written to clubs before fetching
QID_FIX = {("Lazio Roma", "Italy"): "Q2609"}          # search for "Lazio Roma" returned AS Roma (Q2739)
LAST = [0.0]; LOCK = threading.Lock(); GAP = 1.0           # <= 1 request/second (Wikipedia answers 429 to parallel parse requests)


def _slot():
    with LOCK:
        wait = GAP - (time.time() - LAST[0])
        if wait > 0: time.sleep(wait)
        LAST[0] = time.time()


def get(url, tries=6, raw=False):
    for i in range(tries):
        _slot()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            body = urllib.request.urlopen(req, timeout=60).read().decode("utf-8")
            return body if raw else json.loads(body)
        except urllib.error.HTTPError as e:
            if e.code in (429, 503):
                print(f"  HTTP {e.code}, waiting {20 * (i + 1)}s", flush=True); time.sleep(20 * (i + 1)); continue
            if e.code == 404 and raw: return None
            raise
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"  network: {str(e)[:60]}, retry", flush=True); time.sleep(10 * (i + 1))
    raise RuntimeError("gave up: " + url)


def api(lang, **p):
    p.update(format="json", formatversion="2")
    return get(f"https://{lang}.wikipedia.org/w/api.php?" + urllib.parse.urlencode(p))


def wd(**p):
    p.update(format="json")
    return get("https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(p))


def strip(s):
    return "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch)).lower()


def tokens(s):
    return {t for t in re.findall(r"[a-z0-9]+", strip(s)) if t not in GENERIC and len(t) > 1}


def sitelinks(qids):
    out = {}
    for i in range(0, len(qids), 50):
        r = wd(action="wbgetentities", ids="|".join(qids[i:i + 50]), props="sitelinks|claims")
        for q, e in r.get("entities", {}).items():
            out[q] = {k[:-4]: v["title"] for k, v in e.get("sitelinks", {}).items() if k.endswith("wiki") and len(k) <= 6}
    return out


def find_club(name, country):
    """search enwiki; accept the first hit whose Wikidata item is a football club (P31 Q476028) and shares a name token"""
    def close(a, b):
        return bool(a & b) or any(len(x) >= 4 and len(y) >= 4 and (x.startswith(y) or y.startswith(x)) for x in a for y in b)
    r = api("en", action="query", list="search", srsearch=f"{name} football club {country}", srlimit=5)
    for h in r.get("query", {}).get("search", []):
        if not close(tokens(h["title"]), tokens(name)): continue
        pp = api("en", action="query", prop="pageprops", titles=h["title"], redirects=1)
        page = pp["query"]["pages"][0]
        q = page.get("pageprops", {}).get("wikibase_item")
        if not q: continue
        e = wd(action="wbgetentities", ids=q, props="claims")["entities"][q]
        p31 = {c["mainsnak"].get("datavalue", {}).get("value", {}).get("id") for c in e.get("claims", {}).get("P31", [])}
        if "Q476028" in p31 or "Q103229495" in p31 or "Q847017" in p31: return q
    return None


GUESS = {"en": ["List of {t} managers", "List of {t} head coaches"], "de": ["Liste der Trainer von {t}", "Liste der Trainer des {t}"],
         "it": ["Allenatori del {t}", "Allenatori dell'{t}", "Allenatori della {t}"], "es": ["Anexo:Entrenadores del {t}", "Anexo:Entrenadores de la {t}"],
         "fr": ["Liste des entraîneurs du {t}", "Liste des entraîneurs de l'{t}", "Liste des entraîneurs de {t}"], "pt": ["Lista de treinadores do {t}"],
         "nl": ["Lijst van trainers van {t}"]}


def guess_list(lang, club_title):
    """exact title guesses (one request): the usual naming of a club's manager list on that wiki"""
    base = re.sub(r"\s*\(.*\)$", "", club_title)
    cands = [g.format(t=base) for g in GUESS.get(lang, [])]
    if not cands: return None
    r = api(lang, action="query", titles="|".join(cands), redirects=1)
    _, starts, must = LIST_QUERY[lang]
    for p in r.get("query", {}).get("pages", []):          # a guess that redirects to the club article itself is not a list page
        t = p.get("title", "")
        if p.get("missing") or "invalid" in p or t == club_title: continue
        if any(m.lower() in t.lower() for m in must): return t
    return None


def find_list(lang, club_title):
    g = guess_list(lang, club_title)
    if g: return g
    tmpl, starts, must = LIST_QUERY[lang]
    r = api(lang, action="query", list="search", srsearch=tmpl.format(t=club_title), srlimit=8, srnamespace="0|104")
    want = tokens(club_title)
    best = None
    for h in r.get("query", {}).get("search", []):
        t = h["title"]
        if starts != ("",) and not t.startswith(starts): continue
        if not any(m.lower() in t.lower() for m in must): continue
        ov = len(tokens(t) & want)
        if ov and (best is None or ov > best[0]): best = (ov, t)
    return best[1] if best else None


def save(lang, title):
    f = OUT / lang / (re.sub(r"[^\w\-]+", "_", title)[:150] + ".html")
    if f.exists(): return f, None
    r = api(lang, action="parse", page=title, prop="text|revid", redirects=1)
    if "parse" not in r: return None, None
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(r["parse"]["text"], encoding="utf-8")
    return f, r["parse"].get("revid")


def main(eng=None, limit=None):
    if eng is None:
        from database.connection import engine as eng
    OUT.mkdir(parents=True, exist_ok=True)
    fixed = apply_qid_fixes(eng)
    with eng.begin() as c:
        clubs = pd.read_sql(text("""WITH lm AS (SELECT x.club_id FROM matches m JOIN competitions co USING(competition_id)
                CROSS JOIN LATERAL (VALUES (m.home_team_id),(m.away_team_id)) x(club_id) WHERE co.competition_type='league')
            SELECT cl.club_id, cl.canonical_name, cl.country, cl.wikidata_id, COUNT(*) AS n FROM lm JOIN clubs cl USING(club_id)
            GROUP BY 1,2,3,4 HAVING COUNT(*) >= 30 ORDER BY n DESC"""), c)
    if INDEX.exists() and "--retry-none" in sys.argv:                 # clubs whose Wikipedia article was not found before: try again
        ix = pd.read_csv(INDEX); ix[ix.kind != "none"].to_csv(INDEX, index=False)
    if INDEX.exists() and fixed:                                     # clubs whose id was corrected: fetch again
        ix = pd.read_csv(INDEX); ix[~ix.club_id.isin(fixed)].to_csv(INDEX, index=False)
    done = set(pd.read_csv(INDEX).club_id) if INDEX.exists() else set()
    used = set(clubs.wikidata_id.dropna())                           # ids already taken by some club: a search hit equal to one is someone else
    if INDEX.exists():
        ix = pd.read_csv(INDEX, dtype=str); used |= set(ix.qid.dropna()[ix.qid.dropna() != ""])
    clubs = clubs[~clubs.club_id.isin(done)]
    if limit: clubs = clubs.head(limit)
    print(f"clubs to do: {len(clubs)}")
    links = sitelinks([q for q in clubs.wikidata_id.dropna().unique()])
    new = not INDEX.exists()
    with open(INDEX, "a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new: w.writerow(["club_id", "club", "country", "qid", "lang", "kind", "title", "file", "revid"])
        def work(r):
            q = r.wikidata_id if isinstance(r.wikidata_id, str) else find_club(r.canonical_name, r.country)
            if q and not isinstance(r.wikidata_id, str):
                if q in used: print(f"  {r.canonical_name}: search gave {q}, already another club's id -> skipped"); q = None
                else: used.add(q)
            sl = links.get(q) if q in links else (sitelinks([q]).get(q, {}) if q else {})
            rows = []
            for lang in dict.fromkeys(["en", NATIVE.get(r.country, "en")]):
                ct = sl.get(lang)
                if not ct: continue
                lt = find_list(lang, ct) if lang in LIST_QUERY else None
                if lt:
                    f, rev = save(lang, lt); rows.append((lang, "list", lt, f, rev))
                else:                                           # no list page: the club article may carry a dated manager table
                    f, rev = save(lang, ct); rows.append((lang, "club", ct, f, rev))
            return q, rows or [("", "none", "", None, None)]
        with ThreadPoolExecutor(1) as ex:
            futs = [(r, ex.submit(work, r)) for r in clubs.itertuples()]
            for i, (r, fu) in enumerate(futs, 1):
                try:
                    q, rows = fu.result()
                    for lang, kind, t, f, rev in rows:
                        w.writerow([r.club_id, r.canonical_name, r.country, q or "", lang, kind, t, f.relative_to(OUT) if f else "", rev or ""])
                    fh.flush()
                    print(f"{i:4}/{len(clubs)} {r.canonical_name[:28]:28} {q or '-':10} " + " | ".join(f"{k}:{t[:40]}" for _, k, t, _, _ in rows if k == 'list'))
                except Exception as e:
                    print(f"{i:4}/{len(clubs)} {r.canonical_name[:28]:28} ERROR {str(e)[:120]}")


def apply_qid_fixes(eng):
    """write QID_FIX into clubs (only if no other club holds that id); returns the club_ids whose id changed"""
    out = []
    with eng.begin() as c:
        for (name, country), q in QID_FIX.items():
            r = c.execute(text("""UPDATE clubs SET wikidata_id=:q WHERE canonical_name=:n AND country=:c AND wikidata_id IS DISTINCT FROM :q
                                  AND NOT EXISTS (SELECT 1 FROM clubs WHERE wikidata_id=:q) RETURNING club_id"""), dict(q=q, n=name, c=country)).fetchall()
            out += [x[0] for x in r]
        # also refetch a fixed club whose index row still carries another id
        if INDEX.exists():
            ix = pd.read_csv(INDEX, dtype=str)
            for (name, country), q in QID_FIX.items():
                bad = ix[(ix.club == name) & (ix.country == country) & (ix.qid != q)]
                out += [int(x) for x in bad.club_id.unique()]
    if out: print(f"club id fixes applied / refetch: {sorted(set(out))}")
    return set(out)


def resolve_people():
    """Phase 2: every person linked from a parsed manager table -> Wikidata id (pageprops, 50 titles per request) -> person_qids.csv"""
    from processing.wiki_lists import parse_page
    idx = pd.read_csv(INDEX).dropna(subset=["file"])
    want = {}
    for r in idx.itertuples():
        f = OUT / str(r.file)
        if not f.exists(): continue
        d = parse_page(f.read_text(encoding="utf-8"), r.lang)
        for l in d.link.dropna(): want.setdefault(r.lang, set()).add(l)
    pq = OUT / "person_qids.csv"
    have = pd.read_csv(pq) if pq.exists() else pd.DataFrame(columns=["lang", "title", "qid"])
    seen = set(zip(have.lang, have.title)); out = []
    for lang, titles in want.items():
        todo = sorted(t for t in titles if (lang, t) not in seen)
        print(f"resolve {lang}: {len(todo)} titles")
        for i in range(0, len(todo), 50):
            batch = todo[i:i + 50]
            try: r = api(lang, action="query", prop="pageprops", ppprop="wikibase_item", titles="|".join(batch), redirects=1)
            except Exception as e: print("  error", str(e)[:100]); continue
            q = r.get("query", {})
            back = {x["to"]: x["from"] for x in q.get("redirects", []) + q.get("normalized", [])}
            for p in q.get("pages", []):
                src = p["title"]
                while src in back: src = back[src]
                out.append((lang, src, p.get("pageprops", {}).get("wikibase_item", "")))
    pd.concat([have, pd.DataFrame(out, columns=["lang", "title", "qid"])]).drop_duplicates(["lang", "title"]).to_csv(pq, index=False)
    print(f"person_qids.csv: {len(have) + len(out)} rows")

if __name__ == "__main__":
    lim = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
    if "--fix-qids" in sys.argv:
        from database.connection import engine; apply_qid_fixes(engine); sys.exit()
    if "--resolve" not in sys.argv: main(limit=lim)
    resolve_people()
