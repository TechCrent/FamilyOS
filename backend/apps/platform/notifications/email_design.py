"""The one design every email uses: a plain-text version and an HTML version made from the same few parts.

The HTML is a 600px table layout with inline styles, so it holds up in Gmail (phone and web), Outlook and dark mode, and
still reads with pictures blocked (every picture has alt text, and the colours behind it are set in the cell). No remote
fonts, no tracking pictures, no coloured bar down the side of a box. The only pictures are our own logos, served from our
own address (some providers' web APIs can't attach pictures inline).

Everything a person typed is escaped here, once; callers hand over plain strings. The code of a sign-in or confirmation
appears once, in its own box, and never in the preheader (the grey preview line), the pictures' alt text or the subject.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from html import escape
from urllib.parse import urlsplit

from django.conf import settings

TONES = ("normal", "security", "emergency")
BRAND_IMAGE_PATH = "/api/v1/notifications/brand/"
LOGO_SIZE = 44  # px shown; the file is twice that, for sharp screens
FALLBACK_SHOWN = 44  # a long link is shown cut to this many characters; its address stays whole
_FONT = "Arial,Helvetica,sans-serif"
_MONO = "Consolas,'Courier New',monospace"
_URL_RE = re.compile(r"https?://[^\s<>\"']+")


@dataclass(frozen=True)
class Brand:
    key: str
    name: str
    logo: str  # file name under the brand folder, without the extension


def brand(key: str) -> Brand:
    """Family logo for family emails, the ring for Family Circle, the green C for FamilyAI."""
    if key == "circle":
        return Brand("circle", getattr(settings, "CIRCLE_APP_NAME", "Family Circle"), "mail-circle")
    if key == "ai":
        return Brand("ai", "FamilyAI", "mail-ai")
    return Brand("family", "FamilyOS", "mail-family")


def accent() -> str:
    return getattr(settings, "CIRCLE_APP_COLOUR", "#52B788") or "#52B788"


@dataclass
class Mail:
    """What an email says. All plain strings; `to_dict` is what travels to the background worker."""

    heading: str
    paragraphs: list = field(default_factory=list)  # before the code, button and facts
    code: str = ""  # a sign-in, confirmation or hand-over code
    code_label: str = "Your code"
    facts: list = field(default_factory=list)  # [(label, value)]
    button_label: str = ""
    button_url: str = ""
    after: list = field(default_factory=list)  # small print: expiry, "if this wasn't you"
    tone: str = "normal"
    brand: str = "family"
    preheader: str = ""  # the grey line shown beside the subject; never carries a code

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Mail":
        known = {f for f in cls.__dataclass_fields__}
        mail = cls(**{k: v for k, v in data.items() if k in known})
        mail.facts = [tuple(f) for f in mail.facts]
        return mail

    @classmethod
    def from_plain(cls, text: str, *, heading: str, tone: str = "normal", brand: str = "family") -> "Mail":
        """An existing plain message in the design: paragraphs stay as written."""
        parts = [p.strip() for p in re.split(r"\n\s*\n", text or "") if p.strip()]
        return cls(heading=heading, paragraphs=parts, tone=tone if tone in TONES else "normal", brand=brand)


def safe_url(url: str) -> str:
    """Only web addresses go behind a button; anything else (javascript:, data:) is dropped."""
    url = (url or "").strip()
    parts = urlsplit(url)
    return url if parts.scheme in ("http", "https") and parts.netloc and not re.search(r"[\s<>\"']", url) else ""


def shown_link(url: str) -> str:
    return url if len(url) <= FALLBACK_SHOWN else url[:FALLBACK_SHOWN].rstrip("/#?&=") + "…"


def logo_url(base: str, brand_key: str) -> str:
    return f"{base.rstrip('/')}{BRAND_IMAGE_PATH}{brand(brand_key).logo}.png"


# --- plain text ----------------------------------------------------------------------------------


def render_text(mail: Mail) -> str:
    b = brand(mail.brand)
    lines = [("EMERGENCY NOTICE\n" if mail.tone == "emergency" else "") + mail.heading, ""]
    for p in mail.paragraphs:
        lines += [p, ""]
    if mail.facts:
        lines += [f"{label}: {value}" for label, value in mail.facts] + [""]
    if mail.code:
        lines += [f"{mail.code_label} is {mail.code}", ""]
    url = safe_url(mail.button_url)
    if mail.button_label and url:
        lines += [f"{mail.button_label}:", url, ""]
    for p in mail.after:
        lines += [p, ""]
    lines += ["--", f"{b.name}. This is an automatic message, so there is no one to reply to."]
    return "\n".join(lines)


# --- HTML ----------------------------------------------------------------------------------------


def _p(text: str, *, size: int = 16, muted: bool = False, bottom: int = 14) -> str:
    cls = "muted" if muted else "ink"
    colour = "#55605A" if muted else "#1A1A1A"
    body = escape(text).replace("\n", "<br>")
    return (f'<p class="{cls}" style="margin:0 0 {bottom}px;font:{size}px/1.55 {_FONT};color:{colour};">{body}</p>')


def _code_box(label: str, code: str) -> str:
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:6px 0 20px;"><tr>'
        '<td align="center" class="codebox" bgcolor="#EAF4EE" style="background:#EAF4EE;border:1px solid #C4DFCF;'
        'border-radius:10px;padding:16px 12px;">'
        f'<div class="muted" style="font:13px/1.4 {_FONT};color:#55605A;margin:0 0 6px;">{escape(label)}</div>'
        f'<div class="codetext" style="font:700 34px/1.2 {_MONO};letter-spacing:6px;color:#141414;">{escape(code)}</div>'
        "</td></tr></table>"
    )


def _facts(facts: list) -> str:
    rows = "".join(
        f'<tr><td class="muted" valign="top" style="padding:4px 14px 4px 0;font:14px/1.45 {_FONT};color:#55605A;white-space:nowrap;">'
        f'{escape(str(label))}</td><td class="ink" valign="top" style="padding:4px 0;font:16px/1.45 {_FONT};color:#1A1A1A;">'
        f"{escape(str(value))}</td></tr>"
        for label, value in facts
    )
    return f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin:0 0 18px;">{rows}</table>'


def _button(label: str, url: str) -> str:
    green = accent()
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" style="margin:8px 0 14px;"><tr>'
        f'<td align="center" bgcolor="{green}" style="background:{green};border-radius:999px;">'
        f'<a href="{escape(url, quote=True)}" style="display:inline-block;padding:14px 30px;font:700 16px/1.2 {_FONT};'
        f'color:#141414;text-decoration:none;border-radius:999px;">{escape(label)}</a></td></tr></table>'
        f'<p class="muted" style="margin:0 0 18px;font:13px/1.5 {_FONT};color:#55605A;">Button not working? Use this link: '
        f'<a class="lnk" href="{escape(url, quote=True)}" style="color:#1B6B47;word-break:break-all;">{escape(shown_link(url))}</a></p>'
    )


def _header(b: Brand, base: str) -> str:
    green = accent()
    return (
        '<tr><td bgcolor="#000000" style="background:#000000;padding:14px 24px;border-radius:14px 14px 0 0;">'
        '<table role="presentation" cellpadding="0" cellspacing="0"><tr>'
        f'<td valign="middle" style="padding-right:12px;"><img src="{escape(logo_url(base, b.key), quote=True)}" '
        f'width="{LOGO_SIZE}" height="{LOGO_SIZE}" alt="{escape(b.name)} logo" style="display:block;border:0;'
        f'width:{LOGO_SIZE}px;height:{LOGO_SIZE}px;"></td>'
        f'<td valign="middle" style="font:700 18px/1.2 {_FONT};color:{green};">{escape(b.name)}</td>'
        "</tr></table></td></tr>"
    )


def _banner(tone: str) -> str:
    if tone != "emergency":
        return ""
    return (
        '<tr><td align="center" bgcolor="#B3261E" style="background:#B3261E;padding:12px 24px;'
        f'font:700 16px/1.2 {_FONT};letter-spacing:2px;color:#FFFFFF;">EMERGENCY NOTICE</td></tr>'
    )


_DARK = (
    "@media (prefers-color-scheme: dark){"
    ".page{background:#0E0E0E !important}.card{background:#1A1A1A !important}.ink{color:#EEF4F0 !important}"
    ".muted{color:#AEBBB3 !important}.codebox{background:#17281F !important;border-color:#2A4A39 !important}"
    ".codetext{color:#CFEBDC !important}.lnk{color:#74C69D !important}.foot{color:#8E9A93 !important}}"
)


def render_html(mail: Mail, *, base_url: str) -> str:
    b = brand(mail.brand)
    heading_colour = "#B3261E" if mail.tone == "emergency" else "#1A1A1A"
    body = [f'<h1 class="ink" style="margin:0 0 16px;font:700 24px/1.3 {_FONT};color:{heading_colour};">{escape(mail.heading)}</h1>']
    body += [_p(p) for p in mail.paragraphs]
    if mail.facts:
        body.append(_facts(mail.facts))
    if mail.code:
        body.append(_code_box(mail.code_label, mail.code))
    url = safe_url(mail.button_url)
    if mail.button_label and url:
        body.append(_button(mail.button_label, url))
    body += [_p(p, size=14, muted=True, bottom=10) for p in mail.after]
    pre = escape(mail.preheader or mail.heading)
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="color-scheme" content="light dark"><meta name="supported-color-schemes" content="light dark">'
        f"<title>{escape(mail.heading)}</title><style>{_DARK}</style></head>"
        '<body class="page" style="margin:0;padding:0;background:#EEF2EF;">'
        f'<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent;">{pre}</div>'
        '<table role="presentation" class="page" width="100%" cellpadding="0" cellspacing="0" bgcolor="#EEF2EF" '
        'style="background:#EEF2EF;"><tr><td align="center" style="padding:24px 12px;">'
        '<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="width:100%;max-width:600px;">'
        f"{_header(b, base_url)}{_banner(mail.tone)}"
        '<tr><td class="card" bgcolor="#FFFFFF" style="background:#FFFFFF;padding:28px 24px 14px;border-radius:0 0 14px 14px;">'
        f'{"".join(body)}</td></tr>'
        f'<tr><td class="foot" align="center" style="padding:16px 12px;font:12px/1.5 {_FONT};color:#5F6B64;">'
        f"{escape(b.name)}. This is an automatic message, so there is no one to reply to.</td></tr>"
        "</table></td></tr></table></body></html>"
    )


def render(mail: Mail, *, base_url: str) -> tuple[str, str]:
    """(plain text, HTML)."""
    return render_text(mail), render_html(mail, base_url=base_url)


def plain_to_html(text: str, *, subject: str, base_url: str, brand_key: str = "family") -> str:
    """A message written as plain text only, still in the design. A web address in it becomes a button."""
    urls = _URL_RE.findall(text or "")
    cleaned = _URL_RE.sub("", text or "") if len(urls) == 1 else text
    mail = Mail.from_plain(cleaned, heading=subject, brand=brand_key)
    if len(urls) == 1:
        mail.button_label, mail.button_url = "Open", urls[0].rstrip(".,)")
    return render_html(mail, base_url=base_url)
