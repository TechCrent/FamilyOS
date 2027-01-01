"""A new kind of place (a business, a property, a deal ...) must be on every list that decides who may see it or how it is reached. This
test walks the registry, so a kind added later is picked up by itself, and says which list each missing kind is missing from.

Started by the marks stage. Lists covered: the visibility rule (also what notices use), private access, documents, FamilyAI, the page
links and the web allow-list. Lists still to be added here when their shape allows: console alerts, search, signing (family_web actions)."""

import inspect

from apps.departments.places import registry

PLURAL = {"business": "businesses", "property": "properties", "deal": "deals"}


def _lists():
    from apps.departments.documents import links
    from apps.platform.assistant.tools import pages
    from apps.platform.audit import recorder
    from apps.platform.authz import private_access, private_records, record_visibility
    from apps.platform.family_web import allowed
    from apps.platform.navigation import services as navigation
    from apps.platform.notifications import about

    return {
        "visibility rule (and notices)": lambda k: record_visibility.is_registered(k.source_type) or k.source_type in about.RULES,
        "private access (private_records.OWNED)": lambda k: k.source_type in private_records.OWNED,
        "documents (RECORD_LABELS)": lambda k: k.source_type in links.RECORD_LABELS,
        "FamilyAI opens (pages._OPENS)": lambda k: k.source_type in pages._OPENS,
        "page links (pages.PAGES)": lambda k: any(p.type == k.source_type for p in pages.PAGES.values()),
        "pins and recently opened (navigation.TYPE_LABELS)": lambda k: k.source_type in navigation.TYPE_LABELS,
        "audit trail (recorder)": lambda k: f"{k.name}_id" in inspect.getsource(recorder),
        "asking to see a private one (private_access)": lambda k: f'"{k.name}"' in inspect.getsource(private_access),
        "web allow-list (family_web.allowed.AREAS)": lambda k: PLURAL.get(k.name, k.name + "s") in allowed.AREAS,
    }


def test_every_registered_kind_is_on_every_list():
    registry.load()
    kinds = {n: k for n, k in registry.kinds().items() if n in PLURAL}  # the real kinds (tests register stand-ins)
    assert {"business", "property"} <= set(kinds)
    missing = [f"{name}: {what}" for name, kind in sorted(kinds.items()) for what, has in _lists().items() if not has(kind)]
    assert not missing, "A kind is missing from a list: " + "; ".join(missing)
