"""An approved private-access request opens the chosen records on their own pages, and nothing else."""

import pytest
from rest_framework.test import APIClient

from apps.departments.finance import services as fin
from apps.departments.finance.models import FinancialEntity
from apps.departments.properties.models import Property
from apps.departments.properties import services as props
from apps.departments.tasks.services import create_task
from apps.departments.welfare import services as welfare
from apps.departments.welfare.models import WelfareCase, WelfareCategory
from apps.platform.authz import private_access
from apps.platform.common.exceptions import PermissionDeniedError

from .test_private_access import _console, _member

pytestmark = pytest.mark.django_db


def _book(family_group, person, name):
    return FinancialEntity.objects.create(family_group=family_group, entity_type="person", name=name, owner_person=person,
                                          primary_currency="GHS", status="active")


def _grant(console, family_group, subject, kind, decision="view", chosen=None):
    row = private_access.create_request(actor=console, family_group=family_group, subject=subject.person, resource_type=kind,
                                        resource_id="", reason="Need to check something", access_level="view")
    private_access.decide_consent(row=row, actor=subject, decision=decision, chosen=chosen)
    return row


@pytest.fixture
def people(account, membership, family_group):
    console = _console(_member(family_group, "kojo", "Kojo Steward").person)
    return console, account, _member(family_group, "esi", "Esi Other")


def test_a_finance_approval_opens_only_the_members_own_books(people, family_group):
    console, me, other = people
    mine, theirs = _book(family_group, me.person, "Mine"), _book(family_group, other.person, "Hers")
    _grant(console, family_group, me, "FinancialEntity")
    assert fin.access_of(console, mine).view and fin.access_of(console, mine).via_emergency
    assert not fin.access_of(console, theirs).summary
    assert [e.id for e in fin.visible_entities(account=console, family_group=family_group)] == [mine.id]


def test_share_some_opens_only_the_ticked_book(people, family_group):
    console, me, _ = people
    a, b = _book(family_group, me.person, "A"), _book(family_group, me.person, "B")
    _grant(console, family_group, me, "FinancialEntity", "some", [str(a.id)])
    assert fin.access_of(console, a).view
    assert not fin.access_of(console, b).summary


def test_a_book_made_after_the_approval_stays_closed(people, family_group):
    console, me, _ = people
    _book(family_group, me.person, "Before")
    _grant(console, family_group, me, "FinancialEntity")
    assert not fin.access_of(console, _book(family_group, me.person, "After")).summary


def test_a_welfare_approval_opens_only_the_members_own_cases(people, family_group):
    console, me, other = people
    cat = WelfareCategory.objects.create(family_group=family_group, code="t", name="T")
    cases = [WelfareCase.objects.create(family_group=family_group, reference=f"W-{a.username}", category=cat, beneficiary_type="person",
                                        beneficiary_person=a.person, summary="x", reported_by=a, status="submitted") for a in (me, other)]
    ctx = welfare.Ctx(console, family_group)
    before = welfare.access(ctx, cases[1]).level
    _grant(console, family_group, me, "WelfareCase")
    assert welfare.access(ctx, cases[0]).level == "full"
    assert welfare.access(ctx, cases[1]).level == before != "full"


def _client(acct, family_group):
    from apps.platform.authn.models import AuthSession  # noqa: F401  (sign-in is not what is tested here)

    c = APIClient()
    c.force_authenticate(user=acct)
    return c


def test_an_approved_task_and_property_open_to_look_at_only(people, family_group):
    from apps.departments.tasks import services as tasks

    console, me, _ = people
    task = create_task(account=me, family_group=family_group, title="Plot papers")
    prop = Property.objects.create(family_group=family_group, name="My plot", property_type="land", ownership="individual",
                                   owner_person=me.person, proposed_by=me, review_status="approved", status="active")
    for kind in ("Task", "Property"):
        _grant(console, family_group, me, kind)
    assert tasks.read_task(account=console, task_id=task.id, family_group=family_group).id == task.id
    assert props.read_property(account=console, family_group=family_group, property_id=prop.id)[1] == {"basic", "view"}
    # Looking is all it allows: everything that changes something still loads the record the strict way.
    with pytest.raises(PermissionDeniedError):
        tasks.get_task(account=console, task_id=task.id, family_group=family_group)
    with pytest.raises(PermissionDeniedError):
        props.get_property(account=console, family_group=family_group, property_id=prop.id)


def test_who_can_act_includes_the_console_and_never_the_same_person_twice(people, family_group):
    from apps.platform.authz.audience import accounts_with_permission
    from apps.platform.identity.models import UserAccount

    console, me, _ = people
    kojo = UserAccount.objects.get(username="kojo")
    assert accounts_with_permission(family_group, "d06.business.verify", exclude=[me]) == [console]
    assert accounts_with_permission(family_group, "d06.business.verify", exclude=[kojo]) == [], "the console is Kojo's own"
