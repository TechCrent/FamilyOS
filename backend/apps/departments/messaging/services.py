"""D10 conversation access and operations (Phase 1).

Only current members of a conversation can read or post in it. No
permission, role or family position overrides that (§12.1, §12.3) -
exceptional access belongs to the audited emergency-access process (D13).
Message content is never put in the shared search index or the family
activity feed, and notifications carry no message text.
"""

from __future__ import annotations

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.authz.services import has_active_membership
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import Conversation, ConversationMember, MembershipEvent, Message

MAX_MESSAGE_CHARS = 10_000
MAX_GROUP_MEMBERS = 500
Role = ConversationMember.Role


# ---- access ------------------------------------------------------------------------


# The administrator view: family-wide, branch and household conversations are public to the
# console. Custom groups and one-to-one chats are private to their members; the
# console reads them only under a read-only private-access grant.
PUBLIC_CATEGORIES = {Conversation.Category.FAMILY, Conversation.Category.BRANCH, Conversation.Category.HOUSEHOLD}


def is_public(conversation) -> bool:
    return conversation.kind == Conversation.Kind.GROUP and conversation.category in PUBLIC_CATEGORIES


def is_observer(member) -> bool:
    """A read-only view of a conversation the console isn't a member of."""
    return bool(getattr(member, "observer", False))


def history_start(member):
    """Where this member's view of the conversation starts; None means from the beginning. The console
    reading a chat starts where its read-only view does. Every check of "could they see this message"
    goes through here (group-history plan)."""
    if is_observer(member):
        return member.joined_at
    return member.sees_history_from


def _observer(conversation, account):
    """An unsaved membership that reads and can't write. A public conversation reads from the
    start; a private one shared by a member only from where that member's own view starts."""
    start = conversation.created_at
    if not is_public(conversation):
        from apps.platform.authz.private_access import granting_subjects

        subjects = granting_subjects(account=account, family_group=conversation.family_group, object_type="Conversation",
                                     object_id=conversation.id)
        starts = [m.sees_history_from or conversation.created_at
                  for m in ConversationMember.objects.filter(conversation=conversation, account__person__in=subjects)]
        start = min(starts) if starts else timezone.now()
    member = ConversationMember(conversation=conversation, account=account, role=Role.MEMBER, joined_at=start)
    member.observer = True
    return member


def _console_may_read(account, conversation) -> bool:
    from apps.surfaces.console import manages_family

    if not manages_family(account, conversation.family_group):
        return False
    if is_public(conversation):
        return True
    from apps.platform.authz.private_access import granted_object_ids, record_private_access_use

    granted = granted_object_ids(
        account=account, family_group=conversation.family_group, object_type="Conversation",
        object_ids=[str(conversation.id)], action="view",
    )
    if granted:
        record_private_access_use(
            account=account, family_group=conversation.family_group, object_type="Conversation",
            object_ids=granted, action="view",
        )
    return bool(granted)


def _in_family(account, family_group) -> bool:
    """A family member, or a Family Circle person whose messages are on (circle plan §6a)."""
    if has_active_membership(person=account.person, family_group=family_group):
        return True
    from apps.departments.circle.services import messages_on

    return messages_on(account, family_group)


def _is_circle(account) -> bool:
    return getattr(account, "realm", "family") == "outside"


# Circle people never join the family's own chats: family-wide, branch, household or siblings (circle plan §6a).
CIRCLE_CLOSED_CATEGORIES = {"family", "branch", "household", "siblings"}


def membership(*, account, conversation):
    """The account's current membership, or None. Also requires current
    membership of the family group. The console gets a read-only observer
    for conversations it may read without being a member."""
    if not _in_family(account, conversation.family_group):
        return None
    member = ConversationMember.objects.filter(
        conversation=conversation, account=account, left_at__isnull=True
    ).first()
    if member is None and _console_may_read(account, conversation):
        return _observer(conversation, account)
    return member


def get_conversation(*, account, conversation_id, family_group, write=False):
    """The conversation and the caller's membership.

    `write=True` refuses a read-only observer; `write="post"` lets the console
    join a public conversation openly and post there.
    """
    try:
        conv = Conversation.objects.get(id=conversation_id, family_group=family_group)
    except (Conversation.DoesNotExist, ValueError) as exc:
        raise PermissionDeniedError("Conversation not found.") from exc
    member = membership(account=account, conversation=conv)
    if member is None:
        raise PermissionDeniedError("Conversation not found.")
    if write and is_observer(member):
        if write == "post" and is_public(conv):
            member = _console_join(conv, account)
        else:
            raise PermissionDeniedError(
                "You can read this conversation but not change it."
                if is_public(conv) else "Access to a private conversation is read-only."
            )
    return conv, member


