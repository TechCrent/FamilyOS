"""Occupants are the real family members, once each, and only people of this family."""

import pytest

from apps.departments.properties import services as ps
from apps.departments.properties.tests.test_property_stage2 import _client, _family_house, _member, ppl  # noqa: F401
from apps.platform.common.exceptions import ValidationPlatformError


@pytest.mark.django_db
def test_a_family_member_is_linked_once_and_again_after_they_leave(family_group, ppl):  # noqa: F811
    prop = _family_house(ppl, family_group, ownership="individual")
    ps.add_occupancy(account=ppl["kofi"], prop=prop, category="family", starts_on="2026-01-01", occupant_person=ppl["ama"].person)
    with pytest.raises(ValidationPlatformError, match="already"):
        ps.add_occupancy(account=ppl["kofi"], prop=prop, category="family", starts_on="2026-02-01", occupant_person=ppl["ama"].person)
    ps.add_occupancy(account=ppl["kofi"], prop=prop, category="family", starts_on="2026-02-01", occupant_person=ppl["esi"].person)
    o = prop.occupancies.get(occupant_person=ppl["ama"].person)
    ps.end_occupancy(account=ppl["kofi"], occupancy=o, ends_on="2026-03-01")
    ps.add_occupancy(account=ppl["kofi"], prop=prop, category="family", starts_on="2026-04-01", occupant_person=ppl["ama"].person)


@pytest.mark.django_db
def test_someone_from_another_family_cannot_be_an_occupant(family_group, other_family, ppl):  # noqa: F811
    prop = _family_house(ppl, family_group, ownership="individual")
    stranger = _member("stranger", other_family)
    c = _client("kofi", family_group)
    r = c.post(f"/api/v1/properties/{prop.id}/actions/occupancy/",
               {"category": "family", "starts_on": "2026-01-01", "occupant_person_id": str(stranger.person_id)}, format="json")
    assert r.status_code == 400
    assert not prop.occupancies.exists()
    ok = c.post(f"/api/v1/properties/{prop.id}/actions/occupancy/",
                {"category": "family", "starts_on": "2026-01-01", "occupant_person_id": str(ppl["ama"].person_id)}, format="json")
    assert ok.status_code in (200, 201)
    assert prop.occupancies.get().occupant_person_id == ppl["ama"].person_id
