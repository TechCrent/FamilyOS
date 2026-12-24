"""Children's money: under-18s
see no amounts until a parent, guardian or the family manager allows it, per fund or for every fund;
it never lets them manage or approve; it ends when taken back, when its end date passes, or at 18."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.finance import services as fin
from apps.departments.finance.models import ChildMoneyAccess, FinancialAccessGrant
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.request_cache import remembered  # noqa: F401  (cache is per request; tests call fresh)

from .test_finance_phase2 import PASSWORD, _client, _grant_perm, fund, people  # noqa: F401  (fixtures)

G = FinancialAccessGrant.AccessLevel
TODAY = timezone.localdate()


def _child(family_group, username="kojo", age=12):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person, UserAccount

    dob = TODAY.replace(year=TODAY.year - age) - datetime.timedelta(days=30)
    person = Person.objects.create(legal_name=username.title(), date_of_birth=dob)
    account = UserAccount.objects.create_user(username=username, password=PASSWORD, person=person)
    FamilyMembership.objects.create(family_group=family_group, person=person, status=FamilyMembership.MembershipStatus.ACTIVE)
    return account


def _guardian(family_group, parent, child):
    from apps.platform.authz.models import DelegatedAuthority

    return DelegatedAuthority.objects.create(family_group=family_group, represented=child.person, representative=parent.person,
                                             basis=DelegatedAuthority.Basis.PARENTAL_AUTHORITY, status=DelegatedAuthority.Status.APPROVED,
                                             granted_by=parent)


def _fresh(account, entity):
    from apps.platform.common import request_cache

    getattr(request_cache, "clear", lambda: None)()
    return fin._access_of(account, entity)


@pytest.fixture
def setup(family_group, fund, people):
    entity, _bank = fund
    ama, kofi = people["ama"], people["kofi"]
    kojo = _child(family_group)
    _guardian(family_group, kofi, kojo)
    fin.grant_access(account=ama, entity=entity, grantee=kojo, level=G.MEMBER)
    second = fin.create_financial_entity(account=ama, family_group=family_group, name="Second fund", entity_type="family_fund")
    fin.grant_access(account=ama, entity=second, grantee=kojo, level=G.MEMBER)
    return entity, second, kojo


@pytest.mark.django_db
def test_a_parent_lets_a_child_see_one_funds_amounts_and_nothing_more(family_group, people, setup):
    entity, second, kojo = setup
    kofi, esi = people["kofi"], people["esi"]
    assert _fresh(kojo, entity).minor and _fresh(kojo, second).minor
    # Someone who isn't the child's parent or guardian (or the family manager) can't allow it.
    with pytest.raises(PermissionDeniedError):
        fin.grant_child_money(actor=esi, family_group=family_group, child=kojo.person, entity=entity, reason="x")
    with pytest.raises(ValidationPlatformError):
        fin.grant_child_money(actor=kofi, family_group=family_group, child=kojo.person, entity=entity, reason="")
    fin.grant_child_money(actor=kofi, family_group=family_group, child=kojo.person, entity=entity, reason="He's learning to budget")
    a = _fresh(kojo, entity)
    assert not a.minor and not a.manage and not a.approve and not a.keeper  # amounts, never the money itself
    assert _fresh(kojo, second).minor  # only that fund
    # The child sees amounts through the API now, in that fund.
    kc = _client("kojo", family_group)
    book = kc.get(f"/api/v1/finance/entities/{entity.id}/").json()
    assert book["access"]["minor"] is False


@pytest.mark.django_db
def test_all_funds_ending_and_taking_back(family_group, people, setup):
    entity, second, kojo = setup
    kofi = people["kofi"]
    grant = fin.grant_child_money(actor=kofi, family_group=family_group, child=kojo.person, reason="Every fund, for a term")
    assert not _fresh(kojo, entity).minor and not _fresh(kojo, second).minor
    fin.end_child_money(actor=kofi, grant=grant, reason="Term over")
    assert _fresh(kojo, entity).minor and _fresh(kojo, second).minor
    # A grant whose end date has passed counts for nothing.
    g2 = fin.grant_child_money(actor=kofi, family_group=family_group, child=kojo.person, entity=entity, reason="Short",
                               ends_on=str(TODAY))
    ChildMoneyAccess.objects.filter(id=g2.id).update(ends_on=TODAY - datetime.timedelta(days=1))
    assert _fresh(kojo, entity).minor


@pytest.mark.django_db
def test_the_family_manager_can_allow_it_and_the_api_lists_children(family_group, people, setup):
    entity, _second, kojo = setup
    ama = people["ama"]
    from apps.surfaces import console

    original = console.manages_family
    console.manages_family = lambda account, fg: account.id == ama.id  # the console's family manager, for this test
    try:
        ac = _client("ama", family_group)
        rows = ac.get("/api/v1/finance/children/").json()
        assert [r["child"]["name"] for r in rows] == ["Kojo"]
        r = ac.post(f"/api/v1/finance/children/{kojo.person.id}/access/", {"fund_id": str(entity.id), "reason": "Treasurer's call"},
                    format="json")
        assert r.status_code == 201, r.content
        fund_row = next(f for f in r.json()["funds"] if f["id"] == str(entity.id))
        assert fund_row["sees_amounts"] is True and fund_row["grant_id"]
        r = ac.delete(f"/api/v1/finance/children/access/{fund_row['grant_id']}/?reason=Changed%20my%20mind")
        assert r.status_code == 200 and not next(f for f in r.json()["funds"] if f["id"] == str(entity.id))["sees_amounts"]
    finally:
        console.manages_family = original
    # Someone with no say over the child gets nothing.
    assert _client("esi", family_group).get(f"/api/v1/finance/children/{kojo.person.id}/access/").status_code in (403, 404)


@pytest.mark.django_db
def test_grants_close_at_18(family_group, people, setup):
    entity, _second, kojo = setup
    fin.grant_child_money(actor=people["kofi"], family_group=family_group, child=kojo.person, entity=entity, reason="Ok")
    eighteenth = kojo.person.date_of_birth.replace(year=kojo.person.date_of_birth.year + 18)
    assert fin.end_child_money_at_18(today=eighteenth) == 1
    assert ChildMoneyAccess.objects.get(child=kojo.person).end_reason == "Restrictions ended at 18."
