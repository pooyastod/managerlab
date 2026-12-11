"""Person-name matching for managers: accent/punctuation-insensitive, nickname-aware. Used to (a) match Transfermarkt names to existing managers and
(b) flag duplicate manager records. NEVER used for clubs. 'certain' = identical after canonicalisation; 'likely' = needs a human."""
import re, unicodedata

NICK = {"rafa": "rafael", "pep": "josep", "pepe": "jose", "max": "massimiliano", "gigi": "luigi", "beppe": "giuseppe", "pippo": "filippo", "paco": "francisco",
        "kiko": "francisco", "manolo": "manuel", "manu": "manuel", "quique": "enrique", "luiz": "luis", "mick": "michael", "mike": "michael", "mickey": "michael",
        "bobby": "robert", "bob": "robert", "robbie": "robert", "tony": "anthony", "jim": "james", "jimmy": "james", "tom": "thomas", "tommy": "thomas",
        "steve": "steven", "stephen": "steven", "dave": "david", "davie": "david", "andy": "andrew", "alex": "alexander", "ron": "ronald", "ronnie": "ronald",
        "bill": "william", "billy": "william", "willie": "william", "joe": "joseph", "joey": "joseph", "chris": "christopher", "kenny": "kenneth", "ken": "kenneth",
        "dan": "daniel", "danny": "daniel", "sam": "samuel", "sammy": "samuel", "pat": "patrick", "paddy": "patrick", "carletto": "carlo", "jupp": "josef",
        "nico": "nicolas", "fede": "federico", "toni": "antonio", "tino": "agostino"}

def tokens(name: str) -> list:
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9 ]", " ", s.replace(".", ""))
    return [NICK.get(t, t) for t in s.split()]

def person_key(name: str) -> str: return " ".join(tokens(name))

def same_person(a: str, b: str):
    """'certain' | 'likely' | None"""
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb: return None
    if ta == tb: return "certain"
    if ta[-1] == tb[-1] and ta[0][0] == tb[0][0] and (len(ta[0]) == 1 or len(tb[0]) == 1 or ta[0] == tb[0]): return "likely"      # "J. Klopp" / "Jurgen Klopp"
    s, l = (set(ta), set(tb)) if len(ta) <= len(tb) else (set(tb), set(ta))
    if len(s) >= 2 and s <= l: return "likely"                                                                                  # "Pep Guardiola" / "Josep Guardiola Sala"
    return None
