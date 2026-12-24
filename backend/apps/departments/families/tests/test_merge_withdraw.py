"""Audit batch P9: the proposer can withdraw a merge nobody has decided."""

import pytest

from apps.departments.families.models_stage2 import IdentityMerge
from apps.platform.identity.models import Person

from .test_d02_stage2 import act, client_for, fam, submit  # noqa: F401  (fixture)


@pytest.mark.django_db
def test_the_proposer_withdraws_a_merge_and_nobody_else_can(fam, family_group):
    ada, ben = client_for(fam["ada"], family_group), client_for(fam["ben"], family_group)
    a = submit(ada, "Kwesi Mensah", date_of_birth="1950-01-01")["person_id"]
    b = submit(ada, "Kwesi Mensah", confirm_duplicate=True)["person_id"]
    pa, pb = Person.objects.get(id=a), Person.objects.get(id=b)
    assert act(ada, "merge-propose", keep=pa.public_id, duplicate=pb.public_id, reason="Same grandfather twice").status_code == 200
    mid = str(IdentityMerge.objects.get().id)
    assert act(ben, "merge-withdraw", id=mid).status_code == 403
    assert act(ada, "merge-withdraw", id=mid).status_code == 200
    m = IdentityMerge.objects.get()
    assert m.status == "rejected" and "Withdrawn" in m.decision_note
    assert act(ben, "merge-decide", id=mid, approve=True).status_code == 400  # already closed
