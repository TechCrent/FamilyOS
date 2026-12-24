"""Who may read which log entries.

Every action is logged in full, but an entry is only as visible as the record it is about:

- Your own entries are always yours to read.
- An entry about a record is readable by whoever may see that record. Public records are
  open to the family; a private record's entries open only to someone who may see it,
  such as through an approved request or a passed vote.
- Each member always sees the administrator's changes they were told about.
- A member the full log was opened to (by the administrator or a family vote) reads
  everything, for 24 hours.
- Anything else (no record, or a record type with no visibility rule) stays sealed.
"""

from __future__ import annotations

from apps.platform.authz.record_visibility import _key, is_registered, visible_record_ids


def readable(records, *, account, family_group) -> list:
    records = list(records)
    from .oversight import has_full_log

    if has_full_log(account=account, family_group=family_group):
        return records
    told = _console_changes_told(account, family_group, records)
    person_id = getattr(account, "person_id", None)
    about_me = _private_access_about(person_id, records)
    wanted: dict[str, tuple[str, set[str]]] = {}
    for r in records:
        if r.object_type and r.object_id and is_registered(r.object_type):
            wanted.setdefault(_key(r.object_type), (r.object_type, set()))[1].add(r.object_id)
    open_ids: dict[str, set[str]] = {
        key: visible_record_ids(account=account, family_group=family_group, object_type=t, object_ids=ids)
        for key, (t, ids) in wanted.items()
    }
    out = []
    for r in records:
        own = r.actor_id == account.id or (person_id and r.actor_person_id == person_id)
        about_open = bool(r.object_type) and r.object_id in open_ids.get(_key(r.object_type), set())
        told_of = r.actor_id in told.get(r.object_id, ()) if r.object_id else False
        # Every use of private access to your records is shown to you.
        mine = r.object_type == "PrivateAccessRequest" and r.object_id in about_me
        if own or about_open or told_of or mine:
            out.append(r)
    return out


def _private_access_about(person_id, records) -> set[str]:
    """Private-access requests among these records whose subject is this person."""
    ids = {r.object_id for r in records if r.object_type == "PrivateAccessRequest" and r.object_id}
    if not person_id or not ids:
        return set()
    from apps.platform.authz.models import PrivateAccessRequest

    return {str(i) for i in PrivateAccessRequest.objects.filter(id__in=ids, subject_id=person_id).values_list("id", flat=True)}


def _console_changes_told(account, family_group, records) -> dict[str, set]:
    """Records the console changed that this member was told about: object id -> console account ids."""
    from apps.platform.notifications.models import Notification

    ids = {r.object_id for r in records if r.object_id and r.actor_id and r.actor.is_console_holder}
    if not ids:
        return {}
    out: dict[str, set] = {}
    rows = Notification.objects.filter(recipient=account, family_group=family_group, source_object_id__in=ids,
                                       metadata__console_change=True).values_list("source_object_id", flat=True)
    console_ids = {r.actor_id for r in records if r.actor_id and r.actor.is_console_holder}
    for object_id in rows:
        out.setdefault(object_id, set()).update(console_ids)
    return out
