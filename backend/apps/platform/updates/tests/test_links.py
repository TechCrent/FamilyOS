"""The download link people send each other: short, can't be guessed, ends after 30 days."""
import datetime
from unittest import mock

import pytest
from django.core import signing
from rest_framework.test import APIClient

from apps.departments.ops.logging import redact
from apps.platform.updates import links


def test_it_is_short_and_works_until_it_ends():
    token = links.make()
    assert len(token) < 32 and links.works(token)
    later = links.time.time() + links.LASTS.total_seconds() + 3601
    with mock.patch.object(links.time, "time", return_value=later):
        assert not links.works(token)


def test_a_changed_or_made_up_link_does_not_work():
    hours, seal = links.make().split("-")
    newer = f"{int(hours, 16) + 1:x}"
    for bad in (f"{newer}-{seal}", f"{hours}-{'0' * links.SEAL}", f"{hours}-", hours, "", "x" * 40, f"{hours}-{seal}0"):
        assert not links.works(bad)


def test_links_already_sent_still_work():
    assert links.works(signing.dumps("apps", salt=links._SALT))


@pytest.mark.django_db
def test_the_short_address_opens_the_page_and_stays_out_of_the_log():
    token = links.make()
    client = APIClient()
    assert client.get(f"/get/{token}").status_code == 200
    assert client.get("/get/nonsense").status_code == 404
    assert token not in redact(f"GET /get/{token} 200") and token not in redact(f"GET /api/v1/apps/get/{token}/family/ 200")
    assert datetime.timedelta(days=30) == links.LASTS
