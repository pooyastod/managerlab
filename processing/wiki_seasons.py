"""Dated manager spells from English Wikipedia season articles (wikitext saved by ingestion/fetch_wiki_seasons.py). Pure: no database, no network.

Evidence:
  * club season articles: the infobox manager field, e.g. "[[A]] (until 23 September)<br>[[B]] (caretaker, 23 September - 2 October)<br>[[C]]"
  * division season articles: the "Managerial changes" table (outgoing manager, date of vacancy, incoming manager, date of appointment)
  * "List of Premier League managers" (exact dates for every Premier League spell)

Dates the pages do not give are not invented. Spell bounds use two extra precisions understood by processing.manager_match_mapping:
  'by'    the event happened on or before this date  (a spell already running at a club's first match of a season we have)
  'after' the event happened on or after this date   (a spell still running at the last match we have; a change somewhere inside a season)
"""
import re, unicodedata
import pandas as pd
from processing.wiki_lists import parse_date, MONTHS, _FOLD

# ---------------------------------------------------------------- wikitext helpers
REF = re.compile(r"<ref[^>/]*/>|<ref[^>]*>.*?</ref>", re.S | re.I)
COMMENT = re.compile(r"<!--.*?-->", re.S)
LINK = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")
NOT_PERSON = re.compile(r"caretaker|interim|manager|player-manager|director of football|head coach|F\.C\.|A\.F\.C\.|football club|season|league|division|cup|"
                        r"^\d|england|scotland|wales|ireland|northern ireland|united kingdom|national|sacked|resign", re.I)


def is_person(title):
    """a link to a person, not to 'Caretaker manager', a club, a country...: judged on the title without its '(...)' disambiguator"""
    return not NOT_PERSON.search(re.sub(r"\s*\(.*\)$", "", title or ""))


def _templates(s):
    """Unwrap the formatting templates found in manager fields; drop the rest."""
    for _ in range(4):
        s = re.sub(r"\{\{\s*(?:nowrap|small|nobr|nowrap begin|smaller|big|bold|italic)\s*\|([^{}]*)\}\}", r"\1", s, flags=re.I)
        s = re.sub(r"\{\{\s*(?:ublist|unbulleted list|plainlist|flatlist|hlist|bulleted list|ubl)\s*\|([^{}]*)\}\}", lambda m: "<br>".join(_split_pipes(m.group(1))), s, flags=re.I)
        s = re.sub(r"\{\{\s*sortname\s*\|([^{}]*)\}\}", _sortname, s, flags=re.I)
        s = re.sub(r"\{\{\s*(?:dts|date|start date|end date|date table sorting)\s*\|([^{}]*)\}\}", lambda m: _dts(m.group(1)), s, flags=re.I)
        s = re.sub(r"\{\{\s*(?:flagicon|flag|fb|flagathlete|efn|cn|citation needed|refn|sfn|nbsp|snd|spaced ndash|ndash|mdash)[^{}]*\}\}", lambda m: " – " if "nd" in m.group(0).lower() and "dash" in m.group(0).lower() else " ", s, flags=re.I)
        s = re.sub(r"\{\{[^{}]*\}\}", " ", s)
    return s


def _sortname(m):
    """{{sortname|First|Last|link|sortkey|dab=x|nolink=1}} -> [[link|First Last]]"""
    a = [x.strip() for x in m.group(1).split("|")]
    pos = [x for x in a if "=" not in x]; kw = dict(x.split("=", 1) for x in a if "=" in x)
    first, last = (pos + ["", ""])[:2]
    name = f"{first} {last}".strip()
    if kw.get("nolink"): return name
    target = pos[2] if len(pos) > 2 and pos[2] else (f"{name} ({kw['dab'].strip()})" if kw.get("dab") else name)
    return f"[[{target}|{name}]]"


def _split_pipes(t):
    """split template arguments on '|' outside [[links]]"""
    out, cur, depth, i = [], "", 0, 0
    while i < len(t):
        if t.startswith("[[", i): depth += 1; cur += "[["; i += 2; continue
        if t.startswith("]]", i): depth -= 1; cur += "]]"; i += 2; continue
        if t[i] == "|" and depth == 0: out.append(cur); cur = ""; i += 1; continue
        cur += t[i]; i += 1
    return out + [cur]


