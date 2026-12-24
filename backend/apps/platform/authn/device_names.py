"""The exact phone behind a device ("Samsung Galaxy S23"), for Devices and sessions.

The apps send what Android calls the phone, "samsung|SM-S911B", in X-Device-Model. data/android_models.json.gz turns
the model number into the name it is sold under; it is made from Google Play's public list of supported devices
(https://storage.googleapis.com/play_public/supported_devices.csv). Like the platform, the name is what the phone says
about itself: it helps people recognise a device and never decides whether one is trusted.
"""

from __future__ import annotations

import gzip
import json
from functools import lru_cache
from pathlib import Path

HEADER = "HTTP_X_DEVICE_MODEL"
MAX_PART = 60
_MODELS = Path(__file__).with_name("data") / "android_models.json.gz"
# What the apps called every phone before they sent its model. Only these are ever replaced on a known device.
GENERIC_LABELS = frozenset({"Android app", "iPhone app", "Mobile app", "Android phone (Family Circle)", "Unnamed device",
                            "Recovered device", "Android phone", "Phone"})


@lru_cache(maxsize=1)
def _models() -> dict:
    with gzip.open(_MODELS, "rt", encoding="utf-8") as f:
        return json.load(f)


def _clean(part: str) -> str:
    return " ".join("".join(c for c in part if c.isprintable()).split())[:MAX_PART]


def phone_name(brand: str, model: str) -> str:
    """The name a phone is sold under, or its brand and model number when it isn't on the list."""
    brand, model = _clean(brand), _clean(model)
    if not model:
        return ""
    sold_as = _models().get(model.lower(), {})
    same_brand = {b: n for b, n in sold_as.items() if b.lower() == brand.lower()}
    # A model number used by several makers says nothing unless the brand matches one of them.
    match = same_brand or (sold_as if len(sold_as) == 1 else {})
    if match:
        brand, model = next(iter(match.items()))
    elif brand.islower():
        brand = brand.capitalize()
    return model if not brand or model.lower().startswith(brand.lower()) else f"{brand} {model}"


def from_request(request) -> str:
    """The name of the phone making this request, or "" when it doesn't say."""
    raw = request.META.get(HEADER, "") if request is not None else ""
    brand, _, model = raw.partition("|")
    return phone_name(brand, model)


def refresh(device, request) -> None:
    """Name a device that was registered before the apps sent their model."""
    if device.device_label not in GENERIC_LABELS:
        return
    name = from_request(request)
    if name:
        device.device_label = name
        device.save(update_fields=["device_label", "updated_at"])
