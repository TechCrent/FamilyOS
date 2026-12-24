"""Family and Circle notifications (console modes), the read and unread filters, and "mark all read"."""

import pytest
from rest_framework.test import APIClient

from apps.platform.identity.models import UserAccount
from apps.platform.notifications.models import Notification
from apps.platform.notifications.services import create_notification


@pytest.mark.django_db
def test_app_filter_read_filter_and_mark_all_read(account):
    create_notification(recipient=account, department="D09", title="A family task")
    create_notification(recipient=account, department="D13", title="Kofi's new phone", app="circle", tag="security")
    create_notification(recipient=account, department="D13", title="Answer me", requires_acknowledgement=True)
    c = APIClient(SERVER_NAME="localhost")
    c.force_authenticate(account)

    def titles(q):
        return sorted(r["title"] for r in c.get(f"/api/v1/notifications/{q}").json())

    assert titles("?app=circle") == ["Kofi's new phone"]
    assert titles("?app=family") == ["A family task", "Answer me"]
    assert len(titles("")) == 3
    # Mark all read within Circle only: the family ones stay unread.
    r = c.post("/api/v1/notifications/read-all/", {"app": "circle"}, format="json")
    assert r.json() == {"marked": 1, "need_acknowledging": 0}
    assert titles("?read=true") == ["Kofi's new phone"]
    # Everything: ones that need acknowledging stay waiting.
    r = c.post("/api/v1/notifications/read-all/", {}, format="json")
    assert r.json() == {"marked": 1, "need_acknowledging": 1}
    assert titles("?read=false") == ["Answer me"]
    assert titles("?unread=true") == ["Answer me"]


@pytest.mark.django_db
def test_notices_to_circle_accounts_are_circle(account):
    import datetime

    from apps.platform.identity.models import Person

    kofi = Person.objects.create(legal_name="Kofi Mensah", date_of_birth=datetime.date(1988, 4, 2))
    guest = UserAccount.objects.create_user(username="kofi.m", password="CorrectHorseBattery1!", person=kofi, realm="outside")
    n = create_notification(recipient=guest, department="D13", title="Your phone was approved")
    assert n.app == Notification.App.CIRCLE
    assert create_notification(recipient=account, department="D09", title="x").app == Notification.App.FAMILY