def _dts(arg):
    """{{dts|format=dmy|2008|December|4}}, {{dts|2008|12|4}}, {{dts|1874||}} -> '4 December 2008' / 'December 2008' / '1874'"""
    parts = [p.strip() for p in arg.split("|") if "=" not in p]
    while parts and not parts[-1]: parts.pop()
    y = parts[0] if parts and parts[0].isdigit() and len(parts[0]) == 4 else None
    if not y: return " ".join(p for p in parts if p)
    mo = parts[1] if len(parts) > 1 and parts[1] else None
    if mo and mo.isdigit(): mo = _MONTH_NAMES[int(mo)] if 1 <= int(mo) <= 12 else None
    d = parts[2] if len(parts) > 2 and parts[2].isdigit() else None
    return " ".join(x for x in (d, mo, y) if x)


_MONTH_NAMES = ["", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def clean(s):
    s = COMMENT.sub("", REF.sub("", s or ""))
    s = re.sub(r"<br\s*/?\s*>", "\n", _templates(s), flags=re.I)
    s = re.sub(r"</?(?:small|span|div|i|b|center|sup|sub)[^>]*>", " ", s, flags=re.I)
    s = s.replace("'''", "").replace("''", "").replace("&nbsp;", " ").replace("&ndash;", "–").replace("&mdash;", "—")
    return s


def link_title(t):
    t = t.strip().replace("_", " ")
    return t[:1].upper() + t[1:]


def person_name(title, label=None):
    name = (label or re.sub(r"\s*\(.*\)$", "", title)).strip()
    return re.sub(r"\s+", " ", name)


# ---------------------------------------------------------------- dates inside a season
def _season_date(txt, y):
    """'23 September', '23 September 2005', 'October 2009', '11 Apr', '25 Nov' -> (Timestamp, precision) using season y (Jul y .. Jun y+1) for a missing year."""
    t = _FOLD(txt).strip(" ,.;:()")
    d, p, _ = parse_date(t)
    if d is not None and p in ("day", "month"): return d, p
    m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]{3,9})\.?\b", t)
    if m and m.group(2) in MONTHS:
        mo = MONTHS[m.group(2)]; yr = y if mo >= 7 else y + 1
        try: return pd.Timestamp(yr, mo, int(m.group(1))), "day"
        except ValueError: return None, None
    m = re.search(r"\b([a-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?!\s*\d)", t)
    if m and m.group(1) in MONTHS:
        mo = MONTHS[m.group(1)]; yr = y if mo >= 7 else y + 1
        try: return pd.Timestamp(yr, mo, int(m.group(2))), "day"
        except ValueError: return None, None
    m = re.fullmatch(r"([a-z]{3,9})", t)
    if m and m.group(1) in MONTHS:
        mo = MONTHS[m.group(1)]; return pd.Timestamp(y if mo >= 7 else y + 1, mo, 1), "month"
    return None, None


DATE_PIECE = r"(?:\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9}\.?(?:\s+\d{4})?|[A-Za-z]{3,9}\.?\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?|[A-Za-z]{3,9}\.?\s+\d{4}|[A-Za-z]{3,9})"
UNTIL = re.compile(r"(?:until|till|to|left|sacked|resigned|dismissed|departed|died|leaving|released|stepped down|up to|ended)\s+(?:on\s+)?(" + DATE_PIECE + ")", re.I)
FROM = re.compile(r"(?:from|since|appointed|hired|took over|starting|joined|arrived)(?:\s+as\s+\w+)?\s+(?:on\s+)?(" + DATE_PIECE + ")", re.I)
RANGE = re.compile(r"(\d{1,2}(?:\s+[A-Za-z]{3,9}\.?)?(?:\s+\d{4})?)\s*[-–—]\s*(\d{1,2}\s+[A-Za-z]{3,9}\.?(?:\s+\d{4})?)")
CARE = re.compile(r"caretaker|interim|acting|temporary", re.I)


def _dates(note, y):
    """-> (from (d, p) | None, until (d, p) | None) from the text attached to one person."""
    f = u = None
    m = RANGE.search(note)
    if m:
        b = _season_date(m.group(2), y)
        a_txt = m.group(1).strip()
        if re.fullmatch(r"\d{1,2}", a_txt) and b[0] is not None:          # "10-25 Nov"
            try: a = (b[0].replace(day=int(a_txt)), "day")
            except ValueError: a = (None, None)
        else: a = _season_date(a_txt, y)
        if a[0] is not None: f = a
        if b[0] is not None: u = b
    m = UNTIL.search(note)
    if m and u is None:
        d = _season_date(m.group(1), y)
        if d[0] is not None: u = d
    m = FROM.search(note)
    if m and f is None:
        d = _season_date(m.group(1), y)
        if d[0] is not None: f = d
    return f, u


