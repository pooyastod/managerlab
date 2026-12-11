"""Fetch coaching spells from Wikidata (CC0) -> data/raw/wikidata/spells_*.json. Run on a machine that can reach query.wikidata.org.
Both directions are pulled and merged later: P6087 (person -> club) and P286 (club -> person).
Time precision is kept (9=year, 10=month, 11=day) so attribution can down-grade imprecise dates."""
import json, sys, time, urllib.parse, urllib.request, pathlib, hashlib
OUT = pathlib.Path(__file__).resolve().parent.parent / "data/raw/wikidata"; OUT.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "football-manager-research/0.1 (personal research)", "Accept": "application/sparql-results+json"}
LABEL = 'SERVICE wikibase:label { bd:serviceParam wikibase:language "en,fr,de,es,it". }'

def q_person_side(y0, y1):
    return f"""SELECT ?p ?pLabel ?club ?clubLabel ?clubCountryLabel ?start ?startPrec ?end ?endPrec ?dob ?natLabel WHERE {{
  ?p p:P6087 ?st . ?st ps:P6087 ?club .
  ?st pq:P580 ?start . FILTER(YEAR(?start)>={y0} && YEAR(?start)<{y1})
  ?st pqv:P580 [wikibase:timePrecision ?startPrec] .
  OPTIONAL {{ ?st pq:P582 ?end . ?st pqv:P582 [wikibase:timePrecision ?endPrec] }}
  OPTIONAL {{ ?club wdt:P17 ?clubCountry }} OPTIONAL {{ ?p wdt:P569 ?dob }} OPTIONAL {{ ?p wdt:P27 ?nat }}
  {LABEL} }}"""

def q_club_side(y0, y1):
    return f"""SELECT ?p ?pLabel ?club ?clubLabel ?clubCountryLabel ?start ?startPrec ?end ?endPrec WHERE {{
  ?club p:P286 ?st . ?st ps:P286 ?p .
  ?st pq:P580 ?start . FILTER(YEAR(?start)>={y0} && YEAR(?start)<{y1})
  ?st pqv:P580 [wikibase:timePrecision ?startPrec] .
  OPTIONAL {{ ?st pq:P582 ?end . ?st pqv:P582 [wikibase:timePrecision ?endPrec] }}
  OPTIONAL {{ ?club wdt:P17 ?clubCountry }}
  {LABEL} }}"""

def run(q, tries=8):
    url = "https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q)
    for t in range(tries):
        try:
            return json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=170).read())["results"]["bindings"]
        except Exception as e:
            wait = 70 if "429" in str(e) else 10 * (t + 1)
            print("  retry", t, str(e)[:60], f"- waiting {wait}s"); time.sleep(wait)
    raise RuntimeError("query failed")

if __name__ == "__main__":
    # 1985 start so spells that began before 1990 but cover 1990+ are included
    spans = [(1985, 1990), (1990, 1995), (1995, 2000), (2000, 2005), (2005, 2010), (2010, 2015), (2015, 2020), (2020, 2030)]
    for side, fn in (("person", q_person_side), ("club", q_club_side)):
        for y0, y1 in spans:
            f = OUT / f"spells_{side}_{y0}_{y1}.json"
            if f.exists(): print("skip", f.name); continue
            rows = run(fn(y0, y1)); f.write_text(json.dumps(rows)); print(side, y0, y1, len(rows)); time.sleep(65)
