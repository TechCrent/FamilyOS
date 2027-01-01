"""Who reviews, one person one voice, the console never runs a workspace, sent-back registrations."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.businesses import services as bs
from apps.departments.businesses.models import BusinessMember
from apps.departments.properties.tests.test_property_stage1 import PASSWORD, _grant, _member
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount
from apps.platform.notifications.models import Notification


def _console(steward):
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    account = UserAccount.objects.create_user(username="console", password=PASSWORD, person=person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=account, steward=steward.person)
    return account


def _told(account, text):
    return Notification.objects.filter(recipient=account, title__contains=text).count()


@pytest.fixture
def ppl(family_group):
    return {n: _member(n, family_group) for n in ("steward", "kofi", "ama")}


@pytest.mark.django_db
def test_the_console_names_a_family_member_to_run_the_business_and_never_owns_it(family_group, ppl):
    console = _console(ppl["steward"])
    with pytest.raises(ValidationPlatformError, match="Choose the family member"):
        bs.propose_business(account=console, family_group=family_group, name="Hotel Co")
    b = bs.propose_business(account=console, family_group=family_group, name="Hotel Co", run_by_person=ppl["kofi"].person)
    assert BusinessMember.objects.get(business=b, role="owner").account_id == ppl["kofi"].id
    assert not BusinessMember.objects.filter(business=b, account=console).exists()
    assert _told(ppl["kofi"], "You run Hotel Co") == 1
    with pytest.raises(ValidationPlatformError, match="can't work in a business"):
        bs.place_member(actor=ppl["kofi"], business=b, member=console, role="staff")


@pytest.mark.django_db
def test_reviewers_include_the_console_and_skip_ended_roles_one_notice_each(family_group, ppl):
    console = _console(ppl["steward"])
    _grant(ppl["ama"], family_group, bs.PERM_ADMIN)
    from apps.platform.authz.models import RoleAssignment

    RoleAssignment.objects.filter(account=ppl["ama"]).update(valid_until=timezone.now() - datetime.timedelta(days=1))
    _grant(ppl["steward"], family_group, bs.PERM_VERIFY)  # the steward's own phone account also holds a role
    bs.propose_business(account=ppl["kofi"], family_group=family_group, name="Shop")
    assert _told(ppl["ama"], "registration to review") == 0
    assert _told(console, "registration to review") + _told(ppl["steward"], "registration to review") == 1


@pytest.mark.django_db
def test_nobody_decides_their_own_registration_by_switching_accounts(family_group, ppl):
    console = _console(ppl["steward"])
    _grant(ppl["steward"], family_group, bs.PERM_ADMIN)
    b = bs.propose_business(account=console, family_group=family_group, name="Hotel Co", run_by_person=ppl["kofi"].person)
    with pytest.raises(PermissionDeniedError):
        bs.review_registration(account=ppl["steward"], business=b, decision="approve")
    with pytest.raises(PermissionDeniedError):
        bs.review_registration(account=console, business=b, decision="approve")
    # No role holder is left, so another adult may review this one record, can open it, and is told.
    assert _told(ppl["ama"], "registration to review") == 1
    assert "review" in bs.actions_for(ppl["ama"], b)
    bs.review_registration(account=ppl["ama"], business=b, decision="approve")
    with pytest.raises(ValidationPlatformError, match="Already decided"):
        bs.review_registration(account=ppl["ama"], business=b, decision="reject", note="no")


@pytest.mark.django_db
def test_with_no_other_adult_the_console_reviews_and_the_record_says_so(family_group):
    steward = _member("steward", family_group)
    console = _console(steward)
    b = bs.propose_business(account=console, family_group=family_group, name="Hotel Co", run_by_person=steward.person)
    bs.review_registration(account=console, business=b, decision="approve")
    assert "No one else was available" in b.events.get(action="registration_approve").note


@pytest.mark.django_db
def test_a_sent_back_registration_waits_for_the_sender_and_goes_back_to_reviewers(family_group, ppl):
    _grant(ppl["ama"], family_group, bs.PERM_ADMIN)
    b = bs.propose_business(account=ppl["kofi"], family_group=family_group, name="Shop")
    bs.review_registration(account=ppl["ama"], business=b, decision="needs_information", note="Add the number")
    with pytest.raises(ValidationPlatformError, match="waiting for the sender"):
        bs.review_registration(account=ppl["ama"], business=b, decision="approve")
    with pytest.raises(ValidationPlatformError, match="Say what"):
        bs.resubmit(account=ppl["kofi"], business=b, note="")
    before = _told(ppl["ama"], "sent back to review")
    bs.resubmit(account=ppl["kofi"], business=b, note="Number added")
    assert _told(ppl["ama"], "sent back to review") == before + 1
    bs.review_registration(account=ppl["ama"], business=b, decision="approve")


@pytest.mark.django_db
def test_the_console_cannot_verify_its_stewards_own_claim(family_group, ppl):
    console = _console(ppl["steward"])
    b = bs.propose_business(account=ppl["kofi"], family_group=family_group, name="Shop")
    bs.review_registration(account=console, business=b, decision="approve")
    i = bs.add_reported_interest(account=ppl["kofi"], business=b, holder_person=ppl["steward"].person, share_percentage=10)
    with pytest.raises(PermissionDeniedError):
        bs.verify_interest(account=console, interest=i, decision="verified", basis="Certificate")


@pytest.mark.django_db
def test_whoever_runs_a_business_the_console_sent_cannot_approve_it(family_group, ppl):
    console = _console(ppl["steward"])
    _grant(ppl["kofi"], family_group, bs.PERM_VERIFY)
    b = bs.propose_business(account=console, family_group=family_group, name="Hotel Co", run_by_person=ppl["kofi"].person)
    assert "review" not in bs.actions_for(ppl["kofi"], b) and not _told(ppl["kofi"], "to review: Hotel Co")
    with pytest.raises(PermissionDeniedError):
        bs.review_registration(account=ppl["kofi"], business=b, decision="approve")
    assert _told(ppl["ama"], "to review: Hotel Co") == 1  # someone else is asked instead
    bs.review_registration(account=ppl["ama"], business=b, decision="approve")
    assert b.review_status == "approved"
