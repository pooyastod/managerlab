"""Pure-pandas appointment builder (England). LMA + Wikidata (exact normalized club names only). No DB access: testable.
Manager identity: LMA and Wikidata persons are merged ONLY if normalized names match AND they share a club with starts within 1 year; otherwise kept separate."""
import glob, json, re, unicodedata, pandas as pd
from processing.normalize_clubs import norm

def pname(n):
    s = unicodedata.normalize('NFKD', str(n)).encode('ascii', 'ignore').decode().lower()
    s = re.sub(r'\b(sir|dr|obe|cbe|mbe|kbe)\b', ' ', s.replace('.', ''))
    return ' '.join(s.replace('-', ' ').split())

PREC = {'11': 'day', '10': 'month', '9': 'year', '8': 'year'}
UK = {'United Kingdom', 'England'}

COUNTRY_LABELS = {'England': {'United Kingdom', 'England'}, 'Scotland': {'United Kingdom', 'Scotland'}}

def resolve_club(label, qid, cc, club_by_norm, countries, aliases):
    """Wikidata club -> club_id. Reviewed alias (by club QID) first, then exact normalized name inside the club's own country. Ambiguous -> None."""
    if aliases and qid in aliases: return aliases[qid]
    if countries is None: return club_by_norm.get(norm(label or '')) if cc in UK else None
    hits = {by[norm(label)] for ctry, by in countries.items() if cc in COUNTRY_LABELS.get(ctry, {ctry}) and norm(label or '') in by}
    return hits.pop() if len(hits) == 1 else None

def load_wikidata(raw_dir, club_by_norm, countries=None, aliases=None):
    out = []
    for f in glob.glob(f'{raw_dir}/wikidata/spells_*.json'):
        side = 'club' if '_club_' in f else 'person'      # club side = P286 head coach; person side = P6087 (includes assistants/staff)
        for r in json.load(open(f)):
            g = lambda k: r.get(k, {}).get('value')
            cc = g('clubCountryLabel'); cid = resolve_club(g('clubLabel'), (g('club') or '').split('/')[-1], cc, club_by_norm, countries, aliases)
            if cid is None: continue
            out.append(dict(side=side, qid=g('p').split('/')[-1], name=g('pLabel'), club=cid, dob=g('dob'), nat=g('natLabel'), start=g('start'), sp=PREC.get(g('startPrec'), 'unknown'),
                            end=g('end'), ep=PREC.get(g('endPrec'), 'unknown') if g('end') else 'unknown'))
    W = pd.DataFrame(out)
    for c in ('start', 'end'): W[c] = pd.to_datetime(W[c], errors='coerce', utc=True).dt.tz_localize(None)
    W['src'] = 'wikidata'; W['role'] = 'unknown'; W['pn'] = W.name.map(pname)
    W = W.dropna(subset=['start'])
    heads = set(zip(W[W.side == 'club'].qid, W[W.side == 'club'].club, W[W.side == 'club'].start.dt.year))
    W = W.sort_values('side').drop_duplicates(['qid', 'club', 'start'])               # 'club' sorts before 'person': head-coach record wins
    W['head'] = [(q, c, y) in heads for q, c, y in zip(W.qid, W.club, W.start.dt.year)]
    return W

def load_lma(raw_dir, club_by_norm):
    L = pd.read_csv(f'{raw_dir}/efm/mantable.csv', encoding='latin1'); L = L[L.Role.isin(['Manager', 'Caretaker Manager'])].copy()
    L['s'] = pd.to_datetime(L.Start, dayfirst=True, errors='coerce'); L['e'] = pd.to_datetime(L.End, dayfirst=True, errors='coerce')
    L['club'] = L.Club.map(lambda c: club_by_norm.get(norm(c))); unresolved = sorted(set(L[L.club.isna()].Club))
    L = L[L.club.notna() & L.s.notna()]
    ph = lambda d: pd.notna(d) and d.day == 1 and d.month in (6, 7, 8)       # 1 Jun/Jul/Aug = likely placeholder => month precision
    return pd.DataFrame(dict(qid=None, name=L.Name.str.replace(r'\b(Sir|OBE|CBE|MBE)\b', '', regex=True).str.strip(), club=L.club.astype(int), start=L.s, end=L.e,
        sp=L.s.map(lambda d: 'month' if ph(d) else 'day'), ep=[('unknown' if pd.isna(e) else ('month' if ph(e) else 'day')) for e in L.e],
        src='lma', role=L.Role.map({'Manager': 'permanent', 'Caretaker Manager': 'caretaker'}), pn=L.Name.map(pname))), unresolved

