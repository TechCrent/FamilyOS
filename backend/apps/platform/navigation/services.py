"""Pins and recently opened (Batch 10.2, 10.3, 10.6)."""

from __future__ import annotations

from collections import defaultdict

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.platform.authz.record_visibility import is_registered, visible_record_ids
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import Pin, RecentItem

MAX_PINS = 12
MAX_RECENT = 20

# Areas a person can pin. The apps map each key to their own screen.
AREAS = {
    "home": "Home", "tasks": "Tasks", "messages": "Messages", "finance": "Finance", "calendar": "Calendar",
    "documents": "Documents", "properties": "Property", "businesses": "Businesses", "households": "Households",
    "family": "Family", "contacts": "Contacts", "education": "Education", "welfare": "Welfare", "vault": "Vault",
    "approvals": "Approvals", "notifications": "Notifications", "investments": "Investments",
}

# What each record type is called when it has no title in search.
TYPE_LABELS = {
    "Property": "Property", "FinancialEntity": "Book", "Conversation": "Chat", "Document": "Document",
    "Business": "Business", "Household": "Household", "Task": "Task", "Event": "Event", "Person": "Person",
    "Investment": "Investment", "ContactRecord": "Contact", "Deal": "Deal",
    "WelfareCase": "Support case", "ApprovalRequest": "Request",
}


def _record_type(object_type: str) -> str:
    """The canonical spelling of a record type the apps can open, or a refusal."""
    for name in TYPE_LABELS:
        if name.lower() == (object_type or "").strip().lower() and is_registered(name):
            return name
    raise ValidationPlatformError("This can't be pinned or kept in recent.")


def _visible(account, family_group, pairs) -> set[tuple[str, str]]:
    """Which (type, id) pairs the account may see now, one visibility question per type."""
    by_type = defaultdict(list)
    for t, i in pairs:
        by_type[t].append(i)
    out = set()
    for t, ids in by_type.items():
        out |= {(t, i) for i in visible_record_ids(account=account, family_group=family_group, object_type=t, object_ids=ids,
                                                   use_private_grants=False)}
    return out


def _sees(account, family_group, object_type, object_id) -> bool:
    return bool(visible_record_ids(account=account, family_group=family_group, object_type=object_type, object_ids=[object_id],
                                   use_private_grants=False))


def _titles(family_group, pairs) -> dict:
    from apps.platform.search.models import SearchIndexEntry

    if not pairs:
        return {}
    # Only entries search itself would show by title: restricted or permission-gated ones fall back to the
    # record type's name. The oldest entry wins, so one record indexed twice always gives the same title.
    rows = (SearchIndexEntry.objects.filter(family_group=family_group, object_type__in={t for t, _ in pairs},
                                            object_id__in=[i for _, i in pairs], is_restricted=False)
            .order_by("-created_at").values_list("object_type", "object_id", "title", "required_permissions"))
    titles = {(t, i): title for t, i, title, needs in rows if title and not needs}
    # Most record types aren't in the search index: take the name from the record itself. Every pair here
    # has already passed its visibility rule. Welfare cases keep their plain label (never a summary on Home).
    from django.apps import apps

    missing = defaultdict(list)
    for t, i in pairs:
        if (t, i) not in titles and t in OWN_TITLES:
            missing[t].append(i)
    for t, ids in missing.items():
        label, model, field = OWN_TITLES[t]
        for pk, value in apps.get_model(label, model).objects.filter(pk__in=ids).values_list("pk", field):
            if value:
                titles[(t, str(pk))] = value
    return titles


def title_of(family_group, object_type: str, object_id: str) -> str:
    """A record's own name, or "". The caller has already checked that whoever asks may see it."""
    return _titles(family_group, [(object_type, object_id)]).get((object_type, object_id), "")


OWN_TITLES = {
    "Property": ("properties", "Property", "name"), "Business": ("businesses", "Business", "name"),
    "Household": ("households", "Household", "name"), "Conversation": ("messaging", "Conversation", "title"),
    "ContactRecord": ("contacts", "ContactRecord", "title"), "Investment": ("finance", "Investment", "name"), "Deal": ("deals", "Deal", "name"),
    "ApprovalRequest": ("approvals", "ApprovalRequest", "title"), "FinancialEntity": ("finance", "FinancialEntity", "name"),
}


def _record_row(t, i, titles) -> dict:
    return {"type": t, "id": i, "title": titles.get((t, i)) or TYPE_LABELS.get(t, "Record"), "kind_label": TYPE_LABELS.get(t, "Record")}


# ---- pins ------------------------------------------------------------------------------------------------


