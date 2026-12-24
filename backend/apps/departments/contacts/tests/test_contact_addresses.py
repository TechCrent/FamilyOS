"""Audit batch P9: addresses can be verified, changed and marked outdated, like numbers."""

import pytest

from apps.departments.contacts.models import ContactAddress

from .test_d04_stage2 import act, cl, fam, new  # noqa: F401  (fixture)


@pytest.mark.django_db
def test_an_editor_verifies_changes_and_retires_an_address(fam, family_group):
    esi, ada = cl(fam["esi"], family_group), cl(fam["ada"], family_group)
    law = new(esi, ownership_type="family", display_name="Family Lawyer", channels=[{"channel_type": "landline", "value": "+233 30 111 1111"}])
    assert act(esi, "address", id=law["id"], category="office", line1="12 High Street", city="Accra").status_code == 200
    a = ContactAddress.objects.get(line1="12 High Street")
    assert act(ada, "address-decide", address_id=str(a.id), decision="verify").status_code == 403  # not an editor
    assert act(esi, "address-decide", address_id=str(a.id), decision="verify").status_code == 200
    a.refresh_from_db()
    assert a.verification_status == "verified"
    # A change is a new address that replaces the old one.
    assert act(esi, "address", id=law["id"], category="office", line1="3 New Road", city="Accra", replaces_id=str(a.id)).status_code == 200
    a.refresh_from_db()
    assert a.status == "historical"
    b = ContactAddress.objects.get(line1="3 New Road")
    assert act(esi, "address-decide", address_id=str(b.id), decision="outdated", reason="").status_code == 400
    assert act(esi, "address-decide", address_id=str(b.id), decision="outdated", reason="They moved out").status_code == 200
    b.refresh_from_db()
    assert b.status == "outdated"
    assert act(esi, "address-decide", address_id=str(b.id), decision="verify").status_code == 400  # no longer current