def _console_join(conv, account):
    """The console joins a public conversation openly, to post there."""
    _require_open(conv)
    member, _ = ConversationMember.objects.update_or_create(
        conversation=conv, account=account, left_at__isnull=True,
        defaults={"role": Role.ADMIN, "joined_at": timezone.now()},
    )
    _system(conv, f"{_name(account)} joined the conversation.")
    _audit(conv, account, "member_joined", f"{_name(account)} joined to post", after={"username": account.username})
    return member


def my_conversations(*, account, family_group, include_archived=False):
    if not _in_family(account, family_group):
        return []
    rows = (
        ConversationMember.objects.filter(
            account=account, left_at__isnull=True, conversation__family_group=family_group
        )
        .select_related("conversation")
        .order_by("-conversation__last_message_at", "-conversation__created_at")
    )
    out = []
    for m in rows:
        if m.conversation.status == Conversation.Status.ARCHIVED and not include_archived:
            continue
        out.append((m.conversation, m))
    from apps.surfaces.console import manages_family

    if manages_family(account, family_group):
        # The administrator view: every public conversation, and private ones under a grant.
        seen = {c.id for c, _ in out}
        others = Conversation.objects.filter(family_group=family_group).exclude(id__in=seen)
        if not include_archived:
            others = others.exclude(status=Conversation.Status.ARCHIVED)
        for conv in others.order_by("-last_message_at", "-created_at"):
            if _console_may_read(account, conv):
                out.append((conv, _observer(conv, account)))
    return out


def _visible_messages(conv, member):
    qs = conv.messages.all()
    start = history_start(member)
    if start is not None:
        qs = qs.filter(created_at__gte=start)
    return qs


def unread_count(conv, member) -> int:
    # System notices ("Ada added Kofi") are not counted as unread messages.
    qs = _visible_messages(conv, member).filter(kind__in=[Message.Kind.TEXT, Message.Kind.AI]).exclude(author=member.account)
    if member.last_read_at:
        qs = qs.filter(created_at__gt=member.last_read_at)
    return qs.count()


def list_messages(*, account, conversation, member, before=None, limit=50):
    limit = max(1, min(int(limit or 50), 200))
    qs = _visible_messages(conversation, member).select_related("author")
    if before is not None:
        qs = qs.filter(created_at__lt=before)
    page = list(qs.order_by("-created_at")[:limit])
    page.reverse()
    return page


def read_by(message, conversation) -> list[str]:
    """Usernames of other current members who have read up to this message, counting only those who
    could see it. Sending is not delivery or reading (§5.3, §27 rule 7)."""
    qs = conversation.members.filter(left_at__isnull=True, last_read_at__gte=message.created_at).exclude(account_id=message.author_id)
    qs = qs.filter(Q(sees_history_from__isnull=True) | Q(sees_history_from__lte=message.created_at))
    return [m.account.username for m in qs.select_related("account")]


# ---- helpers -----------------------------------------------------------------------


def _audit(conv, actor, action, summary, after=None):
    # Audit records describe what happened, never message content.
    record_audit(
        department="D10",
        action=action,
        summary=summary,
        actor=actor,
        family_group=conv.family_group,
        object_type="Conversation",
        object_id=str(conv.id),
        after=after,
    )


def _system(conv, text):
    Message.objects.create(conversation=conv, author=None, kind=Message.Kind.SYSTEM, body=text)


def _name(account):
    from apps.surfaces.console import actor_label

    if getattr(account, "is_console_holder", False):
        return actor_label(account)
    person = getattr(account, "person", None)
    return (getattr(person, "preferred_name", "") or getattr(person, "legal_name", "") or account.username)


def _require_member_of_family(account, family_group):
    if not _in_family(account, family_group):
        raise ValidationPlatformError(f"{account.username} is not a member of this family group.")


def _require_admin(member):
    if member is None or member.role != Role.ADMIN:
        raise PermissionDeniedError("Only conversation administrators can do that.")


def _require_open(conv):
    if conv.status != Conversation.Status.ACTIVE:
        raise ValidationPlatformError("This conversation is closed or archived.")


# ---- conversations -----------------------------------------------------------------


