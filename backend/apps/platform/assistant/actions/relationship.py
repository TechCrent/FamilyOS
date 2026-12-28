"""Record how two family members are related (Change): runs the family department's own
`record_relationship` as the person, so its rules hold: who may, no duplicates, nobody their own ancestor. People
without an account (children, those who have died) can be linked too."""

from __future__ import annotations

from . import Action, ActionError, Field, Prepared, options

# How `person` is related to `other`: (the stored type, whether `person` is the "from" side, the word on the card).
RELATIONS = {
    "parent": ("biological_parent", True, "parent"), "child": ("biological_parent", False, "child"),
    "adoptive_parent": ("adoptive_parent", True, "adoptive parent"),
    "adopted_child": ("adoptive_parent", False, "adopted child"),
    "step_parent": ("step_parent", True, "step-parent"), "step_child": ("step_parent", False, "step-child"),
    "guardian": ("guardian", True, "guardian"),
    "husband_or_wife": ("spouse", True, "husband or wife"),
    "former_husband_or_wife": ("former_spouse", True, "former husband or wife"),
    "partner": ("partner", True, "partner"), "former_partner": ("former_partner", True, "former partner"),
    "sibling": ("sibling", True, "sibling"),
    "half_sibling_same_mother": ("maternal_half_sibling", True, "half-sibling (same mother)"),
    "half_sibling_same_father": ("paternal_half_sibling", True, "half-sibling (same father)"),
    "half_sibling": ("half_sibling", True, "half-sibling (which parent isn't said)"),
    "adoptive_sibling": ("adoptive_sibling", True, "adoptive sibling"),
    "step_sibling": ("step_sibling", True, "step-sibling"),
}


def people_options(*, account, family_group) -> tuple[tuple[str, str], ...]:
    """Everyone on the family's list this person may see, to choose from."""
    from apps.departments.families import services as families
    from apps.platform.common.exceptions import PermissionDeniedError
    from apps.platform.identity.models import Person

    out = []
    for p in Person.objects.filter(id__in=families.family_person_ids(family_group), is_archived=False):
        try:
            seen = families.visible_person(account, family_group, p.id)
        except PermissionDeniedError:
            continue
        other = seen.legal_name if seen.legal_name and seen.legal_name != seen.display_name else ""
        out.append((str(p.id), f"{seen.display_name} ({other})" if other else seen.display_name))
    return tuple(sorted(out, key=lambda x: x[1].lower()))


def find_person(*, account, family_group, name: str):
    """Anyone on the family's list this person may see, by name."""
    from apps.departments.families import services as families
    from apps.platform.common.exceptions import PermissionDeniedError
    from apps.platform.identity.models import Person

    said = " ".join(str(name or "").split())
    if said.lower() in ("", "me", "myself", "i"):
        if not said or _is_console(account) or account.person_id is None:
            raise ActionError("Say both people's names.")
        return families.visible_person(account, family_group, account.person_id)
    people = Person.objects.filter(id__in=families.family_person_ids(family_group), is_archived=False)
    from ..matching import best

    found, seen = [], []
    for p in people.prefetch_related("name_variations"):
        if str(p.id) == said:  # chosen from a list
            return families.visible_person(account, family_group, p.id)
        try:
            seen.append((families.visible_person(account, family_group, p.id),
                         [x for x in [p.display_name, p.legal_name, p.preferred_name, *(v.name for v in p.name_variations.all())] if x]))
        except PermissionDeniedError:
            continue
    # Nicknames, voice spellings, either word order and part of a name all count; "Ama Mensah" isn't "Ama Mensah Owusu".
    found, _close = best(said, seen)
    if not found:
        raise ActionError(f"Nobody called {said} is on the family list.")
    if len(found) > 1:
        raise ActionError(f"More than one person matches {said}: {', '.join(p.legal_name for p in found[:6])}. Ask which one.")
    return found[0]


def _is_console(account) -> bool:
    from ..office import is_console

    return is_console(account)


class AddRelationship(Action):
    code = "add_relationship"
    label = "Add a relationship"
    done = "Relationship added"

    def prepare(self, *, account, family_group, person="", relation="", other="") -> Prepared:
        from django.db.models import Q

        from apps.departments.families import kinship
        from apps.departments.families.models import FamilyRelationship

        key = str(relation or "").strip().lower().replace("-", "_").replace(" ", "_")
        if key not in RELATIONS:
            raise ActionError("Choose how they're related: " + ", ".join(RELATIONS) + ".")
        kind, is_from, word = RELATIONS[key]
        a = find_person(account=account, family_group=family_group, name=person)
        b = find_person(account=account, family_group=family_group, name=other)
        if a.id == b.id:
            raise ActionError("Those are the same person.")
        rows = [("Person", a.display_name), ("Is the", word), ("Of", b.display_name)]
        one, two = (a, b) if is_from else (b, a)
        current = [r for r in FamilyRelationship.objects.filter(
            Q(from_person=a, to_person=b) | Q(from_person=b, to_person=a), family_group=family_group,
            is_archived=False, superseded_by__isnull=True).exclude(verification_status="rejected")]
        for r in current:
            both_ways = kind in kinship.SIBLINGS or kind in kinship.COUPLES
            if r.relationship_type == kind and (both_ways or r.from_person_id == one.id):
                raise ActionError("That relationship is already recorded.")
            if kind in kinship.COUPLES and r.relationship_type in kinship.COUPLES:
                rows.append(("Replaces", r.get_relationship_type_display()))
        return Prepared(title="Add this relationship?", rows=rows, values={
            "from_person_id": str(one.id), "to_person_id": str(two.id), "relationship_type": kind,
            "about": str(a.id), "label": f"{a.display_name}, {word} of {b.display_name}"})

    def fields(self, *, account, family_group, inputs, values) -> list[Field]:
        people = people_options(account=account, family_group=family_group)
        other = next(values[k] for k in ("from_person_id", "to_person_id") if values[k] != values["about"])
        relation = str(inputs.get("relation") or "").strip().lower().replace("-", "_").replace(" ", "_")
        return [Field("person", "Person", values["about"], "choice", people, required=True),
                Field("relation", "Is the", relation, "choice", options((k, word[0].upper() + word[1:]) for k, (_, _, word) in RELATIONS.items()), required=True),
                Field("other", "Of", other, "choice", people, required=True)]

    def run(self, *, account, family_group, values) -> dict:
        from apps.departments.families.services import record_relationship

        record_relationship(account=account, fg=family_group, data={
            k: values[k] for k in ("from_person_id", "to_person_id", "relationship_type")})
        return {"type": "Person", "id": values["about"], "label": values["label"]}
