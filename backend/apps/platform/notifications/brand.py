"""Our own pictures for emails and for link previews, and the head of a public page that makes the preview.

The pictures are served from our own address with no sign-in (an email program or a chat app fetches them as a robot).
A preview carries only fixed words and our logo: never a name, a code or anything private, and a link that holds a
secret is kept out of search engines and does not pass its address on to the next page.
"""

from __future__ import annotations

from html import escape
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404
from rest_framework.views import APIView

from . import email_design

FILES = Path(__file__).resolve().parent / "brand_files"
NAMES = {f"{prefix}-{key}" for prefix in ("mail", "og") for key in ("family", "circle", "ai")}
OG_PATH = email_design.BRAND_IMAGE_PATH
OG_SIZE = (1200, 630)

# What each kind of link says about itself in a chat or social preview. Fixed words only.
PREVIEWS = {
    "apps": ("family", "Get the apps", "Download the family apps for Android."),
    "familyai-app": ("ai", "Get FamilyAI", "Download FamilyAI for Android."),
    "circle-app": ("circle", "Get the app", "Download the app and join."),
    "rsvp": ("family", "You're invited", "Reply to your invitation."),
    "reset": ("family", "Choose a new password", "Reset your password."),
    "console": ("family", "FamilyOS", "Private family space."),
}


class BrandImageView(APIView):
    permission_classes: list = []
    authentication_classes: list = []

    def get(self, request, name: str):
        if name not in NAMES:
            raise Http404
        response = FileResponse(open(FILES / f"{name}.png", "rb"), content_type="image/png")
        response["Cache-Control"] = "public, max-age=86400"
        return response


def public_base(request) -> str:
    """The address phones and chat apps reach us at (the same one used for Circle invites)."""
    return (getattr(settings, "CIRCLE_INVITE_BASE_URL", "") or request.build_absolute_uri("/")).rstrip("/")


def preview_head(request, kind: str) -> str:
    """Meta tags for a public page: preview title, text and picture, no search listing, no referrer."""
    brand, title, text = PREVIEWS[kind]
    name = email_design.brand(brand).name
    image = f"{public_base(request)}{OG_PATH}og-{brand}.png"
    tags = [
        ("robots", "noindex, nofollow, noarchive"), ("referrer", "no-referrer"), ("description", text),
        ("twitter:card", "summary_large_image"), ("twitter:title", title), ("twitter:description", text), ("twitter:image", image),
    ]
    props = [("og:type", "website"), ("og:site_name", name), ("og:title", title), ("og:description", text),
             ("og:image", image), ("og:image:width", str(OG_SIZE[0])), ("og:image:height", str(OG_SIZE[1])),
             ("og:image:alt", f"{name} logo")]
    out = [f'<meta name="{a}" content="{escape(b, quote=True)}">' for a, b in tags]
    out += [f'<meta property="{a}" content="{escape(b, quote=True)}">' for a, b in props]
    return "".join(out)
