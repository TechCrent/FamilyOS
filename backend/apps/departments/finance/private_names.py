"""Finance text that names a private business or property reads "a private business" / "a private property" to anyone who can't
see it: a rent line, a repair, a payment's description. The owner and anyone they gave access to still read the real name."""

from __future__ import annotations

import re

from apps.platform.common.request_cache import remembered

MIN_LENGTH = 3  # shorter names would match ordinary words


def _hidden(account, family_group) -> list[tuple[str, str]]:
    from apps.departments.businesses import services as bs
    from apps.departments.businesses.models import Business
    from apps.departments.places import registry
    from apps.departments.properties import services as ps
    from apps.departments.properties.models import Property

    registry.load()
    out = []
    for model, svc, kind_name in ((Business, bs, "business"), (Property, ps, "property")):
        kind = registry.kinds().get(kind_name)
        if kind is None:
            continue
        rows = model.objects.filter(family_group=family_group)
        rows = rows.exclude(ownership="") if model is Business else rows.exclude(ownership=Property.Ownership.COLLECTIVE)
        for row in rows:
            if len(row.name or "") >= MIN_LENGTH and kind.is_private(row) and "basic" not in svc.actions_for(account, row):
                out.append((row.name, f"a private {kind.label}"))
    return sorted(out, key=lambda x: -len(x[0]))  # longest first, so a name holding another is replaced whole


def hidden_names(account, family_group) -> list[tuple[str, str]]:
    key = ("private_names", getattr(account, "pk", None), getattr(family_group, "pk", None))
    return remembered(key, lambda: _hidden(account, family_group))


def scrub(text, account, family_group) -> str:
    """`text` with every private place's name the viewer can't see replaced. Nothing to do for no viewer or an empty text."""
    if not text or account is None or family_group is None:
        return text
    for name, words in hidden_names(account, family_group):
        if name.lower() in text.lower():
            text = re.sub(re.escape(name), words, text, flags=re.IGNORECASE)
    return text
