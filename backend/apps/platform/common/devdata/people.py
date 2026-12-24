"""Relationships (D03) and contacts (D04). Friends are not family members."""

from apps.departments.contacts.models import ContactRecord
from apps.departments.contacts.services import create_contact
from apps.departments.social.models import SocialRelationship
from apps.departments.social.services import create_relationship

from .cast import FRIENDS, PROFESSIONALS


def seed_people(world) -> None:
    family, ada = world.family, world.ada
    for name, category, description in FRIENDS:
        if SocialRelationship.objects.filter(owner_person=ada.person, counterpart_name=name).exists():
            continue
        create_relationship(
            account=ada, fg=family,
            data={
                "scope": "personal",
                "counterpart_name": name,
                "relationship_category": category,
                "description": description + " Synthetic.",
                "counterpart_kind": "person",
            },
        )
    if not SocialRelationship.objects.filter(family_group=family, scope="family", counterpart_name="Accra neighbours (Dev)").exists():
        create_relationship(
            account=ada, fg=family,
            data={
                "scope": "family",
                "counterpart_name": "Accra neighbours (Dev)",
                "relationship_category": "neighbour",
                "description": "Synthetic family-scoped relationship visible to members.",
                "counterpart_kind": "institution",
                "institution_type": "neighbourhood",
                "location": "Accra",
            },
        )

    def add_contact(name, ownership, category, organisation, email, phone):
        if ContactRecord.objects.filter(family_group=family, identity__display_name=name, ownership_type=ownership).exists():
            return
        create_contact(
            account=ada, fg=family,
            data={
                "ownership_type": ownership,
                "display_name": name,
                "categories": [category],
                "organisation_name": organisation,
                "shared_notes": "Synthetic contact for local development.",
                "channels": [
                    {"channel_type": "email", "value": email},
                    {"channel_type": "mobile", "value": phone},
                ],
            },
        )

    for index, (name, category, _description) in enumerate(FRIENDS):
        add_contact(name, "personal", category, "", f"friend{index}@example.local", f"+23320000000{index}")
    for index, (name, category, organisation, email) in enumerate(PROFESSIONALS):
        add_contact(name, "family", category, organisation, email, f"+23330000000{index}")
    add_contact("Accra household line (Dev)", "family", "household", "Accra household (Dev)", "house@example.local", "+233240000001")