def direct_conversation(*, account, family_group, other):
    """The one-to-one conversation between two members, created on first use."""
    _require_member_of_family(account, family_group)
    if other.id == account.id:
        raise ValidationPlatformError("You can't start a conversation with yourself.")
    _require_member_of_family(other, family_group)
    if _is_circle(account) or _is_circle(other):
        # One-to-one with the Family Circle person's own connections only (circle plan §6a).
        from apps.departments.circle.services import connected_accounts

        circle, family = (account, other) if _is_circle(account) else (other, account)
        if _is_circle(family) or family.id not in {a.id for a in connected_accounts(circle, family_group)}:
            raise PermissionDeniedError("You can't start a conversation with this person.")
    key = ":".join(sorted([str(account.id), str(other.id)]))
    existing = Conversation.objects.filter(family_group=family_group, kind=Conversation.Kind.DIRECT, direct_key=key).first()
    if existing:
        return existing
    now = timezone.now()
    try:
        with transaction.atomic():
            conv = Conversation.objects.create(
                family_group=family_group, kind=Conversation.Kind.DIRECT, created_by=account, direct_key=key
            )
            for acc in (account, other):
                ConversationMember.objects.create(conversation=conv, account=acc, role=Role.MEMBER, joined_at=now)
                MembershipEvent.objects.create(conversation=conv, account=acc, action=MembershipEvent.Action.JOINED, by=account)
    except IntegrityError:
        return Conversation.objects.get(family_group=family_group, kind=Conversation.Kind.DIRECT, direct_key=key)
    _audit(conv, account, "conversation.created", "One-to-one conversation started")
    return conv


def create_group(
    *,
    account,
    family_group,
    title: str,
    members=(),
    category: str = Conversation.Category.CUSTOM,
    description: str = "",
    history_visible_to_new_members: bool = True,
):
    _require_member_of_family(account, family_group)
    if _is_circle(account):
        raise PermissionDeniedError("You can't start a group here.")
    title = (title or "").strip()
    if not title:
        raise ValidationPlatformError("A group needs a name.")
    try:
        category = Conversation.Category(category or Conversation.Category.CUSTOM).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown group category.") from exc
    others = {m.id: m for m in members if m.id != account.id}
    if len(others) + 1 > MAX_GROUP_MEMBERS:
        raise ValidationPlatformError(f"A group can have at most {MAX_GROUP_MEMBERS} members.")
    for other in others.values():
        _require_member_of_family(other, family_group)
        if _is_circle(other) and category in CIRCLE_CLOSED_CATEGORIES:
            raise ValidationPlatformError(f"{other.username} can't be in this kind of family chat.")
    now = timezone.now()
    with transaction.atomic():
        conv = Conversation.objects.create(
            family_group=family_group,
            kind=Conversation.Kind.GROUP,
            category=category,
            title=title[:255],
            description=description or "",
            created_by=account,
            history_visible_to_new_members=bool(history_visible_to_new_members),
        )
        ConversationMember.objects.create(conversation=conv, account=account, role=Role.ADMIN, joined_at=now)
        MembershipEvent.objects.create(conversation=conv, account=account, action=MembershipEvent.Action.JOINED, by=account)
        for other in others.values():
            ConversationMember.objects.create(conversation=conv, account=other, role=Role.MEMBER, joined_at=now)
            MembershipEvent.objects.create(conversation=conv, account=other, action=MembershipEvent.Action.ADDED, by=account)
        _system(conv, f"{_name(account)} created the group “{conv.title}”.")
    _audit(conv, account, "conversation.created", f"Group created: {conv.title}", {"members": len(others) + 1})
    return conv


def update_group(*, account, conversation, member, changes: dict):
    if conversation.kind != Conversation.Kind.GROUP:
        raise ValidationPlatformError("One-to-one conversations have no settings to change.")
    # The name and description follow the group's "who can edit the group" setting; anything else is for admins.
    info_only = set(changes) <= {"title", "description"}
    if not (info_only and conversation.edit_info_policy == "everyone" and member is not None and member.left_at is None):
        _require_admin(member)
    diff = {}
    if "title" in changes:
        title = (changes["title"] or "").strip()[:255]
        if not title:
            raise ValidationPlatformError("A group needs a name.")
        if title != conversation.title:
            diff["title"] = [conversation.title, title]
            conversation.title = title
    if "description" in changes and (changes["description"] or "") != conversation.description:
        diff["description"] = True
        conversation.description = changes["description"] or ""
    if "history_visible_to_new_members" in changes:
        value = bool(changes["history_visible_to_new_members"])
        if value != conversation.history_visible_to_new_members:
            # Only people added from now on follow the new rule; members keep what they were given.
            diff["history_visible_to_new_members"] = [conversation.history_visible_to_new_members, value]
            conversation.history_visible_to_new_members = value
    if diff:
        conversation.save()
        if "title" in diff:
            _system(conversation, f"{_name(account)} renamed the group to “{conversation.title}”.")
        if "history_visible_to_new_members" in diff:
            _system(conversation, f"{_name(account)} {'let' if conversation.history_visible_to_new_members else 'stopped'} "
                                  f"new members {'see' if conversation.history_visible_to_new_members else 'seeing'} earlier messages.")
        _audit(conversation, account, "conversation.updated", "Group settings changed", {"changed": sorted(diff)})
    return conversation


