"""Merging two records of one person: private things follow quietly, and nobody merges their own record."""

from decimal import Decimal

import pytest
from django.utils import timezone

from apps.departments.families import services
from apps.departments.families.models_stage2 import IdentityMerge
from apps.departments.finance.models_debts import CostSplit, PersonDebt
from apps.departments.households.models import DietaryNote, Household
from apps.platform.authz.tests.test_private_access import _console
from apps.platform.common.exceptions import PermissionDeniedError
from apps.platform.identity.models import Person

from .test_d02_stage2 import fam  # noqa: F401  (fixture)

pytestmark = pytest.mark.django_db


@pytest.fixture
def twice():
    return Person.objects.create(legal_name="Kwesi Mensah"), Person.objects.create(legal_name="Kwesi  Mensah")


def _debt(family_group, **sides):
    return PersonDebt.objects.create(family_group=family_group, amount=Decimal("5"), currency="USD", reason="Lunch", happened_on=timezone.localdate(), **sides)


def _merge(family_group, keep, duplicate, by):
    return IdentityMerge.objects.create(family_group=family_group, keep=keep, duplicate=duplicate, reason="The same person", proposed_by=by)


def test_debts_shared_costs_and_diet_notes_follow_and_are_never_mentioned(fam, family_group, twice):  # noqa: F811
    keep, dup = twice
    yaw = fam["yaw"].person
    lent, owed = _debt(family_group, lender=dup, borrower=yaw), _debt(family_group, lender=yaw, borrower=dup)
    between = _debt(family_group, lender=dup, borrower=keep)
    split = CostSplit.objects.create(family_group=family_group, paid_by=dup, total=Decimal("9"), currency="USD", reason="Taxi",
                                     happened_on=timezone.localdate())
    home = Household.objects.create(family_group=family_group, name="Home", created_by=fam["ada"])
    note = DietaryNote.objects.create(household=home, person=dup, kind="allergy", text="Peanuts")
    assert services.outside_references(dup) == []
    services.decide_merge(account=fam["ben"], fg=family_group, merge=_merge(family_group, keep, dup, fam["ada"]), approve=True)
    for row in (lent, owed, between, split, note):
        row.refresh_from_db()
    assert lent.lender_id == owed.borrower_id == split.paid_by_id == note.person_id == keep.id
    assert (between.lender_id, between.borrower_id) == (dup.id, keep.id), "nobody owes themselves"


def test_nobody_merges_their_own_record_not_even_from_the_console(fam, family_group, twice):  # noqa: F811
    ben, other = fam["ben"], twice[0]
    for account in (ben, _console(ben.person)):
        with pytest.raises(PermissionDeniedError, match="your own record"):
            services.decide_merge(account=account, fg=family_group, merge=_merge(family_group, ben.person, other, fam["ada"]), approve=True)
        with pytest.raises(PermissionDeniedError, match="your own record"):
            services.propose_merge(account=account, fg=family_group, keep=ben.person, duplicate=other, reason="The same person twice")
