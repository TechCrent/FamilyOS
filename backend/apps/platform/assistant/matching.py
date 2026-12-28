"""Finding the right person or record by a name as people say it: spelling variants common from voice (Ama/Amma,
Kofi/Coffee), nicknames, word order and partial names. Pure functions, used by the tools and by the cards' name
lookup so both agree.

`best` never guesses: it returns every candidate that fits equally well, and the caller asks which one."""

from __future__ import annotations

import re
import unicodedata

# Names people use for each other. Each group reads as one name.
NICKNAMES = (
    {"kwame", "kwami", "kwamena"}, {"kofi", "koffi", "coffee"}, {"kwaku", "kuuku", "kuku"}, {"yaw", "yao"},
    {"kwabena", "kobina", "kobby", "kobbie"}, {"akosua", "akos", "kosi"}, {"abena", "abby"}, {"adwoa", "ajoa", "jojo"},
    {"afia", "afi", "efua"}, {"ama", "amma"}, {"esi", "essie", "esie"}, {"ekow", "ekow"}, {"kojo", "kwadwo", "kodwo"},
    {"elizabeth", "liz", "beth", "betty"}, {"william", "bill", "will", "billy"}, {"robert", "bob", "rob"},
    {"margaret", "maggie", "meg"}, {"michael", "mike"}, {"joseph", "joe"}, {"daniel", "dan", "danny"},
    {"samuel", "sam"}, {"richard", "rick", "dick"}, {"james", "jim", "jimmy"}, {"patricia", "pat"},
    {"catherine", "katherine", "kate", "cathy"}, {"john", "jon", "johnny"}, {"george", "jorge"},
    {"kwasi", "akwasi", "kwesi", "siisi"}, {"yaa", "yaaba"}, {"akua", "ekua", "kukua"}, {"esther", "hetty"},
    {"emmanuel", "emma", "manuel"}, {"benjamin", "ben", "benny"}, {"christopher", "chris"}, {"alexander", "alex"},
    {"anthony", "tony"}, {"edward", "eddie", "ned"}, {"francis", "frank"}, {"frederick", "fred", "freddie"},
    {"gabriel", "gabby"}, {"isaac", "ike"}, {"matthew", "matt"}, {"nicholas", "nick"},
    {"philip", "phil"}, {"solomon", "solo"}, {"stephen", "steven", "steve"}, {"theophilus", "theo"}, {"thomas", "tom"},
    {"timothy", "tim"}, {"victoria", "vic", "vicky"}, {"barbara", "barb"}, {"christiana", "christy"},
    {"deborah", "debbie"}, {"dorothy", "dot", "dora"}, {"jennifer", "jenny"}, {"josephine", "josie"},
    {"rebecca", "becky"}, {"susan", "susie"}, {"theresa", "tess"},
)
_MIN_PART = 3  # a shorter word ("my", "in") is left out of what was asked
_MIN_PREFIX = 4  # a start of a name must be this long: "Ama" is not "Amanda"


def fold(word: str) -> str:
    """A word as it sounds: no accents or capitals, and the spellings voice typing mixes up made the same."""
    w = unicodedata.normalize("NFKD", str(word or "")).encode("ascii", "ignore").decode().lower()
    w = re.sub(r"[^a-z]", "", w)
    w = w.replace("ph", "f").replace("ck", "k").replace("qu", "kw").replace("ee", "i").replace("ie", "i")
    w = re.sub(r"c(?![eiy])", "k", w)
    w = re.sub(r"(y|ey)$", "i", w)
    w = re.sub(r"(.)\1+", r"\1", w)
    return w


_GROUP = {}
for _n, _g in enumerate(NICKNAMES):
    for _w in _g:
        _GROUP.setdefault(fold(_w), _n)


def _parts(text: str) -> list[str]:
    return [p for p in re.split(r"[^\w]+", str(text or "").lower()) if p]


def _tier(query: str, name: str) -> int:
    """How well one name part fits one asked-for part: 3 the same, 2 sounds the same or a nickname, 1 a start of it."""
    if query == name:
        return 3
    fq, fn = fold(query), fold(name)
    if fq == fn or (fq in _GROUP and _GROUP.get(fq) == _GROUP.get(fn)):
        return 2
    if len(fq) >= _MIN_PREFIX and fn.startswith(fq):
        return 1
    return 0


def fit(query: str, names: list[str]) -> int:
    """How well a person fits what was said, 0 for not at all. Every asked-for word must fit a different word of the
    name (any order); the weakest word decides. A name written in full as asked counts higher still."""
    asked = [a for a in _parts(query) if len(a) >= _MIN_PART] or _parts(query)  # "my house in Accra": "my", "in" don't count
    if not asked:
        return 0
    best = 0
    for name in names:
        have = _parts(name)
        if not have:
            continue
        if asked == have and len(asked) > 1:  # a whole name, as written: one word may be a username shared by two
            return 4
        score, free = 4, list(have)
        for a in asked:
            pick = max(((_tier(a, h), h) for h in free), default=(0, ""))
            if pick[0] == 0:
                score = 0
                break
            score = min(score, pick[0])
            free.remove(pick[1])
        best = max(best, score)
    return best


def best(query: str, candidates: list[tuple[object, list[str]]]) -> tuple[list, list]:
    """(the ones that fit best, others that sound close). `candidates`: (thing, [its names, usernames, nicknames]).
    One in the first list is the answer; more than one means ask which. The second list is only a hint to say so."""
    scored = [(fit(query, names), thing) for thing, names in candidates]
    scored = [s for s in scored if s[0]]
    if not scored:
        return [], []
    top = max(s[0] for s in scored)
    chosen = [t for s, t in scored if s == top]
    close = [t for s, t in scored if 2 <= s < top]
    return chosen, close


def spellings(word: str) -> set[str]:
    """Other ways a word may be written in a record, for looking it up in text: nicknames of the same name."""
    f = fold(word)
    out = {str(word).lower()}
    group = _GROUP.get(f)
    if group is not None:
        out |= set(NICKNAMES[group])
    return out
