"""The person's own time zone, told by their phone, used for quiet hours, reminders and what they say to FamilyAI."""
import pytest
from rest_framework.test import APIClient

from apps.platform.assistant import proactive, zone
from apps.platform.common.exceptions import ValidationPlatformError
from apps.platform.notifications.services import get_or_create_preferences, save_zone

pytestmark = pytest.mark.django_db


def test_a_saved_zone_is_what_the_assistant_uses(account):
    save_zone(account=account, zone="Pacific/Auckland")
    assert get_or_create_preferences(account=account).timezone == "Pacific/Auckland"
    assert zone.zone_of(account).key == "Pacific/Auckland"


@pytest.mark.parametrize("bad", ["", None, "Not/AZone", "../../etc/passwd", "/etc/localtime", 5, ["UTC"], "x" * 200])
def test_a_made_up_zone_is_refused_and_changes_nothing(account, bad):
    save_zone(account=account, zone="Europe/London")
    with pytest.raises(ValidationPlatformError):
        save_zone(account=account, zone=bad)
    assert get_or_create_preferences(account=account).timezone == "Europe/London"


def test_telling_only_the_zone_works_with_the_assistant_off(account, family_group):
    proactive.update_settings(account=account, family_group=family_group, data={"timezone": "Asia/Tokyo"})
    assert zone.zone_of(account).key == "Asia/Tokyo"


def test_the_family_app_saves_it_and_keeps_the_other_choices(account):
    prefs = get_or_create_preferences(account=account)
    prefs.digest_enabled = True
    prefs.save()
    client = APIClient()
    client.force_authenticate(account)
    ok = client.patch("/api/v1/notifications/preferences/", {"timezone": "America/New_York"}, format="json")
    bad = client.patch("/api/v1/notifications/preferences/", {"timezone": "Nowhere"}, format="json")
    assert (ok.status_code, bad.status_code) == (200, 400)
    prefs.refresh_from_db()
    assert prefs.timezone == "America/New_York" and prefs.digest_enabled
