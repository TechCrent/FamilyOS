"""People, branches, parent links and life events for the dev family."""

import datetime

from apps.departments.families.models import FamilyBranch, FamilyGroup, FamilyLifeEvent, FamilyMembership, FamilyRelationship
from apps.departments.families.services import (
    _index_member,
    dispute,
    record_life_event,
    record_relationship,
    submit_person,
    verify,
)
from apps.platform.identity.models import Person

from .access import ensure_account, grant_dev_role
from .cast import (
    ACCOUNTS,
    ADOPTIVE,
    EXTENDED,
    FAMILY_SLUG,
    HALF,
    PARENTS,
    PEOPLE,
    RENAMED,
    SIBLINGS,
    SPOUSES,
)


def _spec(row):
    key, legal, preferred, born, died, gender, town, branch = row
    return {
        "key": key,
        "legal_name": legal,
        "preferred_name": preferred,
        "date_of_birth": born,
        "date_of_death": died,
        "is_deceased": died is not None,
        "gender": gender,
        "place_of_birth": town,
        "residence_town": town,
        "branch": branch,
        "occupation": "Family member (Dev)" if died is None else "",
        "biography": "Synthetic development record. Not a real person.",
    }


SYNCED = ("legal_name", "preferred_name", "date_of_birth", "date_of_death", "is_deceased", "gender", "place_of_birth")


def _find(legal_name):
    """The seeded person under this legal name, or under the name an earlier cast gave them."""
    person = Person.objects.filter(legal_name=legal_name).first()
    if person is None:
        old = [o for o, new in RENAMED.items() if new == legal_name]
        person = Person.objects.filter(legal_name__in=old).first()
    return person


def _sync(person, spec):
    """Bring an already-seeded person in line with the cast, so re-seeding applies cast edits."""
    changed = [f for f in SYNCED if getattr(person, f) != spec[f]]
    for f in changed:
        setattr(person, f, spec[f])
    if changed:
        person.save(update_fields=[*changed, "updated_at"])
    return person


def _ensure_person(ada_account, family, branches, spec):
    person = _find(spec["legal_name"])
    membership = None
    if person is not None:
        membership = FamilyMembership.objects.filter(
            family_group=family, person=person, is_archived=False
        ).exclude(status=FamilyMembership.MembershipStatus.ARCHIVED).first()
    if membership is not None:
        _sync(person, spec)
        _index_member(membership)  # search shows the current name
        return person
    data = {
        "legal_name": spec["legal_name"],
        "preferred_name": spec["preferred_name"],
        "date_of_birth": spec["date_of_birth"],
        "date_of_death": spec["date_of_death"],
        "is_deceased": spec["is_deceased"],
        "gender": spec["gender"],
        "place_of_birth": spec["place_of_birth"],
        "occupation": spec["occupation"],
        "biography": spec["biography"],
        "branch_id": branches[spec["branch"]].id,
        "confirm_duplicate": True,
    }
    membership = submit_person(account=ada_account, fg=family, data=data)
    if spec["is_deceased"]:
        # Synthetic ancestors: the seed records their deaths itself. Real additions wait for a second person.
        from apps.departments.families.models import FamilyLifeEvent

        membership.status = FamilyMembership.MembershipStatus.DECEASED
        membership.save(update_fields=["status", "updated_at"])
        person = membership.person
        FamilyLifeEvent.objects.get_or_create(family_group=family, person=person, event_type="death", defaults={
            "title": f"Death of {person.display_name}", "occurred_on": person.date_of_death, "recorded_by": ada_account})
        _index_member(membership)
    return membership.person


def _link(ada, family, people, rel_type, a, b, **extra):
    left, right = people[a], people[b]
    pair = FamilyRelationship.objects.filter(
        family_group=family,
        relationship_type=rel_type,
        is_archived=False,
        superseded_by__isnull=True,
        from_person__in=(left, right),
        to_person__in=(left, right),
    )
    if pair.exists():
        return pair.first()
    return record_relationship(
        account=ada,
        fg=family,
        data={
            "from_person_id": left.id,
            "to_person_id": right.id,
            "relationship_type": rel_type,
            "source_notes": "Synthetic family record for local development.",
            **extra,
        },
    )