def _in_season(d, y):
    """a date written in a season article must fall in that season (1 Jun y .. 31 Jul y+1); a wrong year on the page is replaced by the season's"""
    if not d or d[0] is None: return d
    lo, hi = pd.Timestamp(y, 6, 1), pd.Timestamp(y + 1, 7, 31)
    if lo <= d[0] <= hi: return d
    try: fixed = d[0].replace(year=y if d[0].month >= 7 else y + 1)
    except ValueError: return None
    return (fixed, d[1]) if lo <= fixed <= hi else None


# ---------------------------------------------------------------- club season infobox
FIELD = re.compile(r"\|\s*(manager|managers|head coach|head_coach|manager1|coach)\s*=", re.I)


def infobox_field(wikitext):
    """Value of the infobox manager field (up to the next top-level '|name =' parameter or the end of the infobox)."""
    m = FIELD.search(wikitext[:20000])
    if not m: return None
    s, i, depth = wikitext, m.end(), 0
    j = i
    while j < len(s):
        if s.startswith("{{", j): depth += 1; j += 2; continue
        if s.startswith("}}", j):
            if depth == 0: break
            depth -= 1; j += 2; continue
        if s.startswith("[[", j):
            k = s.find("]]", j); j = k + 2 if k > 0 else j + 2; continue
        if s[j] == "|" and depth == 0 and re.match(r"\|\s*[a-z_ 0-9]+\s*=", s[j:j + 40], re.I): break
        j += 1
    return s[i:j]


def parse_infobox(wikitext, y):
    """-> list of dict(name, link, frm, frm_prec, until, until_prec, caretaker, group) in page order. Joint managers share a group number."""
    raw = infobox_field(wikitext)
    if raw is None: return []
    s = clean(raw)
    links = [(m.start(), m.end(), link_title(m.group(1)), m.group(2)) for m in LINK.finditer(s)]
    people = [(a, b, t, l) for a, b, t, l in links if is_person(t)]
    # unlinked names on their own line ("Shaun North (caretaker until 18 January 2012)")
    pos = 0
    for line in s.split("\n"):
        st_, en_ = pos, pos + len(line); pos = en_ + 1
        if any(st_ <= a < en_ for a, _, _, _ in people): continue
        if LINK.search(line) and any(is_person(m.group(1)) for m in LINK.finditer(line)): continue
        nm = re.sub(r"\[\[[^\]]*\]\]", "", line)
        nm = re.split(r"\s*\(|\s+(?:until|from|caretaker|interim|sacked|to)\b", nm, flags=re.I)[0].strip(" ,.-–:")
        if re.fullmatch(r"[A-Z][a-zA-Z'\-]+(?: [A-Z][a-zA-Z'\-]+){1,3}", nm or "") and not re.search(r"(?i)\b(?:until|from|caretaker|interim|january|february|march|april|may|june|july|august|september|october|november|december)\b", nm):
            k = line.find(nm); people.append((st_ + k, st_ + k + len(nm), None, nm))
    people.sort()
    out = []
    if not people: return out
    group = -1
    for k, (a, b, t, l) in enumerate(people):
        nxt = people[k + 1][0] if k + 1 < len(people) else len(s)
        note = s[b:nxt]
        prev_gap = s[people[k - 1][1]:a] if k else ""
        joint = k > 0 and re.fullmatch(r"\s*(?:and|&amp;|&|/)\s*", prev_gap or "x") is not None
        if joint and "/" in prev_gap:                   # 'A / B' is usually A then B; joint only when the line marks caretakers or a shared date range
            le = s.find("\n", a); rest = s[a:le if le >= 0 else len(s)]
            joint = bool(CARE.search(rest) or re.search(r"\d|(?i:january|february|march|april|may|june|july|august|september|october|november|december)", LINK.sub("", rest)))
        if not joint: group += 1
        f, u = _dates(note, y)
        f, u = _in_season(f, y), _in_season(u, y)
        out.append(dict(name=person_name(t, l) if t else l, link=t, frm=f[0] if f else None, frm_prec=f[1] if f else None, until=u[0] if u else None,
                        until_prec=u[1] if u else None, caretaker=bool(CARE.search(note)), group=group))
    # joint managers: dates written once after the last name of the group apply to all
    for g in {e["group"] for e in out}:
        es = [e for e in out if e["group"] == g]
        if len(es) > 1:
            src = es[-1]
            for e in es[:-1]:
                for k in ("frm", "frm_prec", "until", "until_prec", "caretaker"):
                    if not e[k]: e[k] = src[k]
    return out