def build(raw_dir, club_by_norm, countries=None, aliases=None, use_lma=None):
    """use_lma: the LMA table (private/research use only) is left out unless asked for (FMAP_USE_LMA=1); English spells come from Wikidata,
    Wikipedia manager lists and Wikipedia season articles (loaded later by processing.load_wiki_lists / load_wiki_seasons)."""
    import os
    if use_lma is None: use_lma = os.environ.get("FMAP_USE_LMA", "0") == "1"
    W = load_wikidata(raw_dir, club_by_norm, countries, aliases)
    if use_lma: L, unresolved = load_lma(raw_dir, countries['England'] if countries else club_by_norm)
    else: L, unresolved = pd.DataFrame(columns=['qid', 'name', 'club', 'start', 'end', 'sp', 'ep', 'src', 'role', 'pn']), []
    # person keys: wikidata qid is the key; an LMA person gets the qid of a Wikidata person with same name sharing a club within 1 year
    key = {}
    for pn, g in L.groupby('pn'):
        cands = W[W.pn == pn]; hit = None
        for q, wg in cands.groupby('qid'):
            m = g.merge(wg, on='club', suffixes=('_l', '_w'))
            if ((m.start_l - m.start_w).abs() <= pd.Timedelta(days=366)).any(): hit = q; break
        key[pn] = hit or f'lma:{pn}'
    L['pkey'] = L.pn.map(key); W['pkey'] = W.qid
    A = pd.concat([L, W], ignore_index=True)
    # person-side-only Wikidata spells are not confirmed head coaches (assistants, GK coaches...) unless an LMA manager row agrees
    lma_keys = set(zip(L.pkey, L.club))
    A['head_ok'] = [(r.src == 'lma') or bool(getattr(r, 'head', False)) or ((r.pkey, r.club) in lma_keys) for r in A.itertuples()]
    A.loc[~A.head_ok, 'role'] = 'coach_unverified'
    # drop year/month-precision duplicates when the same person+club has a more precise record starting within a year
    rank = {'day': 3, 'month': 2, 'year': 1, 'unknown': 0}; A['_r'] = A.sp.map(rank); drop = []
    for (pk, c), g in A.groupby(['pkey', 'club']):
        for i, r in g.iterrows():
            o = g[(g.index != i) & ((g.start - r.start).abs() <= pd.Timedelta(days=366)) & (g._r > r._r)]
            if len(o): drop.append(i)
    A = A.drop(index=drop).drop(columns='_r').reset_index(drop=True)
    # corroboration: same person+club, starts within 7 days across sources
    A['corroborated'] = False
    for (p, c), g in A.groupby(['pkey', 'club']):
        if g.src.nunique() > 1:
            for i, r in g.iterrows():
                o = g[g.src != r.src]
                if ((o.start - r.start).abs() <= pd.Timedelta(days=7)).any(): A.loc[i, 'corroborated'] = True
    def conf(r):
        if r.role == 'coach_unverified': return 'LOW'
        if r.corroborated and r.sp == 'day': return 'HIGH'
        if r.src == 'lma' and r.sp == 'day': return 'HIGH'
        if r.sp == 'day': return 'MEDIUM'
        return 'MEDIUM' if r.sp == 'month' else 'LOW'
    A['conf'] = A.apply(conf, axis=1)
    # successor inference: head-coach spell with no end -> ends when the next head coach at that club starts (flagged)
    A['end_inferred'] = False
    hc = A[A.role != 'coach_unverified']
    for club, g in hc.groupby('club'):
        starts = g.sort_values('start')
        for i, r in g[g.end.isna()].iterrows():
            nxt = starts[(starts.start > r.start) & (starts.pkey != r.pkey)]
            if len(nxt):
                n = nxt.iloc[0]; A.loc[i, ['end', 'ep']] = [n.start, n.sp]; A.loc[i, 'end_inferred'] = True
    return A, unresolved
