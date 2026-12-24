"""D20 §3 environment management: which environment this is, and whether its
configuration is safe for it.

Pure Python with no Django imports, so config/settings.py can use it before
Django is set up. Staging and production refuse to start when a check fails
(§3.5 environment isolation; rule 10); development and testing only warn.
"""

from __future__ import annotations

ENVIRONMENTS = ("development", "testing", "staging", "production")
STRICT = {"staging", "production"}

# Placeholder secret keys that ship with the repository (settings default,
# .env.example). Never acceptable outside development.
KNOWN_INSECURE_SECRET_KEYS = {
    "insecure-local-dev-only-change-me",
    "change-me-in-local-development",
}


def configuration_problems(
    *,
    environment: str,
    debug: bool,
    secret_key: str,
    allowed_hosts: list[str],
    platform_keys_configured: bool,
    cors_allow_all: bool = False,
    shared_cache: bool = True,
) -> list[str]:
    """Plain-language problems with this configuration for this environment.
    Never includes secret values."""
    problems: list[str] = []
    if environment not in ENVIRONMENTS:
        return [f"APP_ENVIRONMENT must be one of: {', '.join(ENVIRONMENTS)}."]
    if environment in STRICT:
        if debug:
            problems.append("DJANGO_DEBUG must be off.")
        if secret_key in KNOWN_INSECURE_SECRET_KEYS or len(secret_key) < 40:
            problems.append("DJANGO_SECRET_KEY must be a unique random value of at least 40 characters.")
        if "*" in allowed_hosts or not allowed_hosts:
            problems.append("DJANGO_ALLOWED_HOSTS must list the real host names, not '*'.")
        if not platform_keys_configured:
            problems.append("PLATFORM_KEYS_FILE (or PLATFORM_KEYS) must be set.")
        if cors_allow_all:
            problems.append("CORS must not allow every origin.")
        if not shared_cache:
            # Request-signature nonces must be accepted once across every server process (R7).
            problems.append("CACHE_USE_REDIS must be on, so every server process shares one cache.")
    else:
        if secret_key in KNOWN_INSECURE_SECRET_KEYS:
            problems.append("Using the repository's placeholder secret key (fine for local development only).")
        if not platform_keys_configured:
            problems.append("No platform keys configured; a development-only key is in use.")
    return problems
