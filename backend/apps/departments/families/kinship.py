"""What follows from the recorded relationships.

- A husband or wife shares the other's children, unless the records show or suggest another parent (through_marriage).
- Two people with a child who aren't recorded as married are partners. A partner isn't the parent of the other's children.
- Children of the same parents are siblings; with one parent in common they are half-siblings, on the mother's or the
  father's side. Half, adoptive and step-siblings are all siblings: the kind is a detail.

Everything here is worked out each time it's shown. Nothing is stored, a recorded relationship always wins, and it gives
nobody any permission over anyone.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations

from .models import FamilyRelationship

RT = FamilyRelationship.RelationshipType
PARENTS = {RT.BIOLOGICAL_PARENT, RT.ADOPTIVE_PARENT, RT.STEP_PARENT}
OWN = {RT.BIOLOGICAL_PARENT, RT.ADOPTIVE_PARENT}
HALF = {RT.HALF_SIBLING, RT.MATERNAL_HALF_SIBLING, RT.PATERNAL_HALF_SIBLING}
SIBLINGS = {RT.SIBLING, RT.ADOPTIVE_SIBLING, RT.STEP_SIBLING, *HALF}
COUPLES = {RT.SPOUSE, RT.FORMER_SPOUSE, RT.PARTNER, RT.FORMER_PARTNER}
PARTED = {RT.FORMER_SPOUSE, RT.FORMER_PARTNER}
FEMALE, MALE = "female", "male"
YOUNGEST_PARENT = 13  # years older than the child, before a husband or wife is assumed to be a parent


@dataclass(frozen=True)
class Derived:
    """A link nobody recorded, shaped like a FamilyRelationship for the code that walks them."""

    from_person_id: object
    to_person_id: object
    relationship_type: str
    via_id: object  # the parent whose husband or wife this is, or the child two partners share
    custom_label: str = ""
    verification_status: str = "derived"

    @property
    def id(self) -> str:
        return f"derived-{self.from_person_id}-{self.to_person_id}"


def couples(rels) -> dict[frozenset, str]:
    """How each recorded couple stands. If a pair is recorded both ways, that they've parted is the later news."""
    out: dict = {}
    for r in rels:
        if r.relationship_type in COUPLES:
            pair = frozenset((r.from_person_id, r.to_person_id))
            if len(pair) == 2 and out.get(pair) not in PARTED:
                out[pair] = r.relationship_type
    return out


def _parents(rels) -> dict:
    """{child: {parent: kind}}. Of two records for the same pair, being a parent outweighs being a step-parent."""
    out = defaultdict(dict)
    for r in rels:
        if r.relationship_type in PARENTS and out[r.to_person_id].get(r.from_person_id) in (None, RT.STEP_PARENT):
            out[r.to_person_id][r.from_person_id] = r.relationship_type
    return out


def _disputed(r) -> bool:
    return bool(getattr(r, "is_disputed", False)) or getattr(r, "verification_status", "") == "disputed"


def had_children_together(rels, *, disputed=False) -> dict[frozenset, list]:
    """Two people recorded as a child's parents by birth, or as its adoptive parents: {pair: the children}."""
    out = defaultdict(list)
    for child, recorded in _parents([r for r in rels if disputed or not _disputed(r)]).items():
        for kind in OWN:
            for pair in combinations(sorted((p for p, k in recorded.items() if k == kind), key=str), 2):
                out[frozenset(pair)].append(child)
    return out


def worked_out(rels, births: dict | None = None) -> list[Derived]:
    """Every link that follows from the recorded ones: `rels` must be the recorded ones only."""
    return through_marriage(rels, births) + parents_together(rels)


def parents_together(rels) -> list[Derived]:
    """Two people with a child, and nothing recorded about the two of them, are partners: never husband and wife,
    because nobody said they married."""
    known = {frozenset((r.from_person_id, r.to_person_id)) for r in rels if r.relationship_type not in (RT.EXTENDED, RT.CUSTOM)}
    return [Derived(*sorted(pair, key=str), RT.PARTNER, children[0])
            for pair, children in had_children_together(rels).items() if pair not in known]