def list_pins(*, account, family_group) -> list[dict]:
    from apps.platform.authz.services import user_permission_codes
    from apps.platform.commands.models import CommandDefinition
    from apps.platform.commands.services import command_visible_to

    codes = user_permission_codes(account=account, family_group=family_group)
    pins = list(Pin.objects.filter(account=account, family_group=family_group))
    records = [(p.object_type, p.object_id) for p in pins if p.kind == Pin.Kind.RECORD]
    seen = _visible(account, family_group, records)
    titles = _titles(family_group, list(seen))
    commands = {c.code: c for c in CommandDefinition.objects.filter(
        code__in=[p.object_id for p in pins if p.kind == Pin.Kind.COMMAND], is_enabled=True, is_archived=False)}
    out = []
    for p in pins:
        if p.kind == Pin.Kind.AREA and p.object_id in AREAS:
            out.append({"pin_id": str(p.id), "kind": "area", "id": p.object_id, "title": AREAS[p.object_id]})
        elif p.kind == Pin.Kind.RECORD and (p.object_type, p.object_id) in seen:
            out.append({"pin_id": str(p.id), "kind": "record", **_record_row(p.object_type, p.object_id, titles)})
        elif p.kind == Pin.Kind.COMMAND:
            c = commands.get(p.object_id)
            if c and command_visible_to(command=c, account=account, family_group=family_group, codes=codes):
                out.append({"pin_id": str(p.id), "kind": "command", "id": c.code, "title": c.title, "department": c.department})
        # Anything else (access ended, area or command gone) stays stored but doesn't show (10.2).
    return out


def add_pin(*, account, family_group, kind: str, object_type: str = "", object_id: str = "") -> Pin:
    from apps.platform.commands.models import CommandDefinition
    from apps.platform.commands.services import command_visible_to

    object_id = str(object_id or "").strip()
    if kind == Pin.Kind.AREA:
        if object_id not in AREAS:
            raise ValidationPlatformError("Unknown area.")
        object_type = ""
    elif kind == Pin.Kind.RECORD:
        object_type = _record_type(object_type)
        if not _sees(account, family_group, object_type, object_id):
            raise PermissionDeniedError("Not found.")
    elif kind == Pin.Kind.COMMAND:
        c = CommandDefinition.objects.filter(code=object_id, is_enabled=True, is_archived=False).first()
        if c is None or not command_visible_to(command=c, account=account, family_group=family_group):
            raise PermissionDeniedError("Not found.")
        object_type = ""
    else:
        raise ValidationPlatformError("kind must be area, record or command.")
    same = dict(account=account, family_group=family_group, kind=kind, object_type=object_type, object_id=object_id)
    try:
        with transaction.atomic():
            # Your own pins, locked while counting, so two taps at once can't pass the limit.
            mine = list(Pin.objects.select_for_update().filter(account=account, family_group=family_group))
            existing = next((p for p in mine if (p.kind, p.object_type, p.object_id) == (kind, object_type, object_id)), None)
            if existing:
                return existing
            if len(mine) >= MAX_PINS:
                raise ValidationPlatformError(f"You can pin up to {MAX_PINS} things. Unpin one first.")
            return Pin.objects.create(**same)
    except IntegrityError:
        return Pin.objects.get(**same)


def remove_pin(*, account, pin_id) -> None:
    Pin.objects.filter(account=account, id=pin_id).delete()


# ---- recently opened -------------------------------------------------------------------------------------


def record_opened(*, account, family_group, object_type: str, object_id: str) -> None:
    object_type = _record_type(object_type)
    object_id = str(object_id).strip()
    if not _sees(account, family_group, object_type, object_id):
        raise PermissionDeniedError("Not found.")
    with transaction.atomic():
        RecentItem.objects.update_or_create(account=account, family_group=family_group, object_type=object_type,
                                            object_id=object_id, defaults={"opened_at": timezone.now()})
        keep = RecentItem.objects.filter(account=account, family_group=family_group).values_list("id", flat=True)[:MAX_RECENT]
        RecentItem.objects.filter(account=account, family_group=family_group).exclude(id__in=list(keep)).delete()


def list_recent(*, account, family_group) -> list[dict]:
    items = list(RecentItem.objects.filter(account=account, family_group=family_group)[:MAX_RECENT])
    seen = _visible(account, family_group, [(r.object_type, r.object_id) for r in items])
    titles = _titles(family_group, list(seen))
    return [{**_record_row(r.object_type, r.object_id, titles), "opened_at": r.opened_at}
            for r in items if (r.object_type, r.object_id) in seen]


def forget_recent(*, account) -> None:
    """On sign-out (10.3): what you opened goes with you."""
    RecentItem.objects.filter(account=account).delete()
