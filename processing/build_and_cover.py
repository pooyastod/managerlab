"""Merge Wikidata + LMA appointments, attribute 1990+ matches (England, Italy, Spain, France, Germany), report coverage. File-based."""
import sys, glob, json, re, unicodedata, pandas as pd
sys.path.insert(0, '.')
from processing.manager_match_mapping import attribute
from processing.normalize_clubs import norm
R = 'data/raw/'
CTRY = {'england': {'United Kingdom', 'England'}, 'italy': {'Italy'}, 'spain': {'Spain'}, 'france': {'France'}, 'germany': {'Germany'}}

def pname(n):
    s = unicodedata.normalize('NFKD', str(n)).encode('ascii', 'ignore').decode().lower()
    s = re.sub(r'\b(sir|dr|obe|cbe|mbe|kbe)\b', ' ', s.replace('.', ''))
    return ' '.join(s.replace('-', ' ').split())

# ---- matches
ms, club_ids = [], {}
for c in CTRY:
    d = pd.read_csv(f'{R}engsoccerdata/{c}.csv', low_memory=False, parse_dates=['Date'])
    d = d[d.Season >= 1990].copy(); d['country'] = c
    d['mid'] = c + '_' + d.index.astype(str)
    for n in set(d.home) | set(d.visitor): club_ids.setdefault((c, norm(n)), len(club_ids))
    ms.append(d)
M = pd.concat(ms, ignore_index=True)
rows = pd.concat([
    pd.DataFrame({'match_id': M.mid, 'date': M.Date, 'club_id': [club_ids[(c, norm(n))] for c, n in zip(M.country, M.home)], 'country': M.country, 'season': M.Season}),
    pd.DataFrame({'match_id': M.mid, 'date': M.Date, 'club_id': [club_ids[(c, norm(n))] for c, n in zip(M.country, M.visitor)], 'country': M.country, 'season': M.Season})])
by_norm = {}
for (c, n), i in club_ids.items(): by_norm.setdefault(n, []).append((c, i))

# ---- Wikidata spells
w = []
for f in glob.glob(R + 'wikidata/spells_*.json'):
    for r in json.load(open(f)):
        g = lambda k: r.get(k, {}).get('value')
        w.append((g('p'), g('pLabel'), g('clubLabel'), g('clubCountryLabel'), g('start'), g('startPrec'), g('end'), g('endPrec')))
W = pd.DataFrame(w, columns=['p', 'name', 'club', 'cc', 'start', 'sp', 'end', 'ep'])
ALIAS = {}
try:
    rv = pd.read_csv('data/processed/club_alias_review.csv').fillna('')
    for r in rv.itertuples():
        d = str(r.decision).strip()
        if d == '': continue
        target = r.c1 if d.lower() in ('y', 'yes') else (r.c2 if d.lower() == '2' else (r.c3 if d.lower() == '3' else d))
        if (r.country, norm(target)) in club_ids: ALIAS[(norm(r.wikidata_label), r.country)] = club_ids[(r.country, norm(target))]
except FileNotFoundError: pass
print('approved aliases:', len(ALIAS))
def club_for(club, cc):
    for c, ss in CTRY.items():
        if (cc in ss) and (norm(club or ''), c) in ALIAS: return ALIAS[(norm(club or ''), c)]
    cands = by_norm.get(norm(club or ''), [])
    ok = [i for c, i in cands if (cc is None or cc in CTRY[c])]
    return ok[0] if len(ok) == 1 else None
W['club_id'] = [club_for(a, b) for a, b in zip(W.club, W.cc)]
W_all = len(W); W = W.dropna(subset=['club_id']).copy(); W['club_id'] = W.club_id.astype(int)
PREC = {'11': 'day', '10': 'month', '9': 'year', '8': 'year'}
def tz(col): return pd.to_datetime(col, errors='coerce', utc=True).dt.tz_localize(None)
A_w = pd.DataFrame({'manager_id': W.name.map(pname), 'club_id': W.club_id, 'start': tz(W.start), 'end': tz(W.end),
                    'start_prec': W.sp.map(PREC).fillna('unknown'), 'end_prec': W.ep.map(PREC).fillna('unknown'), 'role': 'unknown', 'conf': 'MEDIUM', 'src': 'wikidata'})

# ---- LMA (England). Placeholder dates (1 Jun/Jul/Aug) are treated as month-precision.
L = pd.read_csv(R + 'efm/mantable.csv', encoding='latin1'); L = L[L.Role.isin(['Manager', 'Caretaker Manager'])].copy()
L['s'] = pd.to_datetime(L.Start, dayfirst=True, errors='coerce'); L['e'] = pd.to_datetime(L.End, dayfirst=True, errors='coerce')
L['club_id'] = [club_for(c, None) if True else None for c in L.Club]
L = L[L.club_id.notna() & L.s.notna()].copy(); L['club_id'] = L.club_id.astype(int)
L = L[L.club_id.map({i: c for (c, n), i in club_ids.items()}) == 'england']
ph = lambda d: pd.notna(d) and d.day == 1 and d.month in (6, 7, 8)
A_l = pd.DataFrame({'manager_id': L.Name.map(pname), 'club_id': L.club_id, 'start': L.s, 'end': L.e,
                    'start_prec': L.s.map(lambda d: 'month' if ph(d) else 'day'),
                    'end_prec': [('unknown' if pd.isna(e) else ('month' if ph(e) else 'day')) for e in L.e],
                    'role': L.Role.map({'Manager': 'permanent', 'Caretaker Manager': 'caretaker'}), 'conf': 'HIGH', 'src': 'lma'})
A = pd.concat([A_w, A_l], ignore_index=True).dropna(subset=['start']); A['appointment_id'] = range(len(A))
print(f'wikidata spells total {W_all}, matched to a club in the 5 leagues: {len(W)}; LMA England spells matched: {len(A_l)}')
R_ = attribute(rows, A)
rank = {'UNKNOWN': 0, 'LOW': 1, 'MEDIUM': 2, 'HIGH': 3}
best = R_.assign(r=R_.confidence.map(rank)).groupby(['match_id', 'club_id']).r.max().reset_index()
best = best.merge(rows[['match_id', 'club_id', 'country', 'season']], on=['match_id', 'club_id'])
best['conf'] = best.r.map({v: k for k, v in rank.items()})
t = pd.crosstab(best.country, best.conf, normalize='index').round(3); print('\nShare of team-matches by confidence (1990-2024):'); print(t.to_string())
for lo, hi in [(1990, 1999), (2000, 2009), (2010, 2024)]:
    s = best[(best.season >= lo) & (best.season <= hi)]; print(f'\n{lo}-{hi}'); print(pd.crosstab(s.country, s.conf, normalize='index').round(2).to_string())
best.groupby(['country', 'season']).conf.value_counts(normalize=True).unstack().fillna(0).round(3).to_csv('data/processed/coverage_by_country_season.csv')
cn = {i: n for (c, n), i in club_ids.items()}
miss = rows.assign(n=rows.club_id.map(cn)).merge(best[['match_id', 'club_id', 'conf']], on=['match_id', 'club_id'])
z = miss[miss.conf == 'UNKNOWN'].groupby(['country', 'n']).size().sort_values(ascending=False).head(15); print('\nClubs with most unassigned team-matches:'); print(z.to_string())