def through_marriage(rels, births: dict | None = None) -> list[Derived]:
    """The parent links that follow from being married.

    A child recorded for a husband or wife belongs to both of them. If the child's other parent is recorded, the husband
    or wife is the step-parent. If it isn't, and this parent has ever had anyone else (another husband or wife, a former
    one, a partner, or a child with someone), the records don't say who the other parent is, so nothing is assumed.
    Only marriage does this: a partner is a parent only when recorded as one. A disputed record is never built on. `births` ({person: date of birth}, where known) rules out someone too
    young to be the parent: they're the step-parent."""
    births = births or {}
    sure = [r for r in rels if not _disputed(r)]
    parents, together = _parents(sure), couples(sure)
    halves, mates, linked = defaultdict(set), defaultdict(set), set()
    for pair in (*couples(rels), *had_children_together(rels, disputed=True)):
        a, b = pair
        mates[a].add(b)
        mates[b].add(a)
    for r in rels:
        a, b = r.from_person_id, r.to_person_id
        if r.relationship_type in HALF:
            halves[a].add(b)
            halves[b].add(a)
        if r.relationship_type not in (RT.EXTENDED, RT.CUSTOM):
            linked.add(frozenset((a, b)))  # already recorded some other way, which wins
    above = {child: set(ps) for child, ps in parents.items()}

    def is_above(person, of) -> bool:
        todo, seen = [of], set()
        while todo:
            at = todo.pop()
            if at == person:
                return True
            if at not in seen:
                seen.add(at)
                todo.extend(above.get(at, ()))
        return False

    def kind_for(child, parent, spouse):
        recorded = parents[child]
        own = {p for p, kind in recorded.items() if kind in OWN and p != parent}
        same = {p for p in own if recorded[p] == recorded[parent]}
        if same or own & mates[parent]:
            return RT.STEP_PARENT  # the child's other parent is known, and it isn't the husband or wife
        if own:
            return None  # adopted by someone else, or born to someone else: not this couple's child to assume
        # Half-siblings who share this parent can't both be the husband's or wife's.
        rivals = [parents[h] for h in halves[child] if parent in parents.get(h, {})]
        if any(rival.get(spouse) in OWN for rival in rivals):
            return RT.STEP_PARENT
        if mates[parent] != {spouse}:
            return None
        if any(not any(k in OWN for p, k in rival.items() if p != parent) for rival in rivals):
            return None  # one of them is, but the records don't say which
        if spouse in births and child in births and births[child].year - births[spouse].year < YOUNGEST_PARENT:
            return RT.STEP_PARENT
        return recorded[parent]

    out = []
    for child, recorded in list(parents.items()):
        for parent in sorted((p for p, kind in recorded.items() if kind in OWN), key=str):
            spouses = [s for pair, how in together.items() if how == RT.SPOUSE and parent in pair for s in pair - {parent}]
            for spouse in sorted(spouses, key=str):
                if spouse in above[child] or frozenset((spouse, child)) in linked or is_above(child, spouse):
                    continue
                kind = kind_for(child, parent, spouse)
                if kind is not None:
                    above[child].add(spouse)
                    out.append(Derived(spouse, child, kind, parent))
    return out


def half_kind(gender: str) -> str:
    return {FEMALE: RT.MATERNAL_HALF_SIBLING, MALE: RT.PATERNAL_HALF_SIBLING}.get(gender or "", RT.HALF_SIBLING)


def _shared_kind(a: dict, b: dict, genders: dict) -> tuple[str, list]:
    """How two people with parents `a` and `b` ({parent: kind}) are siblings, and through whom."""
    shared = sorted(a.keys() & b.keys(), key=str)
    birth = [p for p in shared if a[p] == b[p] == RT.BIOLOGICAL_PARENT]
    if len(birth) > 1:
        return RT.SIBLING, birth
    if birth:
        births = [sum(1 for kind in side.values() if kind == RT.BIOLOGICAL_PARENT) for side in (a, b)]
        other_differs = min(births) > 1 or len(shared) > 1
        return (half_kind(genders.get(birth[0], "")) if other_differs else RT.SIBLING), birth
    if any(RT.STEP_PARENT not in (a[p], b[p]) for p in shared):
        return RT.ADOPTIVE_SIBLING, [p for p in shared if RT.STEP_PARENT not in (a[p], b[p])]
    return RT.STEP_SIBLING, shared


def siblings(rels, genders: dict) -> dict[frozenset, tuple[str, list]]:
    """Every pair of siblings: {pair: (kind, the parents they share)}. `rels` includes the links from marriage. It's
    one answer per pair, so it reads the same from either side."""
    parents, children = _parents([r for r in rels if not _disputed(r)]), defaultdict(set)
    for child, recorded in parents.items():
        for parent in recorded:
            children[parent].add(child)
    out: dict = {}
    for kids in children.values():
        for a, b in combinations(kids, 2):
            pair = frozenset((a, b))
            if pair not in out:
                out[pair] = _shared_kind(parents[a], parents[b], genders)
    for r in rels:
        if r.relationship_type not in SIBLINGS:
            continue
        pair = frozenset((r.from_person_id, r.to_person_id))
        worked_out = out.get(pair)
        kind = r.relationship_type
        if kind == RT.HALF_SIBLING and worked_out and worked_out[0] in HALF:
            kind = worked_out[0]  # recorded without a side, which their parents show
        out[pair] = (kind, worked_out[1] if worked_out else [])
    return out


