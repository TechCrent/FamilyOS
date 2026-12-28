"""Which actions in a browser need the passkey again (ADR 0007)."""

import base64
import json
import re

import pytest
from django.core.files.base import ContentFile
from django.urls import get_resolver

from apps.departments.documents.models import Document
from apps.platform.authn.models import AuthSession
from apps.platform.family_web import actions, allowed, services
from apps.platform.files.models import FileAsset

from .test_family_web import _account, _join, _web, ama, holder  # noqa: F401 - fixtures

pytestmark = pytest.mark.django_db
MONEY = "/api/v1/finance/entities/"


def _old_check(page):
    AuthSession.objects.filter(id=page.session_id).update(step_up_at=None)


def _answer(passkey, refused):
    asked = refused.json()["error"]["details"]
    text = json.dumps({"challenge_id": asked["challenge_id"], "credential": passkey.get(asked["options"])})
    return base64.urlsafe_b64encode(text.encode()).rstrip(b"=").decode()


def _code(response):
    return response.json()["error"]["code"]


def test_a_money_change_is_signed_even_right_after_signing_in(holder, ama):  # noqa: F811
    page, passkey, _ = _join(holder, ama)
    body = {"name": "Ama's money", "amount": "500.00", "currency": "USD"}
    refused = page.call("POST", MONEY, body)
    assert refused.status_code == 403 and _code(refused) == "passkey_needed"
    assert refused.json()["error"]["details"]["amount"] == "USD 500.00"
    done = page.call("POST", MONEY, body, HTTP_X_PASSKEY_ANSWER=_answer(passkey, refused))
    assert done.status_code != 403, done.content  # past the check: the ordinary rules decide


@pytest.mark.parametrize("change", ["amount", "path", "method", "again", "query"])
def test_changing_anything_after_signing_makes_it_fail(holder, ama, change):  # noqa: F811
    page, passkey, _ = _join(holder, ama)
    body = {"name": "Ama's money", "amount": "500.00"}
    answer = _answer(passkey, page.call("POST", MONEY, body))
    method, path = "POST", MONEY
    if change == "amount":
        body = {**body, "amount": "5000.00"}
    elif change == "path":
        path = "/api/v1/finance/rates/"
    elif change == "method":
        method = "PATCH"
    elif change == "query":
        assert page.call("POST", MONEY, body, HTTP_X_PASSKEY_ANSWER=answer, QUERY_STRING="for=someone").status_code == 403
        return
    else:
        page.call("POST", MONEY, body, HTTP_X_PASSKEY_ANSWER=answer)
    r = page.call(method, path, body, HTTP_X_PASSKEY_ANSWER=answer)
    assert r.status_code == 403 and "passkey" in r.json()["error"]["message"]


def test_someone_elses_passkey_or_another_session_cannot_sign(holder, ama, family_group):  # noqa: F811
    kofi = _account("kofi", family_group)
    services.set_access(holder=holder, account=kofi, enabled=True)
    (page, passkey, _), (other, others, _) = _join(holder, ama), _join(holder, kofi)
    body = {"name": "x"}
    assert page.call("POST", MONEY, body, HTTP_X_PASSKEY_ANSWER=_answer(others, page.call("POST", MONEY, body))).status_code == 403
    signed = _answer(passkey, page.call("POST", MONEY, body))
    assert other.call("POST", MONEY, body, HTTP_X_PASSKEY_ANSWER=signed).status_code == 403


@pytest.mark.parametrize("junk", ["x", "!!!", "e30", "W10", "bnVsbA", "A" * 9000, "eyJjaGFsbGVuZ2VfaWQiOlsxXX0"])
def test_a_junk_answer_is_refused_without_a_crash(holder, ama, junk):  # noqa: F811
    page, *_ = _join(holder, ama)
    assert page.call("POST", MONEY, {}, HTTP_X_PASSKEY_ANSWER=junk).status_code == 403


