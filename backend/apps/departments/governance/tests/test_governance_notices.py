"""Removing someone from a body or office tells them why."""

import pytest

from apps.departments.governance import services as gov
from apps.platform.notifications.models import Notification

from .test_governance import _chair, _council, admin, kofi  # noqa: F401  (fixtures)


def _told(person, words):
    return Notification.objects.filter(recipient=person.account, title__icontains=words).exists()


@pytest.mark.django_db
def test_ending_a_membership_suspending_and_dissolving_each_tell_the_person(family_group, admin, kofi):
    council = _council(admin, family_group)
    m = gov.add_body_member(account=admin, body=council, person=kofi.person, role="voting_member")
    gov.end_body_membership(account=admin, membership=m, reason="Term served")
    assert _told(kofi.person, "Term served")

    office = _chair(admin, family_group)
    a = gov.appoint(account=admin, office=office, person=kofi.person, basis="Elected")
    gov.set_suspended(account=admin, appointment=a, suspended=True, reason="Inquiry pending")
    assert _told(kofi.person, "suspended: Inquiry pending")
    gov.set_suspended(account=admin, appointment=a, suspended=False, reason="Cleared")
    gov.end_appointment(account=admin, appointment=a, how="removed", reason="Resolution 9")
    assert _told(kofi.person, "removed as Chairperson: Resolution 9")

    other = _council(admin, family_group, name="Elders")
    gov.add_body_member(account=admin, body=other, person=kofi.person, role="voting_member")
    gov.dissolve_body(account=admin, body=other, reason="Merged into the council")
    assert _told(kofi.person, "Merged into the council")


@pytest.mark.django_db
def test_an_unknown_ending_is_explained_in_words(family_group, admin, kofi):
    from apps.platform.common.exceptions import ValidationPlatformError

    a = gov.appoint(account=admin, office=_chair(admin, family_group), person=kofi.person, basis="Elected")
    with pytest.raises(ValidationPlatformError, match="Say how it ends"):
        gov.end_appointment(account=admin, appointment=a, how="", reason="x")