# ---------------------------------------------------------------- managerial changes tables (division season articles)
def _cells(row):
    """wikitext table row -> list of (cell text, rowspan)"""
    out = []
    for line in re.split(r"\n(?=[|!])", row.strip()):
        line = line.strip()
        if not line or line.startswith("|-") or line.startswith("|+"): continue
        line = line[1:]
        for c in re.split(r"\|\||!!", line):
            attr, _, val = c.partition("|") if re.match(r"\s*(?:rowspan|colspan|style|align|class|scope|bgcolor|width|data-sort-value)\s*=", c, re.I) else ("", "", c)
            rs = re.search(r"rowspan\s*=\s*[\"']?(\d+)", attr or "")
            out.append((val.strip(), int(rs.group(1)) if rs else 1))
    return out


def _header(prow):
    """header cells of a wikitext table row: lines starting with '!' (cells separated by '!!'), attributes dropped"""
    hs = []
    for line in prow.split("\n"):
        line = line.strip()
        if not line.startswith("!"): continue
        for h in line[1:].split("!!"):
            h = re.sub(r"^[^|\[]*=[^|]*\|", "", h)                      # 'style="..."| Team'
            hs.append(clean(h).strip().lower())             # empty headers kept: columns stay aligned with the cells
    return hs


def parse_changes(wikitext, y):
    """-> DataFrame[club_link, club_text, out_name, out_link, vacancy, vacancy_prec, in_name, in_link, appointed, appointed_prec, in_caretaker]"""
    rows = []
    for sec in re.split(r"\n(?==+[^=])", wikitext):
        head = sec.split("\n", 1)[0]
        if not re.search(r"managerial changes|manager(?:ial)? changes|changes of manager|managerial", head, re.I): continue
        for tbl in re.findall(r"\{\|(.*?)\n\|\}", sec, re.S):
            parts = re.split(r"\n\|-[^\n]*", "\n" + tbl)
            header = None; pend = {}
            for prow in parts:
                if not prow.strip(): continue
                if header is None and "!" in prow:
                    hs = _header(prow)
                    if any("outgoing" in h for h in hs): header = hs; continue
                if header is None: continue
                cells = _cells(prow)
                # rowspans from earlier rows
                full, ci, k = [], 0, 0
                while k < len(cells) or ci in pend:
                    if ci in pend:
                        v, left = pend[ci]; full.append(v)
                        if left > 1: pend[ci] = (v, left - 1)
                        else: del pend[ci]
                        ci += 1; continue
                    v, rs = cells[k]; k += 1; full.append(v)
                    if rs > 1: pend[ci] = (v, rs - 1)
                    ci += 1
                if len(full) < len(header) - 1: continue
                col = lambda *keys: next((full[j] for j, h in enumerate(header) if j < len(full) and any(x in h for x in keys)), "")
                team, out_c, vac, in_c, app = col("team", "club"), col("outgoing"), col("vacancy", "date of departure", "departure date"), col("incoming", "replaced by"), col("appointment", "date of appointment")
                def person(c):
                    c2 = clean(c); m = LINK.search(c2)
                    if m and is_person(m.group(1)): return person_name(link_title(m.group(1)), m.group(2)), link_title(m.group(1)), c2
                    nm = re.sub(r"\(.*?\)|\[\[|\]\]", "", c2).strip()
                    return (nm or None), None, c2
                tm = LINK.search(clean(team))
                on, ol, _ = person(out_c); inn, il, itxt = person(in_c)
                v = _season_date(clean(vac), y); a = _season_date(clean(app), y)
                rows.append(dict(club_link=link_title(tm.group(1)) if tm else None, club_text=re.sub(r"\[\[|\]\]|\|.*", "", clean(team)).strip(), out_name=on, out_link=ol,
                                 vacancy=v[0], vacancy_prec=v[1], in_name=inn, in_link=il, appointed=a[0], appointed_prec=a[1], in_caretaker=bool(CARE.search(itxt + " " + clean(app)))))
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- Premier League managers list
def parse_pl_list(wikitext):
    """'List of Premier League managers' -> DataFrame[name, link, club_link, start, start_prec, end, end_prec, caretaker]"""
    rows = []
    for tbl in re.findall(r"\{\|(.*?)\n\|\}", wikitext, re.S):
        parts = re.split(r"\n\|-[^\n]*", "\n" + tbl)
        header = None
        for prow in parts:
            if header is None and "!" in prow:
                hs = _header(prow)
                if any(h.startswith(("from", "appointed")) for h in hs) and any("club" in h for h in hs): header = hs
                continue
            if header is None: continue
            cells = [v for v, _ in _cells(prow)]
            if len(cells) < len(header) - 1: continue
            col = lambda *keys: next((cells[j] for j, h in enumerate(header) if j < len(cells) and any(h.startswith(x) for x in keys)), "")
            raw_nm = col("name", "manager")
            nm = clean(raw_nm); m = LINK.search(nm); cm = LINK.search(clean(col("club")))
            if not m or not cm: continue
            s, e = parse_date(clean(col("from", "appointed"))), parse_date(clean(col("until", "to", "left")))
            if s[0] is None: continue
            rows.append(dict(name=person_name(link_title(m.group(1)), m.group(2)), link=link_title(m.group(1)), club_link=link_title(cm.group(1)),
                             start=s[0], start_prec=s[1], end=e[0], end_prec=e[1], caretaker=bool(CARE.search(nm)) or "double dagger" in raw_nm or "#b7e8b9" in prow))
    return pd.DataFrame(rows)


