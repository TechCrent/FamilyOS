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
_SALT_AI = "updates.get-familyai"  # its own key: a FamilyAI link never opens the page with both apps, nor the family app's file
AI = AppBuild.App.FAMILYAI.value
SEAL = 20
_SHORT = re.compile(rf"([0-9a-f]{{4,8}})-([0-9a-f]{{{SEAL}}})")

STYLE = """body{font-family:system-ui,sans-serif;background:#0b0b0b;color:#f5f5f5;margin:0;padding:48px 24px;text-align:center}
main{max-width:360px;margin:0 auto}h1{font-size:26px;margin:0 0 8px}p{color:#bbb;line-height:1.5;margin:8px 0}
a.older{display:inline;margin:0;padding:0;background:none;color:#52B788;font-weight:400;text-decoration:underline}
a{display:block;margin:20px 0 6px;padding:16px;border-radius:999px;text-decoration:none;font-weight:600;background:#52B788;color:#141414}
small{color:#999}main{animation:rise .2s ease-out}a{transition:transform .12s ease-out,opacity .12s}a:active{transform:scale(.98);opacity:.9}
@keyframes rise{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}ol{color:#bbb;text-align:left;line-height:1.6;margin:32px 0 0;padding-left:22px}"""


def _seal(hours: str, salt: str = _SALT) -> str:
    return salted_hmac(salt, hours, algorithm="sha256").hexdigest()[:SEAL]


def make(salt: str = _SALT) -> str:
    """Short enough to read in a message: the hour it was made, then 80 bits that only this server can work out."""
    hours = f"{int(time.time() // 3600):x}"
    return f"{hours}-{_seal(hours, salt)}"


def make_ai() -> str:
    """For a signed-in family member who wants FamilyAI alone. Lasts as long as the others."""
    return make(_SALT_AI)


def _fresh(token: str, salt: str) -> bool:
    match = _SHORT.fullmatch(token)
    if not match:
        return False
    age = time.time() - int(match[1], 16) * 3600
    return constant_time_compare(match[2], _seal(match[1], salt)) and 0 <= age <= LASTS.total_seconds()


def works(token: str) -> bool:
    return _fresh(token, _SALT) or _works_long(token)


def works_ai(token: str) -> bool:
    """Only the FamilyAI page and its file."""
    return _fresh(token, _SALT_AI)


def allows(token: str, app: str) -> bool:
    """Whether this link may give that app's file."""
    return (works(token) and app in APPS) or (works_ai(token) and app == AI)


def _works_long(token: str) -> bool:
    """Links sent by an older version, which last 30 days."""
    try:
        return signing.loads(token, salt=_SALT, max_age=LASTS) == "apps"
    except signing.BadSignature:  # changed, made up, or too old
        return False


def older_phone_link(app: str, href: str, style: str = "") -> str:
    """"Older phone?" under a download button, when that app has a 32-bit file out; else nothing."""
    older = services.current(app, AppBuild.Abi.ARM32.value)
    if older is None:
        return ""
    return f'<a class="older" style="{style}" href="{escape(href)}{"&" if "?" in href else "?"}abi={older.abi}">Older phone?</a>'


def _rows(token: str, apps) -> list[str]:
    rows = []
    for app in apps:
        build = services.current(app)
        if build is None:
            continue
        name = escape(build.get_app_display())
        size = max(1, round(build.size / 1024 / 1024))
        base = f"/api/v1/apps/get/{escape(token)}/{app}/"
        rows.append(f'<a href="{base}">Download {name}</a><small>Version {escape(build.version_name)} · {size} MB</small>')
        if older := older_phone_link(app, base):  # a phone that is not 64-bit
            rows.append(f"<small>{older}</small>")
    return rows


_STEPS = ("<ol><li>Tap Download, then open the file.</li><li>If your phone asks, allow your browser to install apps.</li>"
          "<li>Tap Install or Update. An update keeps you signed in.</li></ol>")


def page(token: str, head: str = "") -> str:
    """The apps that are published, newest version only."""
    rows = _rows(token, APPS)
    if not rows:
        return _html("<h1>Nothing here yet</h1><p>Try again later.</p>", head)
    return _html(f"<h1>Get the apps</h1><p>For Android phones.</p>{''.join(rows)}{_STEPS}", head)


def ai_page(token: str, head: str = "") -> str:
    """FamilyAI alone. No way to the page with both apps."""
    rows = _rows(token, (AI,))
    if not rows:
        return _html("<h1>Nothing here yet</h1><p>Try again later.</p>", head, "Get FamilyAI", "ai")
    return _html(f"<h1>Get FamilyAI</h1><p>For Android phones.</p>{''.join(rows)}{_STEPS}", head, "Get FamilyAI", "ai")


def ended(head: str = "") -> str:
    return _html("<h1>This link has ended</h1><p>Ask for a new one.</p>", head)


def _html(body: str, head: str = "", title: str = "Get the apps", logo: str = "family") -> str:
    head = head or '<meta name="robots" content="noindex">'
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'{head}<title>{title}</title><style>{STYLE}</style></head><body><main><img src="/api/v1/notifications/brand/mail-{logo}.png" width="72" height="72" alt="" style="border-radius:18px;margin-bottom:16px">{body}</main></body></html>')
