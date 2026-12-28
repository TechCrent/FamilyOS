"""The shared email design: text and HTML always together, everything typed escaped, codes shown once,
locked notices keep private content out, and link previews never use up a link."""
from types import SimpleNamespace

import pytest
from django.core import mail
from django.test import Client

from apps.platform.notifications import channels, email_design
from apps.platform.notifications.channels import ChannelError, send_email, send_security_email
from apps.platform.notifications.email_design import Mail

pytestmark = pytest.mark.django_db
CODE = "482913"


def _sent():
    message = mail.outbox[-1]
    html = [body for body, kind in message.alternatives if kind == "text/html"]
    assert len(html) == 1
    return message, html[0]


def test_every_email_has_text_and_html_together():
    send_email("a@example.com", "Hello", mail=Mail(heading="Hi there", paragraphs=["One line."]))
    send_email("a@example.com", "Plain only", "Just words, open https://example.org/x now")
    for _ in range(2):
        message, html = _sent()
        assert message.body.strip() and html.startswith("<!doctype html>")
        mail.outbox.pop()


def test_plain_text_callers_keep_their_text_exactly():
    send_email("a@example.com", "Hello", "Open the app to see it.")
    message, html = _sent()
    assert message.body == "Open the app to see it." and "Open the app to see it." in html


def test_what_a_person_typed_is_escaped_and_nothing_remote_loads_but_our_logo():
    nasty = '<script>alert(1)</script> "quoted" & <img src=x onerror=y>'
    send_email("a@example.com", "Hello", mail=Mail(
        heading=nasty, paragraphs=[nasty], facts=[(nasty, nasty)], after=[nasty], code=nasty,
        button_label=nasty, button_url='https://example.org/a?b="><script>x</script>'))
    _, html = _sent()
    assert "<script" not in html and "onerror=y>" not in html and "&lt;script&gt;" in html
    assert "javascript:" not in html and "<link" not in html and "@import" not in html and "@font-face" not in html
    sources = [part.split('"')[0] for part in html.split('src="')[1:]]
    assert sources and all("/api/v1/notifications/brand/" in s for s in sources)


def test_only_web_addresses_go_behind_a_button():
    for bad in ("javascript:alert(1)", "data:text/html,x", "//evil.example/x", ""):
        assert email_design.safe_url(bad) == ""
    html = email_design.render_html(Mail(heading="x", button_label="Go", button_url="javascript:alert(1)"), base_url="https://a.test")
    assert "javascript" not in html and "Go" not in html


def test_a_line_break_in_a_subject_or_address_cannot_add_a_header():
    send_email("a@example.com", "Invitation: Party\r\nBcc: spy@example.org", "Hi")
    message, _ = _sent()
    assert "\n" not in message.subject and "\r" not in message.subject and message.bcc == []
    before = len(mail.outbox)
    for bad in ("a@example.com\r\nBcc: spy@example.org", "a@example.com,spy@example.org", "not an address", ""):
        with pytest.raises(ChannelError):
            send_email(bad, "Hello", "Hi")
    assert len(mail.outbox) == before


def test_a_code_appears_once_in_each_version_and_never_in_the_subject():
    send_security_email("a@example.com", "confirm your email address", mail=Mail(
        heading="Confirm your email address", code=CODE, code_label="Your confirmation code", preheader="Confirm your email address.",
        tone="security"))
    message, html = _sent()
    assert message.body.count(CODE) == 1 and html.count(CODE) == 1 and CODE not in message.subject
    assert f"code is {CODE}" in message.body


def test_the_family_logo_the_ring_and_the_green_c_each_go_with_their_own_emails():
    for key, name in (("family", "FamilyOS"), ("circle", "Family Circle"), ("ai", "FamilyAI")):
        html = email_design.render_html(Mail(heading="x", brand=key), base_url="https://a.test")
        assert f"/api/v1/notifications/brand/mail-{key}.png" in html and f'alt="{name} logo"' in html


def test_the_emergency_notice_cannot_be_missed():
    text, html = email_design.render(Mail(heading="Emergency involving Ama", tone="emergency"), base_url="https://a.test")
    assert text.startswith("EMERGENCY NOTICE") and html.count("EMERGENCY NOTICE") == 1