def parse_club_list(wikitext):
    """'List of <club> managers': tables with a name/manager column and from/to columns -> DataFrame[name, link, start, start_prec, end, end_prec, caretaker]"""
    rows = []
    for tbl in re.findall(r"\{\|(.*?)\n\|\}", wikitext, re.S):
        parts = re.split(r"\n\|-[^\n]*", "\n" + tbl)
        header = None
        for prow in parts:
            if header is None:
                hs = _header(prow)
                if hs and any(h in ("name", "manager") for h in hs) and any(h.startswith(("from", "appointed")) for h in hs) and any(h in ("to", "until", "left") or h.startswith("to") for h in hs):
                    header = hs
                continue
            cells = [v for v, _ in _cells(prow)]
            if len(cells) < 3: continue
            def col(*keys):
                for j, h in enumerate(header):
                    if j < len(cells) and any(h == k or h.startswith(k) for k in keys): return cells[j]
                return ""
            raw = col("name", "manager")
            nm = clean(raw); m = LINK.search(nm)
            name = person_name(link_title(m.group(1)), m.group(2)) if m and is_person(m.group(1)) else re.sub(r"\(.*?\)|\[\[|\]\]|\*|†|‡", "", nm).strip(" |")
            if not name or len(name) < 4: continue
            s_, e_ = parse_date(clean(col("from", "appointed"))), parse_date(clean(col("to", "until", "left")))
            if s_[0] is None: continue
            end_txt = clean(col("to", "until", "left")).lower()
            rows.append(dict(name=name, link=link_title(m.group(1)) if m and is_person(m.group(1)) else None, start=s_[0], start_prec=s_[1],
                             end=e_[0] if "present" not in end_txt else None, end_prec=e_[1] if "present" not in end_txt else None,
                             caretaker=bool(CARE.search(raw)) or "dagger" in raw or "#b7e8b9" in prow.lower() or bool(re.search(r"\(c\)|\{\{\s*c\s*\}\}", raw))))
    return pd.DataFrame(rows, columns=["name", "link", "start", "start_prec", "end", "end_prec", "caretaker"])


YEARS = re.compile(r"\b(1[89]\d\d|20\d\d)\s*(?:[–—-]\s*(1[89]\d\d|20\d\d|\d\d|present|now|current)?)?", re.I)


def _years(txt):
    """'1990–1993', '1990–93', '1994', '2019–present' -> (start year, end year or None for open, open?)"""
    m = YEARS.search(txt or "")
    if not m: return None
    a = int(m.group(1)); b = m.group(2)
    if b is None: return a, a, False
    if b.lower() in ("present", "now", "current"): return a, None, True
    b = int(b) if len(b) == 4 else int(str(a)[:2] + b)
    return (a, b, False) if b >= a else None


