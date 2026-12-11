"""Download the Wikipedia pages that list cup finals (rendered HTML + revision id) into data/raw/wikipedia_finals/.
Text is CC BY-SA 4.0 (credit: Wikipedia contributors; revision ids are stored in the manifest). Needs internet; polite (1 request/second).
Run:  python -m ingestion.fetch_wikipedia_finals"""
import json, pathlib, time, urllib.error, urllib.parse, urllib.request, datetime as dt
ROOT = pathlib.Path(__file__).resolve().parent.parent; OUT = ROOT / "data/raw/wikipedia_finals"
PAGES = {  # slug -> Wikipedia page title
    "ucl": "List of European Cup and UEFA Champions League finals",
    "uel": "List of UEFA Cup and Europa League finals",
    "cwc": "European Cup Winners' Cup",
    "uecl": "UEFA Europa Conference League",
    "facup": "List of FA Cup finals",
    "eflcup": "List of EFL Cup finals",
    "dfb": "List of DFB-Pokal finals",
    "coppa": "List of Coppa Italia finals",
    "copa": "List of Copa del Rey finals",
    "cdf": "List of Coupe de France finals",
}
UA = "Mozilla/5.0 (compatible; fmap-football-analytics/1.0; personal research, one request per few seconds)"
def main():
    OUT.mkdir(parents=True, exist_ok=True)
    mf = OUT / "MANIFEST.json"; man = json.loads(mf.read_text()) if mf.exists() else {}
    for slug, title in PAGES.items():
        if (OUT / f"{slug}.html").exists() and "error" not in man.get(slug, {}): print(f"have {slug}"); continue
        url = "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_")) + "?action=render"      # bare article HTML (cached, cheap)
        try:
            for wait in (0, 30, 60, 120, 240):                      # a 429 means "too fast": back off and retry
                time.sleep(wait)
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"}); html = urllib.request.urlopen(req, timeout=60).read().decode("utf-8"); break
                except urllib.error.HTTPError as e:
                    if e.code != 429: raise
                    print(f"     {slug}: 429, retrying after {wait or 30}s")
            else: raise RuntimeError("still rate-limited")
            (OUT / f"{slug}.html").write_text(html, encoding="utf-8")
            man[slug] = {"title": title, "bytes": len(html), "fetched": dt.date.today().isoformat(), "url": "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))}
            print(f"ok   {slug:7} {title} ({len(html)//1000} kB)")
        except Exception as e:
            print(f"FAIL {slug:7} {title}: {str(e)[:100]}"); man[slug] = {"title": title, "error": str(e)[:200]}
        time.sleep(6); mf.write_text(json.dumps(man, indent=1), encoding="utf-8")
    mf.write_text(json.dumps(man, indent=1), encoding="utf-8")
if __name__ == "__main__": main()
