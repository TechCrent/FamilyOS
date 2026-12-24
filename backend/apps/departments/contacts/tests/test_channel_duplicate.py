"""Adding a number another contact already has asks first."""

import pytest

from apps.departments.contacts.models import ContactChannel

from .test_d04_stage2 import act, cl, fam, new  # noqa: F401  (fixture)


@pytest.mark.django_db
def test_a_number_on_another_contact_is_named_before_it_is_added(fam, family_group):
    esi = cl(fam["esi"], family_group)
    new(esi, ownership_type="family", display_name="Family Doctor", channels=[{"channel_type": "mobile", "value": "024 000 0001"}])
    other = new(esi, ownership_type="family", display_name="Clinic Desk", channels=[])
    r = act(esi, "channel", id=other["id"], channel_type="mobile", value="+233240000001")
    assert r.status_code == 400 and r.json()["error"]["code"] == "possible_duplicate"
    assert "Family Doctor" in r.json()["error"]["message"]
    assert not ContactChannel.objects.filter(record_id=other["id"]).exists()
    assert act(esi, "channel", id=other["id"], channel_type="mobile", value="+233240000001", confirm_duplicate=True).status_code == 200
    # A number no one else has goes straight in.
    assert act(esi, "channel", id=other["id"], channel_type="landline", value="+233 30 222 3333").status_code == 200
