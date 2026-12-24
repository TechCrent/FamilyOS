"""Which email service sends the server's email. The family chooses; none is preferred (docs/setup/email.md).

- EMAIL_PROVIDER + EMAIL_API_KEY: that provider's web API, through django-anymail. For hosts that block SMTP.
- EMAIL_HOST: any SMTP server.
- Neither: emails are printed to the server log (development).
"""

from __future__ import annotations

from collections.abc import Callable

from django.core.exceptions import ImproperlyConfigured

# provider -> the name Anymail gives its API key. Each provider's Anymail backend has the provider's own name.
PROVIDERS = {
    "brevo": "BREVO_API_KEY",
    "mailersend": "MAILERSEND_API_TOKEN",
    "mailgun": "MAILGUN_API_KEY",
    "mailjet": "MAILJET_API_KEY",
    "postmark": "POSTMARK_SERVER_TOKEN",
    "resend": "RESEND_API_KEY",
    "sendgrid": "SENDGRID_API_KEY",
    "sparkpost": "SPARKPOST_API_KEY",
}
# A second setting some providers need: provider -> (our setting, Anymail's name)
ALSO_NEEDED = {
    "mailgun": ("EMAIL_PROVIDER_DOMAIN", "MAILGUN_SENDER_DOMAIN"),
    "mailjet": ("EMAIL_API_SECRET", "MAILJET_SECRET_KEY"),
}
# Providers with a separate address for accounts kept in the EU: provider -> Anymail's name
API_URL = {"mailgun": "MAILGUN_API_URL", "sparkpost": "SPARKPOST_API_URL"}


def choose(read: Callable[[str], str]) -> tuple[str, dict]:
    """(EMAIL_BACKEND, ANYMAIL) for the settings `read` returns."""
    provider = read("EMAIL_PROVIDER").strip().lower()
    if not provider:
        name = "smtp" if read("EMAIL_HOST") else "console"
        return f"django.core.mail.backends.{name}.EmailBackend", {}
    if provider not in PROVIDERS:
        raise ImproperlyConfigured(
            f"EMAIL_PROVIDER must be one of: {', '.join(sorted(PROVIDERS))}. For SMTP, leave it empty and set EMAIL_HOST.")
    wanted = [("EMAIL_API_KEY", PROVIDERS[provider])]
    if provider in ALSO_NEEDED:
        wanted.append(ALSO_NEEDED[provider])
    missing = [setting for setting, _ in wanted if not read(setting)]
    if missing:
        raise ImproperlyConfigured(f"EMAIL_PROVIDER={provider} also needs {' and '.join(missing)}.")
    options = {anymail_name: read(setting) for setting, anymail_name in wanted}
    if provider in API_URL and read("EMAIL_API_URL"):
        options[API_URL[provider]] = read("EMAIL_API_URL")
    return f"anymail.backends.{provider}.EmailBackend", options
