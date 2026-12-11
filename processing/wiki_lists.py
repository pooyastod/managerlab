"""Parse Wikipedia 'list of managers' tables (rendered HTML from the API) into dated spells. Pure stdlib + pandas, no network.
parse_page(html, lang) -> DataFrame[name, link, start, start_prec, end, end_prec, open_end, caretaker, table, row]
Only tables that look like a manager list (a name column + from/to or period columns, mostly day-precise dates) are used."""
import re, unicodedata
from html.parser import HTMLParser
import pandas as pd

MONTHS = {}
for lang, names in {
    "en": "january february march april may june july august september october november december",
    "de": "januar februar märz april mai juni juli august september oktober november dezember",
    "it": "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre",
    "es": "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre",
    "fr": "janvier février mars avril mai juin juillet août septembre octobre novembre décembre",
    "pt": "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro",
    "nl": "januari februari maart april mei juni juli augustus september oktober november december",
    "tr": "ocak şubat mart nisan mayıs haziran temmuz ağustos eylül ekim kasım aralık",
}.items():
    for i, m in enumerate(names.split(), 1):
        MONTHS[m] = i
        MONTHS.setdefault(m[:3], i)
MONTHS.update({"sept": 9, "jän": 1, "jänner": 1, "setiembre": 9, "mrt": 3, "okt": 10, "dez": 12, "mei": 5})
_FOLD = lambda s: "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch)).lower()
MONTHS.update({_FOLD(k): v for k, v in list(MONTHS.items())})
PRESENT = re.compile(r"present|current|incumbent|heute|aktuell|oggi|in carica|presente|actualidad|actual|en cours|aujourd|atual|actualmente|heden|huidig|nu\b|günümüz|halen|devam", re.I)
CARETAKER = re.compile(r"caretaker|interim|\(c\)|\(ct\)|ad interim|interino|intérim|interimstrainer|traghettatore|geçici|vekaleten|vekâleten|tijdelijk|kommissarisch", re.I)
H_NAME = re.compile(r"^(name|manager|head coach|coach|trainer|allenatore|entrenador|entraîneur|treinador|técnico|naam|teknik direktör|nome|nombre|nom|cheftrainer|tecnico)\b", re.I)
H_FROM = re.compile(r"^(görev başlangıcı|başlangıc|from|start|appointed|began|von|ab|beginn|amtsantritt|dal|da|inizio|desde|inicio|début|de|du|início|van|vanaf|başlangıç|baslangic|date appointed|appointment)\b", re.I)
H_TO = re.compile(r"^(görev bitişi|bitiş|to|until|end|left|departed|bis|ende|al|a|fine|hasta|fin|à|au|até|fim|tot|t/m|bitiş|bitis|date left|date of departure)\b", re.I)
GOOD_H = re.compile(r"manager|coach|trainer|entra[iî]neur|allenator|entrenador|t[ée]cnico|treinador|teknik|chef|bondscoach|trainers|managerial", re.I)
BAD_H = re.compile(r"presid|chairm|owner|propri|actionna|sharehold|captain|capit|kapit|kapitän|assistant|adjoint|co-entr|staff|director|directeur|direttor|board|vorstand|vorsitz|record|player|joueur|giocator|jugador|spieler|scorer|buteur|kit|sponsor|stadium|stade|honou?r|palmar|season|saison|stagion|temporad|youth|jeunes|women|féminin|femmin|reserve|réserve", re.I)
H_PERIOD = re.compile(r"^(period|tenure|time in charge|years|dates|zeitraum|amtszeit|periodo|período|période|periode|dönem|seasons|years active|spell)\b", re.I)