def set_status(*, account, conversation, member, status: str):
    if conversation.kind == Conversation.Kind.GROUP:
        _require_admin(member)
    elif status == Conversation.Status.CLOSED:
        raise ValidationPlatformError("One-to-one conversations can be archived, not closed.")
    try:
        status = Conversation.Status(status).value
    except ValueError as exc:
        raise ValidationPlatformError("Unknown status.") from exc
    # A one-to-one conversation is archived for both people; either may reopen it.
    old = conversation.status
    if old == status:
        return conversation
    conversation.status = status
    conversation.save()
    _system(conversation, f"{_name(account)} {'reopened' if status == 'active' else status} the conversation.")
    _audit(conversation, account, "conversation.status", f"Conversation {status}", {"status": [old, status]})
    return conversation


# ---- membership --------------------------------------------------------------------


def add_member(*, account, conversation, member, new_account, role: str = Role.MEMBER, share_history: bool | None = None):
    """`share_history`: whether they see earlier messages. Only when the group's rule allows it; when not
    said, family members get them and Family Circle people start from now on."""
    if conversation.kind != Conversation.Kind.GROUP:
        raise ValidationPlatformError("People can't be added to a one-to-one conversation.")
    # The group's "who can add members" setting; only admins ever add another admin.
    if conversation.add_members_policy != "everyone" or role == Role.ADMIN:
        _require_admin(member)
    elif member is None or member.left_at is not None:
        raise PermissionDeniedError("Only members of this group can add people to it.")
    _require_open(conversation)
    if _is_circle(account):
        raise PermissionDeniedError("You can't add people here.")
    _require_member_of_family(new_account, conversation.family_group)
    if _is_circle(new_account) and conversation.category in CIRCLE_CLOSED_CATEGORIES:
        raise ValidationPlatformError(f"{new_account.username} can't be in this kind of family chat.")
    try:
        role = Role(role).value
    except ValueError as exc:
        raise ValidationPlatformError("role must be admin or member.") from exc
    if conversation.members.filter(left_at__isnull=True).count() >= MAX_GROUP_MEMBERS:
        raise ValidationPlatformError(f"A group can have at most {MAX_GROUP_MEMBERS} members.")
    shares = conversation.history_visible_to_new_members
    if share_history and not shares:
        raise ValidationPlatformError("This group doesn't share earlier messages.")
    if share_history is None:
        share_history = shares and not _is_circle(new_account)
    now = timezone.now()
    start = None if share_history else now
    row, created = ConversationMember.objects.get_or_create(
        conversation=conversation, account=new_account, defaults={"role": role, "joined_at": now, "sees_history_from": start}
    )
    if not created:
        if row.left_at is None:
            raise ValidationPlatformError(f"{new_account.username} is already a member.")
        # Rejoining starts a new membership period.
        row.left_at, row.joined_at, row.role, row.last_read_at, row.sees_history_from = None, now, role, None, start
        row.save()
    MembershipEvent.objects.create(conversation=conversation, account=new_account, action=MembershipEvent.Action.ADDED, by=account,
                                   detail=role if share_history else f"{role}:from_now_on")
    # Members see how someone was added, where the group gives a choice.
    how = (" with earlier messages" if share_history else " from now on") if shares else ""
    _system(conversation, f"{_name(account)} added {_name(new_account)}{how}.")
    _audit(conversation, account, "conversation.member_added", "Member added",
           {"account": new_account.username, "role": role, "earlier_messages": bool(share_history)})
    return row


def _admins_left_after(conversation, leaving_account_id):
    return conversation.members.filter(left_at__isnull=True, role=Role.ADMIN).exclude(account_id=leaving_account_id).exists()