def parse_history(wikitext):
    """A club article's 'Managerial history' / 'Managers' section: bullets '[[Name]] (1990–1993)' or a table with a Years column.
    -> DataFrame[name, link, start, start_prec='year', end, end_prec='year', caretaker]"""
    rows = []
    for sec in re.split(r"\n(?==+[^=])", wikitext):
        head = sec.split("\n", 1)[0]
        if not re.search(r"manager|head coach", head, re.I) or re.search(r"staff|current|backroom|records?\b|statistics|honours|award", head, re.I): continue
        body = sec.split("\n", 1)[1] if "\n" in sec else ""
        for line in body.split("\n"):
            if line.startswith("*"):                                        # * [[Name]] (1990–1993)
                c = clean(line[1:]); m = LINK.search(c)
                rest = LINK.sub(lambda x: x.group(2) or x.group(1), c)
                y = _years(rest)
                name = person_name(link_title(m.group(1)), m.group(2)) if m and is_person(m.group(1)) else re.sub(r"\(.*?\)|[:–-].*$", "", rest).strip()
                if y and name and len(name) > 3:
                    rows.append(_yrow(name, link_title(m.group(1)) if m and is_person(m.group(1)) else None, y, bool(CARE.search(c))))
        for tbl in re.findall(r"\{\|(.*?)\n\|\}", body, re.S):
            parts = re.split(r"\n\|-[^\n]*", "\n" + tbl)
            header = None
            for prow in parts:
                if header is None:
                    hs = _header(prow)
                    if hs and any(h in ("name", "manager", "head coach") for h in hs) and any(h.startswith(("years", "tenure", "period", "dates")) for h in hs): header = hs
                    continue
                cells = [v for v, _ in _cells(prow)]
                if len(cells) < 2: continue
                get = lambda *ks: next((cells[j] for j, h in enumerate(header) if j < len(cells) and any(h.startswith(k) for k in ks)), "")
                raw = get("name", "manager", "head coach"); nm = clean(raw); m = LINK.search(nm)
                y = _years(clean(get("years", "tenure", "period", "dates")))
                name = person_name(link_title(m.group(1)), m.group(2)) if m and is_person(m.group(1)) else re.sub(r"\(.*?\)|\[\[|\]\]", "", nm).strip(" |")
                if y and name and len(name) > 3:
                    rows.append(_yrow(name, link_title(m.group(1)) if m and is_person(m.group(1)) else None, y, bool(CARE.search(raw))))
    return pd.DataFrame(rows, columns=["name", "link", "start", "start_prec", "end", "end_prec", "caretaker"])


def _yrow(name, link, y, care):
    a, b, open_ = y
    return dict(name=name, link=link, start=pd.Timestamp(a, 1, 1), start_prec="year", end=None if open_ else pd.Timestamp(b, 1, 1), end_prec=None if open_ else "year", caretaker=care)


def key(name, link):
    """identity of a person inside this source: the article title when linked, else the folded name"""
    if link: return "w:" + link
    return "n:" + " ".join(re.findall(r"[a-z]+", _FOLD((name or "").translate(_TR))))


# ---------------------------------------------------------------- spells per club
_TR = str.maketrans({"ø": "o", "Ø": "O", "æ": "ae", "Æ": "Ae", "þ": "th", "Þ": "Th", "ð": "d", "Ð": "D", "ł": "l", "Ł": "L", "ß": "ss", "đ": "d"})


def _same(a, b):
    """same person: same article, or same folded surname + first initial"""
    if a["link"] and b.get("link") and a["link"] == b["link"]: return True
    if isinstance(a.get("link"), str) and isinstance(b.get("link"), str) and a["link"] == b["link"]: return True
    na, nb = a.get("name"), b.get("name")
    fa = re.findall(r"[a-z]+", _FOLD((na if isinstance(na, str) else "").translate(_TR))); fb = re.findall(r"[a-z]+", _FOLD((nb if isinstance(nb, str) else "").translate(_TR)))
    return bool(fa and fb) and fa[-1] == fb[-1] and fa[0][0] == fb[0][0]


def build_spells(entries, changes=None, pl=None, bounds=None):
    """pl: exact spells for this club from the Premier League list and the club's own list of managers (name, link, start, end, precisions, caretaker)"""
    return _build(entries, changes, pl, bounds)