def seed_family(world) -> None:
    family, _ = FamilyGroup.objects.get_or_create(
        slug=FAMILY_SLUG,
        defaults={
            "name": "Sample Family (Dev)",
            "description": "Synthetic development family. Not real people.",
        },
    )
    world.family = family
    world.branches = {}
    for key, name in (("accra", "Accra"), ("kumasi", "Kumasi")):
        branch, _ = FamilyBranch.objects.get_or_create(family_group=family, name=name)
        world.branches[key] = branch

    specs = {row[0]: _spec(row) for row in PEOPLE}
    ada_spec = specs["ada"]
    ada_person = _find(ada_spec["legal_name"])
    if ada_person is not None:
        _sync(ada_person, ada_spec)
    ada_person, _ = Person.objects.get_or_create(
        legal_name=ada_spec["legal_name"],
        defaults={
            "preferred_name": ada_spec["preferred_name"],
            "date_of_birth": ada_spec["date_of_birth"],
            "gender": ada_spec["gender"],
            "place_of_birth": ada_spec["place_of_birth"],
            "residence_town": ada_spec["residence_town"],
            "occupation": "Product designer (Dev)",
            "biography": ada_spec["biography"],
        },
    )
    username, email = ACCOUNTS["ada"]
    ada = ensure_account(ada_person, username, email)
    membership, _ = FamilyMembership.objects.get_or_create(
        family_group=family,
        person=ada_person,
        defaults={
            "status": FamilyMembership.MembershipStatus.ACTIVE,
            "branch": world.branches["accra"],
            "joined_on": datetime.date(2010, 1, 1),
        },
    )
    _index_member(membership)
    grant_dev_role(family, ada)

    people = {"ada": ada_person}
    for key, spec in specs.items():
        if key == "ada":
            continue
        people[key] = _ensure_person(ada, family, world.branches, spec)
    world.people = people

    kwame_person = people["kwame"]
    username, email = ACCOUNTS["kwame"]
    kwame = ensure_account(kwame_person, username, email)
    grant_dev_role(family, kwame)
    world.ada = ada
    world.kwame = kwame

    for parent, child in PARENTS:
        _link(ada, family, people, "biological_parent", parent, child)
    for parent, child in ADOPTIVE:
        _link(ada, family, people, "adoptive_parent", parent, child)
    for a, b, start, end in SPOUSES:
        kind = "former_spouse" if end else "spouse"
        _link(ada, family, people, kind, a, b, start_date=start, end_date=end)
    for a, b in SIBLINGS:
        _link(ada, family, people, "sibling", a, b)
    for a, b in HALF:
        _link(ada, family, people, "half_sibling", a, b)
    extended = []
    for a, b in EXTENDED:
        extended.append(_link(ada, family, people, "extended", a, b))

    disputed = extended[-1]
    if disputed.verification_status != "disputed":
        dispute(
            account=kwame,
            fg=family,
            subject_type="relationship",
            obj=disputed,
            reason="Synthetic dispute so the review queue has one open question.",
        )
    verified = FamilyRelationship.objects.filter(
        family_group=family,
        from_person=people["kojo"],
        to_person=people["yaw"],
        relationship_type="biological_parent",
    ).first()
    if verified is not None and verified.verification_status not in ("verified", "disputed"):
        verify(account=kwame, fg=family, subject_type="relationship", obj=verified, decision="verify",
               note="Checked against the synthetic family record.")

    for spec in specs.values():
        person = people[spec["key"]]
        title = f"Birth of {person.display_name}"
        births = FamilyLifeEvent.objects.filter(family_group=family, person=person, event_type="birth")
        births.exclude(title=title).update(title=title)
        if not births.exists():
            record_life_event(
                account=ada,
                fg=family,
                data={
                    "event_type": "birth",
                    "title": title,
                    "person_id": person.id,
                    "occurred_on": spec["date_of_birth"],
                    "location": spec["place_of_birth"],
                    "privacy": "family",
                    "description": "Synthetic birth record.",
                },
            )
    for a, b, start, end in SPOUSES:
        if end:
            continue
        title = f"Marriage of {people[a].display_name} and {people[b].display_name}"
        marriages = FamilyLifeEvent.objects.filter(family_group=family, person=people[a], event_type="marriage", occurred_on=start)
        if marriages.exists():
            marriages.exclude(title=title).update(title=title)
            continue
        record_life_event(
            account=ada,
            fg=family,
            data={
                "event_type": "marriage",
                "title": title,
                "person_id": people[a].id,
                "people_ids": [people[b].id],
                "occurred_on": start,
                "location": "Accra",
                "privacy": "family",
                "description": "Synthetic marriage record.",
            },
        )
    for key, year, town in (("abena", datetime.date(1960, 1, 1), "Kumasi"), ("ada", datetime.date(2012, 9, 1), "Accra")):
        title = f"Moved to {town}: {people[key].display_name}"
        moves = FamilyLifeEvent.objects.filter(family_group=family, person=people[key], event_type="relocation", location=town)
        if moves.exists():
            moves.exclude(title=title).update(title=title)
            continue
        record_life_event(
            account=ada,
            fg=family,
            data={
                "event_type": "relocation",
                "title": title,
                "person_id": people[key].id,
                "occurred_on": year,
                "location": town,
                "privacy": "family",
                "description": "Synthetic relocation.",
            },
        )