class _Tables(HTMLParser):
    """Collect every <table> as rows of cells: dict(text, links=[titles], th=bool, rs, cs). Skips footnotes, hidden spans, sortkeys."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.stack, self.skip, self.cell, self.tag_skip = [], [], 0, None, []
        self.heading, self.in_h = "", None              # text of the latest section heading (h2-h4) before each table

    def handle_starttag(self, tag, a):
        a = dict(a)
        if tag == "table":
            self.stack.append(dict(cls=a.get("class", ""), rows=[], caption="", heading=self.heading))
            return
        if tag in ("h2", "h3", "h4") and not self.stack and not self.skip:
            self.in_h = tag; self.heading = ""; return
        if not self.stack: return
        t = self.stack[-1]
        if self.skip:
            if tag not in ("br", "img", "wbr", "hr", "meta", "link", "input"): self.skip += 1
            return
        style = (a.get("style") or "").replace(" ", "").lower()
        cls = a.get("class") or ""
        if tag in ("sup", "style", "script") or "display:none" in style or "sortkey" in cls or "reference" in cls or "mw-ref" in cls or "flagicon" in cls:
            self.skip = 1; return
        if tag == "tr": t["rows"].append([]); self.row_italic = int("italic" in style)
        elif tag in ("td", "th") and t["rows"] is not None:
            if not t["rows"]: t["rows"].append([])
            def num(v):
                m = re.match(r"\d+", v or "1"); return int(m.group()) if m else 1
            self.cell = dict(text="", links=[], th=tag == "th", rs=num(a.get("rowspan")), cs=num(a.get("colspan")), italic=int("italic" in style) + getattr(self, "row_italic", 0))
            t["rows"][-1].append(self.cell)
        elif tag == "br" and self.cell is not None: self.cell["text"] += "\n"
        elif tag == "a" and self.cell is not None:
            href = a.get("href") or ""
            path = href[6:] if href.startswith("/wiki/") else href[2:] if href.startswith("./") else None
            if path is not None and ":" not in path.split("?")[0] and "redlink=1" not in href and "new" not in cls.split():
                title = (a.get("title") or "").replace("_", " ")
                if title and "page does not exist" not in title: self.cell["links"].append(title)
        elif self.cell is not None and (tag == "i" or "italic" in style): self.cell["italic"] += 1

    def handle_endtag(self, tag):
        if tag == self.in_h: self.in_h = None; return
        if self.skip:
            self.skip -= 1; return
        if tag == "table" and self.stack:
            self.tables.append(self.stack.pop()); self.cell = None
        elif tag in ("td", "th"): self.cell = None

    def handle_data(self, d):
        if self.in_h and not self.skip: self.heading += d; return
        if self.skip or not self.stack: return
        if self.cell is not None: self.cell["text"] += d


def _grid(rows):
    """Expand rowspan/colspan into a rectangular grid of cell dicts (same object repeated)."""
    out, pending = [], {}
    for r in rows:
        line, ci, it = [], 0, iter(r)
        cells = list(r)
        k = 0
        while k < len(cells) or ci in pending:
            if ci in pending:
                c, left = pending[ci]
                line.append(c)
                if left > 1: pending[ci] = (c, left - 1)
                else: del pending[ci]
                ci += 1; continue
            c = cells[k]; k += 1
            for _ in range(c["cs"]):
                line.append(c)
                if c["rs"] > 1: pending[ci] = (c, c["rs"] - 1)
                ci += 1
        out.append(line)
    return out


def _clean(s):
    s = re.sub(r"\[[^\]]*\]", "", s or "")
    return re.sub(r"[ \t\xa0]+", " ", s).strip()


def parse_date(s):
    """-> (Timestamp|None, precision|None, is_present). Handles '3 June 2023', 'June 3, 2023', '3. Juni 2023', '3 de junio de 2023', '03.06.2023',
    '2023-06-03', 'June 2023', '2023'."""
    s = _clean(s)
    if not s or s in ("-", "–", "—", "?"): return None, None, False
    if PRESENT.search(s) and not re.search(r"\d{4}", s): return None, None, True
    f = _FOLD(s).replace("1er", "1").replace("1º", "1").replace("º", "")
    m = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", f)
    if m: return _ts(int(m[1]), int(m[2]), int(m[3]), "day")
    m = re.search(r"\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b", f)
    if m: return _ts(int(m[3]), int(m[2]), int(m[1]), "day")
    m = re.search(r"\b(\d{1,2})\.?\s+(?:de\s+)?([a-zçşğüöıâ]+)\.?\s+(?:de\s+)?(\d{4})\b", f)
    if m and m[2] in MONTHS: return _ts(int(m[3]), MONTHS[m[2]], int(m[1]), "day")
    m = re.search(r"\b([a-zçşğüöıâ]+)\.?\s+(\d{1,2}),?\s+(\d{4})\b", f)
    if m and m[1] in MONTHS: return _ts(int(m[3]), MONTHS[m[1]], int(m[2]), "day")
    m = re.search(r"\b([a-zçşğüöıâ]+)\.?\s+(?:de\s+)?(\d{4})\b", f)
    if m and m[1] in MONTHS: return _ts(int(m[2]), MONTHS[m[1]], 1, "month")
    m = re.search(r"\b(\d{1,2})[./](\d{4})\b", f)
    if m and 1 <= int(m[1]) <= 12: return _ts(int(m[2]), int(m[1]), 1, "month")
    m = re.fullmatch(r"(?:c\.\s*)?(\d{4})", f.strip())
    if m: return _ts(int(m[1]), 1, 1, "year")
    return None, None, False


def _ts(y, mo, d, p):
    try:
        if not (1850 <= y <= 2100): return None, None, False
        return pd.Timestamp(y, mo, d), p, False
    except ValueError: return None, None, False


_DASH = re.compile(r"\s*[–—−]\s*|\s+-\s+|\s+(?:to|bis|al|a|hasta|à|até|tot)\s+")


def _period(s):
    s = _clean(s)
    parts = _DASH.split(s, maxsplit=1)
    if len(parts) == 1:
        m = re.fullmatch(r"(\d{4})-(\d{4})", s)
        if m: parts = [m[1], m[2]]
        else: return parse_date(s), (None, None, False)
    return parse_date(parts[0]), parse_date(parts[1])


def _tok(s):
    return {t for t in re.findall(r"[a-z]+", _FOLD(s)) if len(t) > 2}


def _names(cell):
    """One cell -> list of (name, link). Joint managers (several names / several linked people) -> several entries.
    A link is only attached to a name that shares a word with the link title (never a neighbour's link)."""
    text = re.sub(r"\((?:caretaker|interim|c|ct|player[- ]manager|2nd spell|second spell|\d+)\)", "", _clean(cell["text"]), flags=re.I)
    text = re.sub(r"[*†‡§¤#^]+", "", text).strip()
    links = [l for l in cell["links"] if not re.search(r"(national|football team|F\.C\.|flag|^\d{4})", l)]
    parts = [p.strip(" ,;") for p in re.split(r"\s*(?:&|\n|/|,| and | und | e | y | et | en | ve )\s*", text) if p.strip(" ,;")]
    if len(parts) <= 1 and len(links) >= 2:
        named = [l for l in links if _tok(l) & _tok(text)]          # a flag/country link next to the name is not a second manager
        if len(named) >= 2: return [(re.sub(r"\s*\(.*\)$", "", l), l) for l in named]
        links = named
    out = []
    for p in parts or [text]:
        lk = next((l for l in links if _tok(l) & _tok(p)), None)
        out.append((p, lk))
    return out


def _headers(grid):
    """Number of leading header rows (all th) and the combined header text per column."""
    n = 0
    while n < len(grid) and grid[n] and all(c["th"] for c in grid[n]): n += 1
    if n == 0: return 0, []
    width = max(len(r) for r in grid[:n])
    heads = []
    for j in range(width):
        bits = []
        for r in grid[:n]:
            if j < len(r):
                t = _clean(r[j]["text"]).replace("\n", " ")
                if t and t not in bits: bits.append(t)
        heads.append(" ".join(bits))
    return n, heads


def _pick(heads, rx, skip=()):
    for j, h in enumerate(heads):
        if j in skip: continue
        for piece in [h] + h.split(" "):
            if rx.match(piece.strip().lower()): return j
    return None


def _legend(html):
    """How this page marks caretakers: (italic_means_caretaker, set of symbols that mean caretaker)."""
    txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
    ital = bool(re.search(r"(caretaker|interim|acting|kommissarisch|ad interim|interino|intérim)[^.]{0,150}ital|ital[^.]{0,150}(caretaker|interim|acting|kommissarisch|interino|intérim)", txt, re.I))
    syms = {m[1] for m in re.finditer(r"([*†‡§¤#^])\s*(?:=|:|–|-)?\s*(?:denotes |indicates |)?(?:a )?(caretaker|interim|acting|kommissarisch|interino|intérim)", txt, re.I)}
    return ital, syms


def _fix_year_typos(d):
    """Tables are chronological. A row whose start falls before the previous row's start but fits between the previous and the next row once its year
    is +1 is a year typo on the page (e.g. '9 March 2024' for 2025): shift its start (and an end in the same year) by one year, flagged year_fixed."""
    d = d.assign(year_fixed=False)
    order = d.drop_duplicates("row").sort_values("row")
    starts = order.start.tolist(); rows = order.row.tolist(); prec = order.start_prec.tolist()
    for k in range(1, len(rows)):
        prev, cur = starts[k - 1], starts[k]
        if prec[k] != "day" or prec[k - 1] != "day": continue
        nxt = starts[k + 1] if k + 1 < len(rows) else None
        if cur >= prev - pd.Timedelta(days=30): continue
        try: fixed = cur.replace(year=cur.year + 1)
        except ValueError: continue
        if fixed >= prev and (nxt is None or fixed <= nxt):
            m = d.row == rows[k]
            d.loc[m, "start"] = fixed; d.loc[m, "year_fixed"] = True
            e = d.loc[m, "end"]
            d.loc[m & e.notna() & (e < fixed), "end"] = e[e.notna() & (e < fixed)].map(lambda x: x.replace(year=x.year + 1))
            starts[k] = fixed
    return d


def parse_page(html, lang="en", strict=False):
    """strict (a club article rather than a list page): only tables under a heading about managers/coaches are read.
    Always skipped: tables under headings about presidents, owners, captains, assistants, staff, players, records, youth/women/reserve teams."""
    p = _Tables(); p.feed(html)
    ital, syms = _legend(html)
    out = []
    for ti, t in enumerate(p.tables):
        hd = (t.get("heading") or "") + " " + (t.get("caption") or "")
        if BAD_H.search(hd): continue
        if strict and not GOOD_H.search(hd): continue
        grid = _grid(t["rows"])
        if len(grid) < 4: continue
        n, heads = _headers(grid)
        if not heads: continue
        jn = _pick(heads, H_NAME)
        if jn is None: continue
        jf = _pick(heads, H_FROM, skip={jn}); jt = _pick(heads, H_TO, skip={jn, jf} - {None})
        jp = _pick(heads, H_PERIOD, skip={jn})
        if not ((jf is not None and jt is not None and jf != jt) or jp is not None): continue
        jnote = [j for j, h in enumerate(heads) if re.search(r"note|role|remark|bemerk|anmerk|nota|rol|status|position|funzione|funci", h, re.I)]
        rows = []
        for ri, r in enumerate(grid[n:]):
            if len(r) <= max(x for x in (jn, jf, jt, jp) if x is not None): continue
            if all(c["th"] for c in r) and len({id(c) for c in r}) == 1: continue   # section divider row
            if jf is not None and jt is not None and jf != jt:
                s, e = parse_date(r[jf]["text"]), parse_date(r[jt]["text"])
            else:
                s, e = _period(r[jp]["text"])
            if s[0] is None: continue
            note = " ".join(_clean(r[j]["text"]) for j in jnote if j < len(r))
            care = bool(CARETAKER.search(r[jn]["text"] + " " + note)) or (ital and r[jn]["italic"] > 0) or any(x in r[jn]["text"] for x in syms)
            for name, link in _names(r[jn]):
                if not name or len(name) < 3 or re.fullmatch(r"[\d\W]+", name): continue
                rows.append(dict(name=name, link=link, start=s[0], start_prec=s[1], end=e[0], end_prec=e[1], open_end=e[2], caretaker=care, table=ti, row=ri))
        if len(rows) < 4: continue
        d = _fix_year_typos(pd.DataFrame(rows))
        if d.start_prec.isin(["day", "month"]).mean() < 0.5: continue   # year-only tables add nothing over Wikidata
        out.append(d)
    if not out: return pd.DataFrame(columns=["name", "link", "start", "start_prec", "end", "end_prec", "open_end", "caretaker", "table", "row"])
    d = pd.concat(out, ignore_index=True).drop_duplicates(["name", "start"])
    return d.sort_values(["start", "table", "row"]).reset_index(drop=True)


def fill_ends(d):
    """A past spell with no end date (and not marked 'present') ends when the next different manager starts (flagged end_inferred)."""
    d = d.sort_values("start").reset_index(drop=True).assign(end_inferred=False)
    for i in d.index[d.end.isna() & ~d.open_end]:
        later = d[(d.start > d.at[i, "start"]) & (d.name != d.at[i, "name"])]
        if len(later):
            d.at[i, "end"] = later.start.min(); d.at[i, "end_prec"] = "day" if later.iloc[0].start_prec == "day" else later.iloc[0].start_prec; d.at[i, "end_inferred"] = True
    return d
