"""People change their own username, once a month.

Records link to the account, not to its username, so they follow by themselves. The few places that keep the username
as text are rewritten here in the same transaction: @mentions, and who did what in a record's history (where rules such
as "someone else must verify it" read it). The audit log is never rewritten: it says what was true at the time.
Phones keep some things under the username; they move them when the server names the new one (former_usernames).
"""

from __future__ import annotations

import datetime
import json
import re

from django.apps import apps
from django.db import IntegrityError, models, transaction
from django.db.models.functions import Cast
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.common.exceptions import ValidationPlatformError
from apps.platform.identity.models import UserAccount, UsernameChange

from .models import AuthenticationEvent

WAIT = datetime.timedelta(days=30)
# What an @mention can hold, so everyone stays mentionable (messaging/features.py MENTION).
VALID = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9_.-]{1,28}[A-Za-z0-9_])")
RESERVED = frozenset({"everyone", "all", "ai", "system", "admin", "console", "support", "familyai"})
HISTORY_FIELDS = ("history", "review_notes")  # lists of {"by": username, ...} on records


def is_taken(username: str, *, account=None) -> bool:
    """In use, or someone else's old username. Capitals don't make a name different."""
    now, before = UserAccount.objects.all(), UsernameChange.objects.all()
    if account is not None:
        now, before = now.exclude(id=account.id), before.exclude(account=account)
    return now.filter(username__iexact=username).exists() or before.filter(old__iexact=username).exists()


def next_change_at(account):
    """When they may change it again, or None if they may now."""
    last = account.username_changes.filter(at_first_sign_in=False).order_by("-created_at").values_list("created_at", flat=True).first()
    return last + WAIT if last and last + WAIT > timezone.now() else None


def former(account) -> list[str]:
    """Usernames they used to have, oldest first."""
    names = dict.fromkeys(account.username_changes.order_by("created_at").values_list("old", flat=True))
    return [n for n in names if n != account.username]


def change(*, request, account, password: str, username: str, at_first_sign_in: bool = False) -> UserAccount:
    from .services import _require_password

    _require_password(account, password, request)
    username = (username or "").strip()
    if not VALID.fullmatch(username):
        raise ValidationPlatformError(
            "Use 3 to 30 letters, numbers, dots, dashes or underscores, starting with a letter or number.")
    if username == account.username:
        raise ValidationPlatformError("That's already your username.")
    try:
        with transaction.atomic():
            account = UserAccount.objects.select_for_update().get(id=account.id)
            again = next_change_at(account)
            if again:
                raise ValidationPlatformError(
                    f"You can change your username once a month. You can change it again on {timezone.localtime(again):%d %B %Y}.")
            if username.lower() in RESERVED or is_taken(username, account=account):
                raise ValidationPlatformError("That username isn't available.")
            old = account.username
            account.username = username
            account.save(update_fields=["username", "updated_at"])
            UsernameChange.objects.create(account=account, old=old, new=username, at_first_sign_in=at_first_sign_in)
            _rewrite_mentions(account, old, username)
            _rewrite_histories(old, username)
            AuthenticationEvent.objects.create(account=account, event_type="username_changed", success=True,
                                               session=getattr(request, "auth_session", None),
                                               details={"from": old, "to": username})
            record_audit(department="D13", action="auth.username_changed", summary=f"{old} is now {username}.",
                         actor=account, object_type="UserAccount", object_id=str(account.id),
                         before={"username": old}, after={"username": username})
    except IntegrityError as exc:  # two people asked for the same name at once
        raise ValidationPlatformError("That username isn't available.") from exc
    return account


def _holding(queryset, field: str, name: str):
    """Rows whose JSON field has this name in it as a whole string."""
    as_written = {json.dumps(name), json.dumps(name, ensure_ascii=False)}
    match = models.Q()
    for text in as_written:
        match |= models.Q(_text__contains=text)
    return queryset.annotate(_text=Cast(field, models.TextField())).filter(match)


def _rewrite_mentions(account, old: str, new: str) -> None:
    from apps.departments.messaging.models import Message, MessageReport, ScheduledMessage

    token = re.compile(rf"(?<![\w@.])@{re.escape(old)}(?![A-Za-z0-9_-]|\.[A-Za-z0-9])", re.IGNORECASE)
    for m in _holding(Message.objects.all(), "mentions", old).only("id", "body", "mentions").iterator():
        if old in m.mentions:
            Message.objects.filter(id=m.id).update(
                mentions=sorted({new if n == old else n for n in m.mentions}), body=token.sub(f"@{new}", m.body))
    waiting = ScheduledMessage.objects.filter(status="pending", body__icontains=f"@{old}",
                                              conversation__members__account=account).distinct()
    for s in waiting:
        ScheduledMessage.objects.filter(id=s.id).update(body=token.sub(f"@{new}", s.body))
    MessageReport.objects.filter(snapshot_author=old).update(snapshot_author=new)


def _rewrite_histories(old: str, new: str) -> None:
    for model in apps.get_models():
        for field in model._meta.concrete_fields:
            if field.name not in HISTORY_FIELDS or not isinstance(field, models.JSONField):
                continue
            for pk, rows in _holding(model._base_manager.all(), field.name, old).values_list("pk", field.name):
                if isinstance(rows, list):
                    renamed = [{**r, "by": new} if isinstance(r, dict) and r.get("by") == old else r for r in rows]
                    if renamed != rows:
                        model._base_manager.filter(pk=pk).update(**{field.name: renamed})