@pytest.mark.parametrize("path", ["/api/v1/contacts/export/", "/api/v1/calendar/export.ics", "/api/v1/activity/export/"])
def test_exports_need_a_recent_check(holder, ama, path):  # noqa: F811
    page, passkey, _ = _join(holder, ama)
    _old_check(page)
    assert _code(page.call("GET", path)) == "step_up_required"
    assert _code(page.call("POST", "/api/v1/auth/file-ticket/", {"path": path})) == "step_up_required"
    assert page.confirm(passkey).status_code == 200
    assert page.call("POST", "/api/v1/auth/file-ticket/", {"path": path}).status_code == 200


@pytest.mark.parametrize("kind,asks", [("restricted", False), ("confidential", True), ("highly_confidential", True), ("legally_restricted", True)])
def test_private_files_need_a_recent_check_and_chat_photos_do_not(holder, ama, family_group, kind, asks):  # noqa: F811
    page, *_ = _join(holder, ama)
    file = FileAsset.objects.create(family_group=family_group, uploaded_by=ama, department="D11", original_filename="a.pdf",
                                    content_type="application/pdf", size_bytes=1, checksum_sha256="0" * 64,
                                    file=ContentFile(b"x", name="a.pdf"), storage_backend="local")
    d = Document.objects.create(file=file, family_group=family_group, title="x", classification=kind, owner_type="person", owner_person=ama.person, uploaded_by=ama)
    _old_check(page)
    path = f"/api/v1/documents/{d.id}/download/"
    r = page.call("POST", "/api/v1/auth/file-ticket/", {"path": path})
    assert r.status_code == (403 if asks else 200)
    r = page.call("GET", path)
    assert (r.status_code == 403 and _code(r) == "step_up_required") is asks
    r = page.call("GET", f"/api/v1/documents/{d.id}/preview/")
    assert (r.status_code == 403 and _code(r) == "step_up_required") is asks


def test_no_ticket_for_what_the_web_may_not_open(holder, ama):  # noqa: F811
    page, *_ = _join(holder, ama)
    assert page.call("POST", "/api/v1/auth/file-ticket/", {"path": "/api/v1/vault/files/1/"}).status_code == 403


def test_the_passkey_stands_in_for_the_password_when_changing_a_username(holder, ama):  # noqa: F811
    page, passkey, _ = _join(holder, ama)
    _old_check(page)
    path = "/api/v1/auth/username/change/"
    assert _code(page.call("POST", path, {"username": "ama.c"})) == "step_up_required"
    page.confirm(passkey)
    assert page.call("POST", path, {"username": "ama.c"}).json()["username"] == "ama.c"
    r = page.call("POST", "/api/v1/auth/my-details/", {"new_password": "AnotherGoodOne99!"})
    assert r.status_code == 400


def _changes():
    """Every address the web may call that changes something."""
    def walk(patterns, before=""):
        for p in patterns:
            path = before + str(p.pattern)
            if hasattr(p, "url_patterns"):
                yield from walk(p.url_patterns, path)
            else:
                view = getattr(p.callback, "view_class", None) or getattr(p.callback, "cls", None)
                for method in ("post", "put", "patch", "delete"):
                    if view and hasattr(view, method):
                        yield method.upper(), "/" + re.sub(r"\(\?P<[^>]+>[^)]*\)|<[^>]+>|[\^$]", "x", path)
    return [(m, p) for m, p in walk(get_resolver().url_patterns) if allowed.may_call(p)]


@pytest.mark.parametrize("path", ["finance/entities/x\ny/", "finance/entities//", "approvals/requests/a\nb/decide/"])
def test_an_odd_address_does_not_slip_past(path):
    assert actions.exact_words("POST", "/api/v1/" + path)


def test_every_money_vote_and_private_access_change_is_signed():
    """A new address in these areas is covered without anyone remembering to add it."""
    risky = re.compile(r"/api/v1/(finance|governance|authz)/|/(vote|decide)/$")
    found = [(m, p) for m, p in _changes() if risky.search(p)]
    assert len(found) > 80
    assert [x for x in found if actions.exact_words(*x) is None] == []


def test_adding_what_familyai_prepared_in_a_chat_is_signed():
    draft = "/api/v1/messages/conversations/x/drafts/y/"
    assert actions.exact_words("POST", draft + "add/") == actions.exact_words("POST", "/api/v1/assistant/actions/x/confirm/")
    assert all(actions.exact_words("POST", draft + a) is None for a in ("suggest/", "edit/", "drop/"))
