"""Parse OpenFootball 'Football.TXT' league files -> rows (date, home, away, hg, ag). Pure python; no DB. Stops at the play-offs section."""
import re, datetime as dt
MON = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
DATE = re.compile(r"^\s*(?:\w{3}\s+)?(\w{3})\s+(\d{1,2})(?:\s+(\d{4}))?\s*$")
MATCH = re.compile(r"^\s+(?:\d{1,2}[:.]\d{2}\s+)?(.+?)\s{2,}(\d+)-(\d+)(?:\s+\(\d+-\d+\))?(?:\s+[a-zA-Z.]+)?\s{2,}(.+?)\s*$")

MATCH_V = re.compile(r"^\s+(?:\d{1,2}[:.]\d{2}\s+)?(.+?)\s+v\s+(.+?)\s{2,}(\d+)-(\d+)(?:\s.*)?$")     # newer layout: "Home   v Away   2-1 (1-0)"

def parse(text, season_start_year):
    rows, cur = [], None
    for line in text.splitlines():
        if re.match(r"^\s*▪\s*play-?offs?\b", line, re.I): break
        m = DATE.match(line)
        if m and m.group(1) in MON:
            mo, d = MON[m.group(1)], int(m.group(2))
            y = int(m.group(3)) if m.group(3) else (season_start_year if mo >= 7 else season_start_year + 1)
            cur = dt.date(y, mo, d); continue
        line = line.rstrip()
        m = MATCH_V.match(line)
        if m and cur: rows.append((cur, m.group(1).strip(), m.group(2).strip(), int(m.group(3)), int(m.group(4)))); continue
        m = MATCH.match(line)
        if m and cur: rows.append((cur, m.group(1).strip(), m.group(4).strip(), int(m.group(2)), int(m.group(3))))
    return rows
