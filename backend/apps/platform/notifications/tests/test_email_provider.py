"""The family chooses which service sends email (config/mail.py): a provider's web API, any SMTP server, or the log."""
import importlib
import json
from unittest import mock

import pytest
from django.core.exceptions import ImproperlyConfigured

from apps.platform.notifications.channels import ChannelError, send_email
from config import mail


def _choose(**values):
    return mail.choose(lambda key: values.get(key, ""))


def test_without_a_provider_email_uses_smtp_or_the_log():
    assert _choose(EMAIL_HOST="smtp.example") == ("django.core.mail.backends.smtp.EmailBackend", {})
    assert _choose() == ("django.core.mail.backends.console.EmailBackend", {})


@pytest.mark.parametrize("provider", sorted(mail.PROVIDERS))
def test_every_provider_offered_can_be_used(provider, settings):
    backend, options = _choose(EMAIL_PROVIDER=provider.upper(), EMAIL_API_KEY="test-key", EMAIL_API_SECRET="test-secret",
                               EMAIL_PROVIDER_DOMAIN="mail.example.com")
    settings.ANYMAIL = options
    module, name = backend.rsplit(".", 1)
    getattr(importlib.import_module(module), name)()  # refuses to start if a setting it needs is missing or misnamed


@pytest.mark.parametrize(("values", "named"), [
    ({"EMAIL_PROVIDER": "pigeon", "EMAIL_API_KEY": "k"}, "EMAIL_PROVIDER must be one of"),
    ({"EMAIL_PROVIDER": "resend"}, "EMAIL_API_KEY"),
    ({"EMAIL_PROVIDER": "mailgun", "EMAIL_API_KEY": "k"}, "EMAIL_PROVIDER_DOMAIN"),
    ({"EMAIL_PROVIDER": "mailjet", "EMAIL_API_KEY": "k"}, "EMAIL_API_SECRET"),
])
def test_a_wrong_choice_says_which_setting_to_fix(values, named):
    with pytest.raises(ImproperlyConfigured, match=named):
        _choose(**values)


def test_an_address_for_eu_accounts_is_passed_on():
    _, options = _choose(EMAIL_PROVIDER="mailgun", EMAIL_API_KEY="k", EMAIL_PROVIDER_DOMAIN="mail.example.com",
                         EMAIL_API_URL="https://api.eu.mailgun.net/v3")
    assert options["MAILGUN_API_URL"] == "https://api.eu.mailgun.net/v3"


def _reply(status: int, body: dict):
    reply = mock.Mock(status_code=status, ok=200 <= status < 300, text=json.dumps(body), reason="")
    reply.json.return_value = body
    return reply


@pytest.fixture
def provider(settings):
    """One provider stands in for all of them: sending goes through the same code."""
    settings.EMAIL_BACKEND, settings.ANYMAIL = _choose(EMAIL_PROVIDER="brevo", EMAIL_API_KEY="test-key")
    settings.DEFAULT_FROM_EMAIL = "Appiah Family <family.notices@example.com>"
    return settings


def test_the_message_goes_out_from_the_chosen_sender(provider):
    with mock.patch("requests.Session.request", return_value=_reply(201, {"messageId": "<1@example>"})) as sent:
        result = send_email("ama@example.com", "Your sign-in code", "Open the app to see it.")
    assert result == {"provider": "email", "backend": "EmailBackend"}
    payload = json.loads(sent.call_args.kwargs["data"])
    assert payload["sender"] == {"email": "family.notices@example.com", "name": "Appiah Family"}
    assert payload["to"] == [{"email": "ama@example.com"}]


def test_a_refusal_is_a_failed_delivery_logged_without_anything_private(provider, caplog):
    body = {"code": "unauthorized", "message": "We have detected you are using an unrecognised IP address 10.0.0.1 for ama@example.com"}
    with mock.patch("requests.Session.request", return_value=_reply(401, body)):
        with pytest.raises(ChannelError):
            send_email("ama@example.com", "Hello", "Secret body")
    line = caplog.text
    assert "status 401" in line and "code unauthorized" in line and "IP address isn't authorised" in line
    for private in ("ama@example.com", "Secret body", "test-key", "10.0.0.1"):
        assert private not in line