def _build(entries, changes, pl, bounds):
    """entries: {season: [infobox entries]} for ONE club; changes: rows of parse_changes for this club (with season); pl: Premier League list rows for this club.
    bounds: {season: (first match date, last match date)} of the club's league matches (default 1 Aug / 31 May).
    -> list of spells dict(name, link, start, start_prec, end, end_prec, caretaker, seasons, evidence)"""
    bounds = bounds or {}
    fb = lambda s: bounds.get(s, (pd.Timestamp(s, 8, 1), pd.Timestamp(s + 1, 5, 31)))
    ch = changes if changes is not None and len(changes) else pd.DataFrame(columns=["season", "out_name", "out_link", "vacancy", "vacancy_prec", "in_name", "in_link", "appointed", "appointed_prec", "in_caretaker"])
    segs, carry = [], {}                             # per season: list of groups, each group = dict(people=[entries], start, end)
    for s in sorted(entries):
        E = entries[s]
        if not E: continue
        groups = []
        for e in E:
            if groups and groups[-1]["g"] == e["group"]: groups[-1]["people"].append(e)
            else: groups.append(dict(g=e["group"], people=[e]))
        n = len(groups)
        c = ch[ch.season == s]
        c_prev = ch[ch.season == s - 1]
        for k, g in enumerate(groups):
            h = g["people"][-1]
            st = (h["frm"], h["frm_prec"]) if h["frm"] is not None else None
            en = (h["until"], h["until_prec"]) if h["until"] is not None else None
            # the changes table of the division: exact dates for this person leaving / arriving
            for r in c.itertuples():
                if en is None or en[1] != "day":
                    if r.vacancy is not None and pd.notna(r.vacancy) and any(_same(p, dict(name=r.out_name, link=r.out_link)) for p in g["people"]): en = (r.vacancy, r.vacancy_prec)
                if st is None or st[1] != "day":
                    if r.appointed is not None and pd.notna(r.appointed) and any(_same(p, dict(name=r.in_name, link=r.in_link)) for p in g["people"]): st = (r.appointed, r.appointed_prec)
            if k == 0 and (st is None or st[1] != "day"):                 # opened the season but was appointed during the previous one
                for r in c_prev.itertuples():
                    if r.appointed is not None and pd.notna(r.appointed) and any(_same(p, dict(name=r.in_name, link=r.in_link)) for p in g["people"]): st = (r.appointed, r.appointed_prec)
            # the club's list of managers / the Premier League list: exact dates for this person, inside this season
            if pl is not None and len(pl):
                lo, hi = pd.Timestamp(s, 5, 1), pd.Timestamp(s + 1, 7, 31)
                for r in pl.itertuples():
                    if not any(_same(p, dict(name=r.name, link=r.link)) for p in g["people"]): continue
                    if (st is None or st[1] != "day") and r.start_prec == "day" and lo <= r.start <= hi: st = (r.start, "day")
                    if (en is None or en[1] != "day") and pd.notna(r.end) and r.end_prec == "day" and lo <= r.end <= hi: en = (r.end, "day")
            if st is None:
                if k == 0: st = "SEASON_START"
                else:
                    pu = groups[k - 1].get("end")
                    st = pu if isinstance(pu, tuple) else "IN_SEASON"
            g["start"] = st
            g["end"] = en                            # completed below once the next group is known
        for k, g in enumerate(groups):
            if g["end"] is None:
                if k == n - 1: g["end"] = "SEASON_END"
                else:
                    ns = groups[k + 1]["start"]
                    g["end"] = ns if isinstance(ns, tuple) else "IN_SEASON"
            if k + 1 < n and isinstance(g["end"], tuple) and groups[k + 1]["start"] == "IN_SEASON": groups[k + 1]["start"] = g["end"]
        for g in groups: g["season"] = s
        # someone appointed after the season's last match belongs to the next season: carry his exact start there
        while len(groups) > 1 and isinstance(groups[-1]["start"], tuple) and groups[-1]["start"][1] == "day" and groups[-1]["start"][0] > fb(s)[1]:
            carry[s + 1] = groups.pop()
            if groups[-1]["end"] == "IN_SEASON" or groups[-1]["end"] == carry[s + 1]["start"]: groups[-1]["end"] = carry[s + 1]["start"]
        if s in carry and groups and groups[0]["start"] == "SEASON_START" and all(any(_same(p, q) for q in carry[s]["people"]) for p in groups[0]["people"]):
            groups[0]["start"] = carry[s]["start"]
        segs.append((s, groups))
    # stitch seasons: the last group of a season continues into the next season when the same people open it
    spells, open_ = [], None
    for i, (s, groups) in enumerate(segs):
        for k, g in enumerate(groups):
            if k == 0 and open_ is not None:
                prev_s = open_["seasons"][-1]
                cont = (s == prev_s + 1 and g["start"] == "SEASON_START" and len(g["people"]) == len(open_["people"])
                        and all(any(_same(p, q) for q in open_["people"]) for p in g["people"]))
                if cont:
                    open_["seasons"].append(s); open_["end"] = g["end"]
                    if not isinstance(g["end"], str) or g["end"] != "SEASON_END": spells.append(_close(open_, fb)); open_ = None
                    continue
                spells.append(_close(open_, fb)); open_ = None
            cur = dict(people=g["people"], start=g["start"], end=g["end"], seasons=[s])
            if cur["start"] == "SEASON_START": cur["start"] = ("by", fb(s)[0] - pd.Timedelta(days=1))     # in charge by the first match (which counts)
            if cur["start"] == "IN_SEASON": cur["start"] = ("by", fb(s)[1] - pd.Timedelta(days=1))      # by the season's last match
            if g["end"] == "SEASON_END" and k == len(groups) - 1: open_ = cur
            else: spells.append(_close(cur, fb))
    if open_ is not None: spells.append(_close(open_, fb))
    out = []
    for sp in spells:
        for p in sp["people"]:
            out.append(dict(name=p["name"], link=p["link"], start=sp["start"][0], start_prec=sp["start"][1], end=sp["end"][0], end_prec=sp["end"][1],
                            caretaker=any(q["caretaker"] for q in sp["people"]), seasons=sp["seasons"][:], joint=len(sp["people"]) > 1))
    out = [x for x in _apply_pl(out, pl) if _definite(x)]
    # list spells in periods no season article covers (exact dates both ends, 1990 on)
    if pl is not None and len(pl):
        win = [(x["start"], x["end"] if x["end"] is not None and pd.notna(x["end"]) else pd.Timestamp.max) for x in out]
        for r in pl.itertuples():
            if r.start_prec not in ("day", "month", "year") or r.end_prec not in ("day", "month", "year") or pd.isna(r.end) or r.end < pd.Timestamp(1990, 7, 1): continue
            x = dict(name=r.name, link=r.link if isinstance(r.link, str) else None, start=r.start, start_prec=r.start_prec, end=r.end, end_prec=r.end_prec,
                     caretaker=bool(r.caretaker), seasons=[r.start.year if r.start.month >= 7 else r.start.year - 1], joint=False, from_list=True)
            if not _definite(x): continue                    # '2002-2002' at year level says nothing definite
            lo = r.start if r.start_prec == "day" else r.start.replace(day=1) if r.start_prec == "month" else r.start.replace(month=1, day=1)
            hi = r.end if r.end_prec == "day" else r.end + pd.offsets.MonthEnd(0) if r.end_prec == "month" else r.end.replace(month=12, day=31)
            if any(a < hi and b > lo for a, b in win): continue
            out.append(x)
    return out


