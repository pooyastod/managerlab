"""Club entity resolution: exact -> normalized -> fuzzy (queued for review, NEVER auto-merged)."""
import re, unicodedata
from rapidfuzz import fuzz, process

_NOISE = {"fc","afc","cf","sc","the","club"}
_ABBR = {"utd": "united", "man": "manchester", "spurs": "tottenham hotspur", "wolves": "wolverhampton wanderers"}

def norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = s.replace(".", "")
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    toks = [_ABBR.get(t, t) for t in s.split()]
    return " ".join(t for t in toks if t not in _NOISE)

class ClubResolver:
    """canon: {club_id: canonical_name}; aliases: {alias_norm: club_id} (only reviewed aliases)."""
    def __init__(self, canon: dict, aliases: dict | None = None, fuzzy_cut: int = 92):
        self.canon, self.cut = canon, fuzzy_cut
        self.index = {norm(n): i for i, n in canon.items()}
        self.index.update(aliases or {})

    def resolve(self, name: str):
        """-> (club_id|None, method, score). Fuzzy hits return None + 'review' (caller queues them)."""
        if name in self.canon.values():
            cid = next(i for i, n in self.canon.items() if n == name); return cid, "exact", 100
        n = norm(name)
        if n in self.index: return self.index[n], "normalized", 100
        best = process.extractOne(n, list(self.index), scorer=fuzz.token_sort_ratio)
        if best and best[1] >= self.cut: return None, "review", best[1]
        return None, "unmatched", best[1] if best else 0