def _others_remain(conversation, leaving_account_id):
    return conversation.members.filter(left_at__isnull=True).exclude(account_id=leaving_account_id).exists()


def remove_member(*, account, conversation, member, target_account):
    """Admins remove others; anyone may leave. Messages they wrote stay."""
    if conversation.kind != Conversation.Kind.GROUP:
        raise ValidationPlatformError("You can't leave or remove people from a one-to-one conversation; archive it instead.")
    leaving = target_account.id == account.id
    if not leaving:
        _require_admin(member)
    row = conversation.members.filter(account=target_account, left_at__isnull=True).first()
    if row is None:
        raise ValidationPlatformError("That person is not a member.")
    if (
        row.role == Role.ADMIN
        and not _admins_left_after(conversation, target_account.id)
        and _others_remain(conversation, target_account.id)
    ):
        raise ValidationPlatformError("Make someone else an administrator first.")
    row.left_at = timezone.now()
    row.save()
    action = MembershipEvent.Action.LEFT if leaving else MembershipEvent.Action.REMOVED
    MembershipEvent.objects.create(conversation=conversation, account=target_account, action=action, by=account)
    _system(
        conversation,
        f"{_name(account)} left." if leaving else f"{_name(account)} removed {_name(target_account)}.",
    )
    _audit(conversation, account, f"conversation.member_{action}", f"Member {action}", {"account": target_account.username})


def set_role(*, account, conversation, member, target_account, role: str):
    _require_admin(member)
    try:
        role = Role(role).value
    except ValueError as exc:
        raise ValidationPlatformError("role must be admin or member.") from exc
    row = conversation.members.filter(account=target_account, left_at__isnull=True).first()
    if row is None:
        raise ValidationPlatformError("That person is not a member.")
    if row.role == role:
        return row
    if role == Role.MEMBER and not _admins_left_after(conversation, target_account.id):
        raise ValidationPlatformError("A group needs at least one administrator.")
    row.role = role
    row.save()
    MembershipEvent.objects.create(conversation=conversation, account=target_account, action=MembershipEvent.Action.ROLE_CHANGED, by=account, detail=role)
    _audit(conversation, account, "conversation.role_changed", "Member role changed", {"account": target_account.username, "role": role})
    return row


# ---- messages ----------------------------------------------------------------------


def send_message(*, account, conversation, member, body: str, client_id: str = ""):
    """Phase 1 entry point, kept for existing callers: now goes through the
    Phase 2 rules (posting policy, posting restrictions)."""
    from .features import post_message

    return post_message(account=account, conversation=conversation, member=member, body=body, client_id=client_id)


def _notify(conversation, sender):
    from apps.platform.notifications.services import create_notification

    where = conversation.title or "a one-to-one conversation"
    for m in conversation.members.filter(left_at__isnull=True, muted=False).exclude(account=sender).select_related("account"):
        if _is_circle(m.account) and not _in_family(m.account, conversation.family_group):
            continue  # a Circle person whose messages are off can't open the chat, so isn't told about it
        create_notification(
            recipient=m.account,
            department="D10",
            title=f"New message from {_name(sender)} in {where}",
            family_group=conversation.family_group,
            locked_preview="New message",
            source_object_type="Conversation",
            source_object_id=str(conversation.id),
        )


def mark_read(*, conversation, member, up_to=None):
    if is_observer(member):
        return member  # reading as an observer leaves no trace in the conversation
    when = up_to or timezone.now()
    if member.last_read_at is None or when > member.last_read_at:
        member.last_read_at = when
        member.save(update_fields=["last_read_at", "updated_at"])
    return member


def set_muted(*, member, muted: bool):
    member.muted = bool(muted)
    member.save(update_fields=["muted", "updated_at"])
    return member


def visible_conversation_ids(*, account, family_group, object_ids):
    if not _in_family(account, family_group):
        return []
    ids = [
        str(i)
        for i in ConversationMember.objects.filter(
            account=account,
            left_at__isnull=True,
            conversation__family_group=family_group,
            conversation_id__in=object_ids,
        ).values_list("conversation_id", flat=True)
    ]
    from apps.surfaces.console import manages_family

    if manages_family(account, family_group):
        # Public conversations; grants are added by the visibility layer itself.
        ids += [
            str(c.id) for c in Conversation.objects.filter(family_group=family_group, id__in=object_ids).exclude(id__in=ids)
            if is_public(c)
        ]
    return ids
