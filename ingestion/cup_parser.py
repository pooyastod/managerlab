"""Parse OpenFootball cup / European-competition 'Football.TXT' files (CC0) -> list of dicts.
Keeps the round, the score after extra time (what the file calls the result), half-time, penalties and a country tag like "(ENG)".
Pure python, no DB. Lines it cannot read are returned separately so nothing is dropped silently."""
import re, datetime as dt
MON = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
DATE = re.compile(r"^\s*(?:\w{3}\s+)?(\w{3})\s+(\d{1,2})(?:\s+(\d{4}))?\s*$")
ROUND = re.compile(r"^\s*▪\s*(.+?)\s*$")
TAG = re.compile(r"\s*\(([A-Z]{2,3})\)\s*$")
SC = (r"(?:(?P<p1>\d+)-(?P<p2>\d+)\s+pen\.\s+)?(?P<s1>\d+)-(?P<s2>\d+)(?P<aet>\s+a\.e\.t\.)?"
      r"(?:\s*\((?P<a1>\d+)-(?P<a2>\d+)(?:\s*,\s*(?P<h1>\d+)-(?P<h2>\d+))?\))?")
V = re.compile(r"^\s+(?:\d{1,2}[:.]\d{2}\s+)?(?P<h>.+?)\s+v\s+(?P<a>.+?)\s{2,}" + SC + r"(?:\s+@.*)?\s*$")
V1 = re.compile(r"^\s+(?:\d{1,2}[:.]\d{2}\s+)?(?P<h>.+?)\s+v\s+(?P<a>.+?)\s+" + SC + r"(?:\s+@.*)?\s*$")
N = re.compile(r"^\s+(?:\d{1,2}[:.]\d{2}\s+)?(?P<h>.+?)\s{2,}" + SC + r"\s{2,}(?P<a>.+?)\s*$")

PENONLY = re.compile(r"(?P<p1>\d+)-(?P<p2>\d+)\s+pen\.\s*\((?P<rest>\d+-\d+(?:\s*,\s*\d+-\d+)?)\)")
PENONLY = re.compile(r"(?P<p1>\d+)-(?P<p2>\d+)\s+pen\.\s*(?=\()(?P<rest>\(\d+-\d+(?:\s*,\s*\d+-\d+)?\))")

def team(s):
    s = s.strip(); m = TAG.search(s)
    return (s[:m.start()].strip(), m.group(1)) if m else (s, None)

def parse(text, season_start_year):
    rows, bad, cur, rnd = [], [], None, ""
    for ln, line in enumerate(text.splitlines(), 1):
        line = line.rstrip()
        if not line.strip() or line.lstrip().startswith("#") or line.startswith("="): continue
        m = ROUND.match(line)
        if m: rnd = m.group(1); continue
        m = DATE.match(line)
        if m and m.group(1) in MON:
            mo, d = MON[m.group(1)], int(m.group(2))
            y = int(m.group(3)) if m.group(3) else (season_start_year if mo >= 7 else season_start_year + 1)
            cur = dt.date(y, mo, d); continue
        if line.lstrip().startswith("(") or "|" in line[:12]: continue          # goal lines / group tables
        note = None; mn = re.search(r"\s+\[([^\]]+)\]\s*$", line)
        if mn: note = mn.group(1).strip().lower(); line = line[:mn.start()]            # e.g. [awarded]: result decided off the pitch
        po = PENONLY.search(line); pens_only = None
        if po:                                                                   # "9-8 pen. (0-0)": shoot-out only; the bracket is the 90-minute score
            pens_only = (int(po["p1"]), int(po["p2"])); inner = po["rest"][1:-1].split(","); line = line[:po.start()] + inner[0].strip() + ((" (" + inner[1].strip() + ")") if len(inner) > 1 else "")
        m = V.match(line) or V1.match(line) or N.match(line)
        if not m or cur is None:
            if re.search(r"\d+-\d+", line) and not line.lstrip().startswith(("(", "[")): bad.append((ln, line.strip()))
            continue
        (h, ht), (a, at) = team(m["h"]), team(m["a"])
        g = lambda k: int(m[k]) if m[k] is not None else None
        rows.append(dict(note=note, date=cur, round=rnd, home=h, away=a, home_tag=ht, away_tag=at, hs=g("s1"), as_=g("s2"), aet=bool(m["aet"]),
                         pens=(g("p1"), g("p2")) if m["p1"] is not None else pens_only,
                         ht=(g("a1"), g("a2")) if (m["h1"] is None and m["a1"] is not None and not m["aet"]) else ((g("h1"), g("h2")) if m["h1"] is not None else None)))
    return rows, bad
