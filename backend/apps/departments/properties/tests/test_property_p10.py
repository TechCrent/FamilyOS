"""Farm records wait for approval; the registration notice is in plain words."""

import pytest

from apps.departments.properties import services as ps
from apps.platform.common.exceptions import ValidationPlatformError
from apps.platform.notifications.models import Notification

from .test_property_stage2 import ppl  # noqa: F401  (fixtures)


@pytest.mark.django_db
def test_farm_units_wait_for_the_registration(family_group, ppl):
    prop = ps.propose_property(account=ppl["kofi"], family_group=family_group, name="Akim Farm", city="Akim", property_type="farm")
    with pytest.raises(ValidationPlatformError, match="approved first"):
        ps.add_farm_unit(account=ppl["admin"], prop=prop, name="North paddock", use="grazing")


@pytest.mark.django_db
def test_the_registrant_is_told_in_plain_words(family_group, ppl):
    prop = ps.propose_property(account=ppl["kofi"], family_group=family_group, name="Akim Farm", city="Akim")
    ps.review_registration(account=ppl["admin"], prop=prop, decision="needs_information", note="The site plan")
    titles = list(Notification.objects.filter(recipient=ppl["kofi"]).values_list("title", flat=True))
    assert "Your registration of Akim Farm needs more information." in titles
    assert not any(prop.public_id in t for t in titles)
