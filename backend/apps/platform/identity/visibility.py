"""D02 person visibility: a person is visible to members of a family group
they belong to. Combine with d02.members.view where the surface requires it
(search entries already carry that permission)."""

from apps.platform.authz.record_visibility import register, valid_uuids
from apps.departments.families.models import FamilyMembership


@register("Person")
def visible_people(*, account, family_group, object_ids):
    return (
        FamilyMembership.objects.filter(
            family_group=family_group,
            person_id__in=valid_uuids(object_ids),
            is_archived=False,
        )
        .values_list("person_id", flat=True)
        .distinct()
    )
