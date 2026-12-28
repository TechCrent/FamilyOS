"""A link to send to people whose phone has no way to update itself yet, or doesn't have the apps:
a page with the family app and FamilyAI, always the versions published now. Only the console makes one. It can't be
guessed, stops working by itself, and gives only the app files: whoever opens them still has to sign in."""

from __future__ import annotations

import datetime
import re
import time

from django.core import signing
from django.utils.crypto import constant_time_compare, salted_hmac
from django.utils.html import escape

from . import services
from .models import AppBuild

LASTS = datetime.timedelta(days=30)
APPS = (AppBuild.App.FAMILY.value, AppBuild.App.FAMILYAI.value)  # Family Circle has its own page, with an invite
_SALT = "updates.get-apps"
SEAL = 20
_SHORT = re.compile(rf"([0-9a-f]{{4,8}})-([0-9a-f]{{{SEAL}}})")

STYLE = """body{font-family:system-ui,sans-serif;background:#0b0b0b;color:#f5f5f5;margin:0;padding:48px 24px;text-align:center}
main{max-width:360px;margin:0 auto}h1{font-size:26px;margin:0 0 8px}p{color:#bbb;line-height:1.5;margin:8px 0}
a{display:block;margin:20px 0 6px;padding:16px;border-radius:999px;text-decoration:none;font-weight:600;background:#52B788;color:#141414}
small{color:#999}ol{color:#bbb;text-align:left;line-height:1.6;margin:32px 0 0;padding-left:22px}"""


def _seal(hours: str) -> str:
    return salted_hmac(_SALT, hours, algorithm="sha256").hexdigest()[:SEAL]


def make() -> str:
    """Short enough to read in a message: the hour it was made, then 80 bits that only this server can work out."""
    hours = f"{int(time.time() // 3600):x}"
    return f"{hours}-{_seal(hours)}"


def works(token: str) -> bool:
    match = _SHORT.fullmatch(token)
    if not match:
        return _works_long(token)
    age = time.time() - int(match[1], 16) * 3600
    return constant_time_compare(match[2], _seal(match[1])) and 0 <= age <= LASTS.total_seconds()


def _works_long(token: str) -> bool:
    """Links sent by an older version, which last 30 days."""
    try:
        return signing.loads(token, salt=_SALT, max_age=LASTS) == "apps"
    except signing.BadSignature:  # changed, made up, or too old
        return False


def page(token: str) -> str:
    """The apps that are published, newest version only."""
    rows = []
    for app in APPS:
        build = services.current(app)
        if build is not None:
            name = escape(build.get_app_display())
            size = max(1, round(build.size / 1024 / 1024))
            rows.append(f'<a href="/api/v1/apps/get/{escape(token)}/{app}/">Download {name}</a>'
                        f"<small>Version {escape(build.version_name)} · {size} MB</small>")
    if not rows:
        return _html("<h1>Nothing here yet</h1><p>Try again later.</p>")
    steps = ("<ol><li>Tap Download, then open the file.</li><li>If your phone asks, allow your browser to install apps.</li>"
             "<li>Tap Install or Update. An update keeps you signed in.</li></ol>")
    return _html(f"<h1>Get the apps</h1><p>For Android phones.</p>{''.join(rows)}{steps}")


def ended() -> str:
    return _html("<h1>This link has ended</h1><p>Ask for a new one.</p>")


def _html(body: str) -> str:
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="robots" content="noindex"><title>Get the apps</title><style>{STYLE}</style></head><body><main>{body}</main></body></html>')