def test_a_locked_notice_email_never_carries_its_title_or_body(monkeypatch):
    monkeypatch.setattr(channels, "_restricted", lambda n: False)
    notification = SimpleNamespace(locked_preview="Finance update", department="D07", title="Loan to approve: KES 500 to Kofi",
                                   body="Kofi's medical bills", recipient=SimpleNamespace(realm="family", is_console_holder=True))
    send_email("a@example.com", "FamilyOS: Finance update", mail=channels.safe_mail(notification))
    message, html = _sent()
    for private in ("Kofi", "500", "medical"):
        assert private not in message.body + html
    assert "A money request is waiting for your decision" in html and "/command-centre/notifications" in html


def test_circle_people_get_no_link_to_the_console(monkeypatch):
    monkeypatch.setattr(channels, "_restricted", lambda n: False)
    notification = SimpleNamespace(locked_preview="Family news", department="D01", title="x", recipient=SimpleNamespace(realm="outside"))
    built = channels.safe_mail(notification)
    assert built.brand == "circle" and not built.button_url


def test_mail_survives_the_trip_to_the_worker():
    original = Mail(heading="x", facts=[("When", "Monday")], code=CODE, button_label="Go", button_url="https://a.test/x")
    assert Mail.from_dict(original.to_dict()) == original


@pytest.mark.parametrize("end", ["", "/"])
def test_the_logo_is_served_to_anyone_even_with_the_slash_the_console_adds(end):
    r = Client().get(f"/api/v1/notifications/brand/mail-family.png{end}")
    assert r.status_code == 200 and r["Content-Type"] == "image/png"


# --- previews ------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_the_download_page_has_a_preview_and_opening_it_again_and_again_still_works():
    from apps.platform.updates import links

    token = links.make()
    robot = Client(HTTP_USER_AGENT="Slackbot-LinkExpanding 1.0")
    first = robot.get(f"/api/v1/apps/get/{token}/")
    html = first.content.decode()
    assert first.status_code == 200 and links.works(token)
    for tag in ('property="og:title"', 'property="og:image"', 'name="twitter:card"', 'name="robots" content="noindex'):
        assert tag in html
    assert "/api/v1/notifications/brand/og-family.png" in html and "og:url" not in html and token not in html.split("<body>")[0]
    assert first["Referrer-Policy"] == "no-referrer" and "noindex" in first["X-Robots-Tag"]
    assert robot.get(f"/api/v1/apps/get/{token}/").status_code == 200  # the preview did not use it up
    assert robot.get("/api/v1/apps/get/forged/").status_code == 404


@pytest.mark.django_db
def test_the_circle_page_preview_carries_no_invite_code():
    code = "SECRETINVITE123"
    response = Client().get(f"/api/v1/circle/get/?code={code}")
    html = response.content.decode()
    head = html.split("<body>")[0]
    assert code not in head and 'property="og:image"' in head and "/og-circle.png" in head
    assert response["Referrer-Policy"] == "no-referrer" and "noindex" in response["X-Robots-Tag"]


@pytest.mark.django_db
def test_a_robot_fetching_a_reset_or_invitation_address_uses_nothing_up():
    """The secret sits after '#', which a browser or robot never sends; and the API only acts on a POST."""
    from apps.platform.authn.models import PasswordReset

    client = Client()
    for path in ("/api/v1/auth/password/reset/complete/", "/api/v1/calendar/rsvp/"):
        assert client.get(path).status_code in (401, 403, 405)
    assert not PasswordReset.objects.filter(used_at__isnull=False).exists()


def test_the_brand_pictures_are_public_cacheable_and_only_ours():
    client = Client()
    for name in ("mail-family", "mail-circle", "mail-ai", "og-family", "og-circle", "og-ai"):
        response = client.get(f"/api/v1/notifications/brand/{name}.png")
        assert response.status_code == 200 and response["Content-Type"] == "image/png" and "max-age" in response["Cache-Control"]
        response.close()
    assert client.get("/api/v1/notifications/brand/..%2Fmodels.png").status_code == 404
    assert client.get("/api/v1/notifications/brand/secret.png").status_code == 404
