"""FamilyAI registers its own phone for notices; only a FamilyAI session may."""

from types import SimpleNamespace

import pytest
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.platform.assistant.push import PushView
from apps.platform.assistant.tests.test_actions import people  # noqa: F401  (fixture)
from apps.platform.notifications.models import ContactMethod

pytestmark = pytest.mark.django_db

TOKEN = "ExponentPushToken[abcdefghijklmnopqrstuv]"


def _call(method, account, surface, body=None):
    request = getattr(APIRequestFactory(), method)("/api/v1/assistant/push/", body or {}, format="json")
    # The surface permissions read the session the sign-in middleware attaches.
    request.auth_session = SimpleNamespace(surface=surface, is_locked=False, parent_id="x")
    force_authenticate(request, user=account)
    return PushView.as_view()(request)


def test_familyai_registers_its_own_phone(family_group, people):  # noqa: F811
    ama = people["ama"]
    res = _call("post", ama, "familyai", {"token": TOKEN, "label": "Ama's phone"})
    assert res.status_code == 201
    contact = ContactMethod.objects.get(account=ama, address=TOKEN)
    assert contact.app == "familyai" and contact.is_active


def test_a_bad_token_is_refused(family_group, people):  # noqa: F811
    ama = people["ama"]
    assert _call("post", ama, "familyai", {"token": "nope"}).status_code == 400


def test_only_a_familyai_session_may(family_group, people):  # noqa: F811
    ama = people["ama"]
    assert _call("post", ama, "family", {"token": TOKEN}).status_code == 403
    assert not ContactMethod.objects.filter(address=TOKEN).exists()


def test_only_familyais_own_notice_says_which_chat():
    from apps.platform.notifications.contacts import _push_data

    def notice(kind):
        return SimpleNamespace(id="n1", source_object_type=kind, metadata={"conversation": "c1"})

    assert _push_data(notice("AssistantJob"), SimpleNamespace(app="familyai"))["conversation"] == "c1"
    assert "conversation" not in _push_data(notice("AssistantJob"), SimpleNamespace(app="main"))
    assert "conversation" not in _push_data(notice("ChatMessage"), SimpleNamespace(app="familyai"))


def test_switching_off_stops_only_familyai_notices(family_group, people):  # noqa: F811
    ama = people["ama"]
    _call("post", ama, "familyai", {"token": TOKEN})
    assert _call("delete", ama, "familyai", {"token": TOKEN}).status_code == 204
    assert not ContactMethod.objects.get(address=TOKEN).is_active
