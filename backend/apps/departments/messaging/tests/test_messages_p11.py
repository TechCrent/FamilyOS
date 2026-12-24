"""The member list says who may post (console member controls), and the
live check returns a message changed by a reaction or an edit (Circle's incremental fetch)."""

import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.departments.messaging import services as ms
from apps.departments.messaging.models import ConversationMember

from .test_messaging_phase2 import _client, _m, _post, people  # noqa: F401  (fixtures)


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.mark.django_db
def test_the_member_list_says_who_may_post(people, family_group):
    conv = ms.create_group(account=people["ama"], family_group=family_group, title="Planning", members=[people["kofi"]])
    ConversationMember.objects.filter(conversation=conv, account=people["kofi"]).update(can_post=False)
    rows = {r["username"]: r["can_post"] for r in _client("ama", family_group).get(f"/api/v1/messages/conversations/{conv.id}/members/").json()}
    assert rows == {"ama": True, "kofi": False}


@pytest.mark.django_db
def test_the_live_check_brings_only_what_changed(people, family_group):
    conv = ms.create_group(account=people["ama"], family_group=family_group, title="Planning", members=[people["kofi"]])
    old = _post(conv, people["ama"], "Before")
    kofi = _client("kofi", family_group)
    base = f"/api/v1/messages/conversations/{conv.id}"
    clock = kofi.get(f"{base}/live/").json()
    assert clock["messages"] == [] and clock["now"]
    after = clock["now"] if isinstance(clock["now"], str) else timezone.now().isoformat()
    assert kofi.get(f"{base}/live/", {"after": after}).json()["messages"] == []
    assert kofi.post(f"{base}/messages/{old.id}/", {"action": "react", "emoji": "👍"}, format="json").status_code in (200, 201)
    _post(conv, people["ama"], "After")
    got = kofi.get(f"{base}/live/", {"after": after}).json()["messages"]
    assert [m["body"] for m in got] == ["Before", "After"]
    assert got[0]["reactions"][0]["mine"] is True