_WORDS = {
    # what the other person is: (female, male, not recorded)
    "parent": ("mother", "father", "parent"), "adoptive_parent": ("adoptive mother", "adoptive father", "adoptive parent"),
    "step_parent": ("stepmother", "stepfather", "step-parent"), "child": ("daughter", "son", "child"),
    "adopted_child": ("adopted daughter", "adopted son", "adopted child"),
    "step_child": ("stepdaughter", "stepson", "step-child"), RT.SPOUSE: ("wife", "husband", "husband or wife"),
    RT.FORMER_SPOUSE: ("former wife", "former husband", "former husband or wife"),
    RT.PARTNER: ("partner",) * 3, RT.FORMER_PARTNER: ("former partner",) * 3,
    RT.SIBLING: ("sister", "brother", "sibling"), RT.ADOPTIVE_SIBLING: ("adoptive sister", "adoptive brother", "adoptive sibling"),
    RT.STEP_SIBLING: ("stepsister", "stepbrother", "step-sibling"),
    "half": ("half-sister", "half-brother", "half-sibling"),
}
_SIDE = {RT.MATERNAL_HALF_SIBLING: "Same mother", RT.PATERNAL_HALF_SIBLING: "Same father"}


def _word(key, gender) -> str:
    female, male, unknown = _WORDS[key]
    return female if gender == FEMALE else male if gender == MALE else unknown


def close_family(person_id, rels, names: dict, genders: dict) -> list[dict]:
    """Someone's parents, husbands and wives, siblings and children, once each, in words. `names` holds who may be shown."""
    out: dict = {}
    order = {"parent": 0, "partner": 1, "sibling": 2, "child": 3}

    def add(other, group, word, detail="", rel=None):
        if other in names and other != person_id and (group, other) not in out:
            recorded = rel is not None and not isinstance(rel, Derived)
            out[(group, other)] = {"person_id": str(other), "name": names[other], "group": group, "is": word, "detail": detail,
                                   "relationship_id": str(rel.id) if recorded else None}

    pairs, together = couples(rels), had_children_together(rels)
    # Recorded links first, so one of those is what's kept.
    for r in sorted(rels, key=lambda r: isinstance(r, Derived)):
        kind, up, down = r.relationship_type, r.from_person_id, r.to_person_id
        if person_id not in (up, down):
            continue
        other = up if down == person_id else down
        gender = genders.get(other, "")
        via = f"Through {names[r.via_id]}" if isinstance(r, Derived) and r.via_id in names else ""
        if kind in PARENTS and other == up:
            add(other, "parent", _word("parent" if kind == RT.BIOLOGICAL_PARENT else str(kind), gender), via, r)
        elif kind in PARENTS:
            key = {RT.BIOLOGICAL_PARENT: "child", RT.ADOPTIVE_PARENT: "adopted_child"}.get(kind, "step_child")
            add(other, "child", _word(key, gender), via, r)
        elif kind in COUPLES and frozenset((up, down)) in pairs:
            child = names.get(together[frozenset((up, down))][0]) if together.get(frozenset((up, down))) else None
            detail = f"{child}'s {_word('parent', gender)}" if child and kind != RT.SPOUSE else ""
            add(other, "partner", _word(pairs[frozenset((up, down))], gender), detail, r)
    recorded = {frozenset((r.from_person_id, r.to_person_id)): r for r in rels if r.relationship_type in SIBLINGS}
    for pair, (kind, shared) in siblings(rels, genders).items():
        if person_id not in pair or len(pair) != 2:
            continue
        other = next(iter(pair - {person_id}))
        through = [names[p] for p in shared if p in names]
        detail = _SIDE.get(kind, "")
        if kind in HALF and through:
            detail = f"{detail}, {through[0]}" if detail else f"Through {through[0]}"
        elif kind in HALF and not detail:
            detail = "Which parent they share isn't recorded"
        elif kind == RT.SIBLING and len(through) == 1 and pair not in recorded:
            detail = f"Through {through[0]}"  # one parent is known, and nothing says the other differs
        add(other, "sibling", _word("half" if kind in HALF else kind, genders.get(other, "")), detail, recorded.get(pair))
    return sorted(out.values(), key=lambda x: (order[x["group"]], x["name"]))