def _definite(x):
    """keep a spell only if there is a stretch where it is certain: after the latest possible start and before the earliest possible end"""
    s_hi = x["start"]                                    # 'by' / 'day': the latest possible start is the date itself; month: end of that month
    if x["start_prec"] == "month": s_hi = x["start"] + pd.offsets.MonthEnd(0)
    if x["start_prec"] == "year": s_hi = x["start"].replace(month=12, day=31)
    e_lo = x["end"] if x["end"] is not None and pd.notna(x["end"]) else pd.Timestamp.max
    if x["end_prec"] == "month" and pd.notna(x["end"]): e_lo = x["end"].replace(day=1)
    if x["end_prec"] == "year" and pd.notna(x["end"]): e_lo = x["end"].replace(month=1, day=1)
    return e_lo > s_hi


def _close(sp, fb):
    s_last = sp["seasons"][-1]
    st, en = sp["start"], sp["end"]
    if isinstance(st, tuple) and st and st[0] == "by": st = (st[1], "by")
    if en in ("SEASON_END",): en = (fb(s_last)[1] + pd.Timedelta(days=1), "after")       # still in charge at the season's last match
    elif en == "IN_SEASON": en = (fb(s_last)[0] + pd.Timedelta(days=1), "after")        # left at an unknown date during the season
    return dict(people=sp["people"], start=st, end=en, seasons=sp["seasons"])


def _apply_pl(spells, pl):
    """Premier League list: exact dates replace 'by' / 'after' / month bounds of the same person's spell at the club."""
    if pl is None or not len(pl): return spells
    for sp in spells:
        for r in pl.itertuples():
            if not _same(sp, dict(name=r.name, link=r.link)): continue
            rend = r.end if pd.notna(r.end) else pd.Timestamp.max
            if not (r.start <= (sp["end"] or pd.Timestamp.max) + pd.Timedelta(days=200) and rend >= sp["start"] - pd.Timedelta(days=200)): continue
            new_s = r.start if (sp["start_prec"] in ("by", "month", "year") and r.start_prec == "day" and r.start <= sp["start"] + pd.Timedelta(days=200)) else None
            new_e = r.end if (sp["end_prec"] in ("after", "month", "year") and pd.notna(r.end) and r.end_prec == "day" and r.end >= sp["end"] - pd.Timedelta(days=200)) else None
            s2, e2 = new_s if new_s is not None else sp["start"], new_e if new_e is not None else sp["end"]
            if e2 is not None and s2 is not None and e2 < s2: continue                  # a different spell of the same person
            if new_s is not None: sp["start"], sp["start_prec"] = new_s, "day"
            if new_e is not None: sp["end"], sp["end_prec"] = new_e, "day"
    return spells
