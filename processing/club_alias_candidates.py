"""Propose Wikidata-club -> match-data-club aliases for every country. Nothing is merged here: writes data/processed/club_alias_review.csv
(columns incl. decision). Suggestions are only a ranking aid; decisions are applied by processing/club_alias_decisions.py."""
import sys, glob, json, re, pandas as pd
sys.path.insert(0, '.')
from rapidfuzz import fuzz
from sqlalchemy import text
from database.connection import engine
from processing.normalize_clubs import norm
R = 'data/raw/'; OUT = 'data/processed/'
CTRY = {'England': {'United Kingdom', 'England'}, 'Scotland': {'United Kingdom', 'Scotland'}, 'Italy': {'Italy'}, 'Spain': {'Spain'}, 'France': {'France'},
        'Germany': {'Germany'}, 'Netherlands': {'Netherlands'}, 'Belgium': {'Belgium'}, 'Portugal': {'Portugal'}, 'Turkey': {'Turkey'}, 'Greece': {'Greece'}}
SKIP = r"(\s(B|C|II|III)$|\bU\d{2}\b|reserve|youth|b[aà]squet|basket|volley|femen|feminin|women|club italia|futsal|\bsub\b|\bhandball|\brugby|\bcricket|\bhockey)"
with engine.connect() as c:
    names = {k: sorted(r[0] for r in c.execute(text("SELECT canonical_name FROM clubs WHERE country=:c"), {"c": k})) for k in CTRY}
cnt = {}
for f in glob.glob(R + 'wikidata/spells_*.json'):
    for r in json.load(open(f)):
        g = lambda k: r.get(k, {}).get('value')
        if g('club') and g('clubLabel'):
            k = (g('club').split('/')[-1], g('clubLabel'), g('clubCountryLabel')); cnt[k] = cnt.get(k, 0) + 1
review = []
for (qid, label, cc), n in sorted(cnt.items(), key=lambda x: -x[1]):
    ctry = [c for c, s in CTRY.items() if cc in s]
    if not ctry or re.search(SKIP, label, re.I) or n < 3: continue
    nl = norm(label)
    if any(norm(m) == nl for c in ctry for m in names[c]): continue
    best = None
    for c in ctry:
        sc = sorted(((fuzz.token_set_ratio(nl, norm(m)) * 0.5 + fuzz.token_sort_ratio(nl, norm(m)) * 0.5, m) for m in names[c]), reverse=True)[:3]
        if sc and (best is None or sc[0][0] > best[1][0][0]): best = (c, sc)
    if not best or best[1][0][0] < 55: continue
    c, sc = best; sc += [(0, '')] * (3 - len(sc))
    review.append(dict(row=len(review), country=c, wikidata_qid=qid, wikidata_label=label, spells=n, c1=sc[0][1], s1=round(sc[0][0]), c2=sc[1][1], s2=round(sc[1][0]), c3=sc[2][1], decision='',
                       suggest='candidate 1 looks right' if (sc[0][0] >= 80 and sc[0][0] - sc[1][0] >= 15) else ''))
rv = pd.DataFrame(review); rv.to_csv(OUT + 'club_alias_review.csv', index=False)
print('needs review:', len(rv), ' pre-suggested:', (rv.suggest != '').sum()); print(rv.groupby('country').size().to_dict())
