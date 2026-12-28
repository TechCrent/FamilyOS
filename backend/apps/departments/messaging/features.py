"""D10 Phase 2: replies, editing and retraction, reactions, pins, bookmarks,
announcements with acknowledgement and scheduling, polls, D11 attachments,
reports and moderation, search.

The Phase 1 rule still holds everywhere: only current members of a
conversation can read or act in it. Moderators who aren't members see only
the preserved text of a reported message, nothing else (§14.3).
"""

from __future__ import annotations

import datetime
import re

from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from apps.platform.authz.record_visibility import can_view_record
from apps.platform.authz.services import has_permission
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from .models import (
    Conversation,
    ConversationMember,
    Message,
    MessageAck,
    MessageAttachment,
    MessageBookmark,
    MessagePin,
    MessageReaction,
    MessageReport,
    MessageVersion,
    Poll,
    PollVote,
    ScheduledMessage,
)
from .services import MAX_MESSAGE_CHARS, Role, _audit, _in_family, _is_circle, _name, _require_admin, _require_open, _visible_messages

REACTIONS = ["👍", "❤️", "😂", "😮", "🙏", "🎉"]
PERM_MODERATE = "d10.moderation.review"
EXTERNAL = ["in_app", "email", "push"]
M = Message.Kind


def _clean(body: str) -> str:
    body = (body or "").strip()
    if not body:
        raise ValidationPlatformError("A message can't be empty.")
    if len(body) > MAX_MESSAGE_CHARS:
        raise ValidationPlatformError(f"Messages can be at most {MAX_MESSAGE_CHARS} characters.")
    return body


def _touch(message: Message) -> None:
    """Mark a message as changed, so open chats pick it up on their next live check (a reaction taken
    back, a pin, a vote or an acknowledgement changes nothing on the message row itself)."""
    Message.objects.filter(pk=message.pk).update(updated_at=timezone.now())


def _message_in(conversation, member, message_id) -> Message:
    msg = _visible_messages(conversation, member).filter(id=message_id).first() if message_id else None
    if msg is None:
        raise PermissionDeniedError("Message not found.")
    return msg


def can_post(conversation, member) -> bool:
    if member is None or not member.can_post:
        return False
    return conversation.posting_policy != "admins" or member.role == Role.ADMIN


def _check_can_post(conversation, member):
    if member is None:
        raise PermissionDeniedError("Conversation not found.")
    _require_open(conversation)
    if not member.can_post:
        raise PermissionDeniedError("You can't post here at the moment." +
                                    (f" ({member.posting_restriction_reason})" if member.posting_restriction_reason else ""))
    if conversation.posting_policy == "admins" and member.role != Role.ADMIN:
        raise PermissionDeniedError("Only administrators post in this announcement channel.")


def _notify_members(conversation, sender, title, *, preview="New message", ack=False, exclude_muted=True, only=None, tag="", metadata=None,
                    says="", sender_name=""):
    """`says` is what a phone notice says beside the sender's name ("Mentioned you"), never the message itself."""
    from apps.platform.notifications.services import create_notification

    group = conversation.title if conversation.kind == Conversation.Kind.GROUP else ""
    metadata = {**(metadata or {}), "message": {"sender": sender_name or _name(sender), "group": group, "says": says or preview}}
    qs = conversation.members.filter(left_at__isnull=True).exclude(account=sender).select_related("account")
    if exclude_muted:
        qs = qs.filter(muted=False)
    for m in qs:
        if only is not None and m.account_id not in only:
            continue
        if _is_circle(m.account) and not _in_family(m.account, conversation.family_group):
            continue  # a Circle person whose messages are off can't open the chat, so isn't told about it
        create_notification(recipient=m.account, department="D10", title=title[:255], family_group=conversation.family_group,
                            locked_preview=preview, source_object_type="Conversation", source_object_id=str(conversation.id),
                            requires_acknowledgement=ack, priority="high" if ack else "normal",
                            channels=EXTERNAL if ack else None, tag=tag, metadata=metadata)


MENTION = re.compile(r"(?<![\w@.])@([A-Za-z0-9][A-Za-z0-9_.\-]*)")


def can_mention_everyone(conversation, member) -> bool:
    """The group's "who can use @all" setting; never in one-to-one chats."""
    if conversation.kind != Conversation.Kind.GROUP or member is None:
        return False
    policy = conversation.mention_everyone_policy
    return policy == "everyone" or (policy == "admins" and member.role == Role.ADMIN)


def find_mentions(conversation, member, account, body: str):
    """The members a message @mentions, and whether it's @all (and allowed). @everyone, its older name, still works.

    Only current members count: mentioning anyone else is plain text, so a mention never
    tells someone about a conversation they aren't in. The author is never mentioned.
    """
    names = {m.group(1).rstrip(".-").lower() for m in MENTION.finditer(body or "")}
    if not names:
        return set(), False
    everyone = "everyone" in names and can_mention_everyone(conversation, member)
    members = conversation.members.filter(left_at__isnull=True).exclude(account=account).select_related("account")
    return {m.account for m in members if m.account.username.lower() in names}, everyone


def post_message(*, account, conversation, member, body: str, client_id="", reply_to_id=None, announcement=False,
                 requires_ack=False, expires_at=None, document_ids=(), poll=None) -> Message:
    _check_can_post(conversation, member)
    client_id = (client_id or "").strip()[:64]
    if client_id:
        existing = Message.objects.filter(conversation=conversation, author=account, client_id=client_id).first()
        if existing:
            return existing
    reply_to = _message_in(conversation, member, reply_to_id) if reply_to_id else None
    if (announcement or requires_ack) and member.role != Role.ADMIN:
        raise PermissionDeniedError("Only administrators post announcements.")
    kind = M.POLL if poll else (M.ANNOUNCEMENT if announcement or requires_ack else M.TEXT)
    if poll:
        question = (poll.get("question") or "").strip()
        options = [str(o).strip()[:120] for o in (poll.get("options") or []) if str(o).strip()]
        if not question or not 2 <= len(options) <= 10 or len(set(options)) != len(options):
            raise ValidationPlatformError("A poll needs a question and 2 to 10 different options.")
        body = body or question
    docs = [str(d) for d in (document_ids or [])][:10]
    # A photo or file may go without a caption.
    body = _clean(body) if not docs or (body or "").strip() else ""
    for doc in docs:
        if not can_view_record(account=account, family_group=conversation.family_group, object_type="Document", object_id=doc):
            from .chat_files import own_upload_for

            # A Family Circle person has no Documents: the file they just uploaded into this chat is theirs to send.
            if not own_upload_for(account, conversation, doc):
                raise ValidationPlatformError("You can only attach documents you can open yourself.")
    if expires_at is not None and expires_at <= timezone.now():
        raise ValidationPlatformError("The expiry must be in the future.")
    mentioned, everyone = find_mentions(conversation, member, account, body)
    with transaction.atomic():
        msg = Message.objects.create(conversation=conversation, author=account, body=body, client_id=client_id, kind=kind,
                                     reply_to=reply_to, requires_ack=bool(requires_ack), expires_at=expires_at,
                                     mentions=sorted(a.username for a in mentioned), mentions_everyone=everyone)
        for doc in docs:
            MessageAttachment.objects.create(message=msg, document_id=doc)
        if poll:
            closes = poll.get("closes_at")
            Poll.objects.create(message=msg, question=question[:255], options=options, multiple=bool(poll.get("multiple")),
                                anonymous=bool(poll.get("anonymous")), closes_at=closes or None)
        conversation.last_message_at = msg.created_at
        conversation.save(update_fields=["last_message_at", "updated_at"])
        from .chat import unarchive_on_new_message

        unarchive_on_new_message(conversation, account.id)
        member.last_read_at = msg.created_at
        member.save(update_fields=["last_read_at", "updated_at"])
    from .chat import stop_typing

    stop_typing(conversation, account)  # their message is here: they're no longer "typing"
    where = conversation.title or "a one-to-one conversation"
    if kind == M.ANNOUNCEMENT:
        # Announcements reach muted members too: that's what a channel is for.
        _notify_members(conversation, account, f"Announcement in {where}" + (", please acknowledge" if requires_ack else ""),
                        preview="New announcement", ack=requires_ack, exclude_muted=False, metadata={"message_id": str(msg.id)})
    else:
        # Mentioned people are told they were mentioned (even in a muted conversation), not twice.
        told = {a.id for a in mentioned}
        if everyone:
            told |= set(conversation.members.filter(left_at__isnull=True).exclude(account=account).values_list("account_id", flat=True))
        others = set(conversation.members.filter(left_at__isnull=True).exclude(account=account).values_list("account_id", flat=True)) - told
        if others:
            _notify_members(conversation, account, f"New message from {_name(account)} in {where}", only=others)
        if everyone:
            # The tag is set, not guessed from the title (a group called "Elders vote" isn't a vote).
            _notify_members(conversation, account, f"{_name(account)} mentioned you (@all) in {where}", exclude_muted=False,
                            only=told - {a.id for a in mentioned}, tag="mentions", says="Mentioned everyone", metadata={"message_id": str(msg.id)})
        if mentioned:
            _notify_members(conversation, account, f"{_name(account)} mentioned you in {where}", exclude_muted=False,
                            only={a.id for a in mentioned}, tag="mentions", says="Mentioned you", metadata={"message_id": str(msg.id)})
        if reply_to and reply_to.author_id in told:
            reply_to = None  # already told
        if reply_to and reply_to.author_id and reply_to.author_id != account.id:
            muted = conversation.members.filter(account_id=reply_to.author_id, muted=True).exists()
            if muted:  # a direct reply still reaches you in a muted conversation
                _notify_members(conversation, account, f"{_name(account)} replied to you in {where}", exclude_muted=False,
                                only={reply_to.author_id}, says="Replied to you")
    return msg


def schedule_announcement(*, account, conversation, member, body, publish_at, requires_ack=False, expires_at=None) -> ScheduledMessage:
    _check_can_post(conversation, member)
    _require_admin(member)
    if publish_at <= timezone.now():
        raise ValidationPlatformError("Schedule it for a future time, or post it now.")
    if expires_at and expires_at <= publish_at:
        raise ValidationPlatformError("It would expire before it's published.")
    item = ScheduledMessage.objects.create(conversation=conversation, author=account, body=_clean(body), requires_ack=bool(requires_ack),
                                           expires_at=expires_at, publish_at=publish_at)
    _audit(conversation, account, "announcement_scheduled", f"Announcement scheduled for {publish_at:%d %b %H:%M}")
    return item


def publish_due(now=None) -> int:
    now = now or timezone.now()
    done = 0
    for item in ScheduledMessage.objects.filter(status="pending", publish_at__lte=now).select_related("conversation", "author"):
        member = ConversationMember.objects.filter(conversation=item.conversation, account=item.author, left_at__isnull=True).first()
        if member is None or member.role != Role.ADMIN or item.conversation.status != Conversation.Status.ACTIVE:
            item.status = "cancelled"  # the author lost the right to publish here meanwhile
            item.save(update_fields=["status", "updated_at"])
            continue
        msg = post_message(account=item.author, conversation=item.conversation, member=member, body=item.body, announcement=True,
                           requires_ack=item.requires_ack, expires_at=item.expires_at if item.expires_at and item.expires_at > now else None)
        item.status, item.message = "published", msg
        item.save(update_fields=["status", "message", "updated_at"])
        done += 1
    return done


def cancel_scheduled(*, account, member, item: ScheduledMessage) -> None:
    _require_admin(member)
    if item.status != "pending":
        raise ValidationPlatformError("It has already been published or cancelled.")
    item.status = "cancelled"
    item.save(update_fields=["status", "updated_at"])


def edit_message(*, account, conversation, member, message: Message, body: str) -> Message:
    if message.author_id != account.id:
        raise PermissionDeniedError("You can only edit your own messages.")
    _require_open(conversation)
    if message.hidden or message.kind in (M.SYSTEM, M.POLL):
        raise ValidationPlatformError("This message can't be edited.")
    window = conversation.edit_window_minutes
    if window is not None and timezone.now() - message.created_at > datetime.timedelta(minutes=window):
        raise ValidationPlatformError(f"Messages can be edited for {window} minutes after sending in this conversation.")
    body = _clean(body)
    if body == message.body:
        return message
    # Mentions follow the edited text; people newly mentioned by the edit are told.
    mentioned, everyone = find_mentions(conversation, member, account, body)
    before = {u.lower() for u in (message.mentions or [])}
    added = {a.id for a in mentioned if a.username.lower() not in before}
    with transaction.atomic():
        MessageVersion.objects.create(message=message, body=message.body, replaced_by=account, reason="edited")
        message.body, message.edited_at = body, timezone.now()
        message.mentions, message.mentions_everyone = sorted(a.username for a in mentioned), everyone
        message.save(update_fields=["body", "edited_at", "mentions", "mentions_everyone", "updated_at"])
    if added:
        where = conversation.title or "a one-to-one conversation"
        _notify_members(conversation, account, f"{_name(account)} mentioned you in {where}", exclude_muted=False, only=added,
                        tag="mentions", says="Mentioned you", metadata={"message_id": str(message.id)})
    return message


def retract_message(*, account, conversation, member, message: Message) -> Message:
    """Take back your own message. Members then see "Message retracted"; the
    text is kept only as a version for authorised review (§5.2)."""
    if message.author_id != account.id:
        raise PermissionDeniedError("You can only retract your own messages.")
    if message.hidden:
        return message
    with transaction.atomic():
        MessageVersion.objects.create(message=message, body=message.body, replaced_by=account, reason="retracted")
        message.retracted_at = timezone.now()
        message.save(update_fields=["retracted_at", "updated_at"])
        MessagePin.objects.filter(message=message).delete()
    _audit(conversation, account, "message_retracted", "A message was retracted by its author")
    return message


def react(*, account, conversation, member, message: Message, emoji: str) -> bool:
    """Toggle a reaction. Reactions never notify anyone (§6.1)."""
    if emoji not in REACTIONS:
        raise ValidationPlatformError("Choose one of the standard reactions.")
    if message.hidden or message.kind == M.SYSTEM:
        raise ValidationPlatformError("You can't react to that.")
    existing = MessageReaction.objects.filter(message=message, account=account, emoji=emoji).first()
    if existing:
        existing.delete()
        _touch(message)
        return False
    MessageReaction.objects.create(message=message, account=account, emoji=emoji)
    _touch(message)
    return True


def pin(*, account, conversation, member, message: Message, pinned: bool, expires_at=None):
    _require_admin(member)
    if pinned:
        if message.hidden:
            raise ValidationPlatformError("A retracted or removed message can't be pinned.")
        MessagePin.objects.update_or_create(message=message, defaults={"conversation": conversation, "pinned_by": account,
                                                                         "expires_at": expires_at})
    else:
        MessagePin.objects.filter(message=message).delete()
    _touch(message)
    _audit(conversation, account, "message_pinned" if pinned else "message_unpinned", "Pinned messages changed")


def bookmark(*, account, message: Message) -> bool:
    existing = MessageBookmark.objects.filter(message=message, account=account).first()
    if existing:
        existing.delete()
        return False
    MessageBookmark.objects.create(message=message, account=account)
    return True


def acknowledge_from_notification(notification, account) -> None:
    """Acknowledging an announcement's notice acknowledges the announcement too."""
    message_id = (notification.metadata or {}).get("message_id")
    if notification.source_object_type != "Conversation" or not message_id:
        return
    message = Message.objects.filter(id=message_id, conversation_id=notification.source_object_id, requires_ack=True).first()
    if message is None:
        return
    ack, made = MessageAck.objects.get_or_create(message=message, account=account)
    if made:
        _touch(message)


def acknowledge(*, account, conversation, member, message: Message) -> MessageAck:
    if not message.requires_ack:
        raise ValidationPlatformError("This message doesn't ask for acknowledgement.")
    ack, made = MessageAck.objects.get_or_create(message=message, account=account)
    if made:
        _touch(message)
    return ack


def vote(*, account, conversation, member, message: Message, options: list[int]) -> Poll:
    poll = getattr(message, "poll", None)
    if poll is None:
        raise ValidationPlatformError("That isn't a poll.")
    if poll.closes_at and poll.closes_at <= timezone.now():
        raise ValidationPlatformError("This poll has closed.")
    chosen = sorted({int(o) for o in options})
    if not chosen or any(not 0 <= o < len(poll.options) for o in chosen):
        raise ValidationPlatformError("Choose from the poll's options.")
    if len(chosen) > 1 and not poll.multiple:
        raise ValidationPlatformError("Choose one option.")
    with transaction.atomic():
        PollVote.objects.filter(poll=poll, account=account).delete()
        PollVote.objects.bulk_create([PollVote(poll=poll, account=account, option=o) for o in chosen])
    _touch(message)
    return poll


def poll_results(poll: Poll, account) -> dict:
    counts = dict(poll.votes.values_list("option").annotate(n=Count("id")))
    mine = list(poll.votes.filter(account=account).values_list("option", flat=True))
    closed = bool(poll.closes_at and poll.closes_at <= timezone.now())
    rows = []
    for i, label in enumerate(poll.options):
        row = {"option": i, "label": label, "votes": counts.get(i, 0)}
        if not poll.anonymous:
            row["voters"] = list(poll.votes.filter(option=i).values_list("account__username", flat=True))
        rows.append(row)
    return {"question": poll.question, "multiple": poll.multiple, "anonymous": poll.anonymous, "closes_at": poll.closes_at,
            "closed": closed, "mine": mine, "results": rows, "voters": poll.votes.values("account").distinct().count(),
            "note": "An informal poll, not a family governance decision."}


# --- reports and moderation -------------------------------------------------------------


def report(*, account, conversation, member, message: Message, reason: str) -> MessageReport:
    reason = (reason or "").strip()
    if not reason:
        raise ValidationPlatformError("Say what's wrong with the message.")
    if message.author_id == account.id:
        raise ValidationPlatformError("You can retract your own message instead.")
    if message.kind == M.SYSTEM or message.moderated_at:
        raise ValidationPlatformError("This message can't be reported.")
    r = MessageReport.objects.create(message=message, reporter=account, reason=reason[:500], snapshot=message.body,
                                     snapshot_author=message.author.username if message.author_id else "")
    from apps.platform.notifications.services import create_notification

    for reviewer in reviewers(conversation):
        if reviewer.id != account.id and reviewer.id != message.author_id:
            create_notification(recipient=reviewer, department="D10", title="A message was reported for review",
                                family_group=conversation.family_group, locked_preview="Moderation needed",
                                source_object_type="MessageReport", source_object_id=str(r.id))
    _audit(conversation, account, "message_reported", "A message was reported")
    return r


def reviewers(conversation) -> list:
    """Conversation administrators, plus family moderators (d10.moderation.review)."""
    from apps.platform.authz.models import RoleAssignment

    admins = [m.account for m in conversation.members.filter(role=Role.ADMIN, left_at__isnull=True).select_related("account")]
    mods = {ra.account for ra in RoleAssignment.objects.filter(family_group=conversation.family_group,
                                                               role__permissions__code=PERM_MODERATE).select_related("account")}
    mods = [a for a in mods if has_permission(account=a, family_group=conversation.family_group, permission_code=PERM_MODERATE)]
    return list({a.id: a for a in admins + mods}.values())


def can_review(account, conversation) -> bool:
    return any(r.id == account.id for r in reviewers(conversation))


def visible_reports(*, account, family_group) -> list[MessageReport]:
    qs = MessageReport.objects.filter(message__conversation__family_group=family_group).select_related(
        "message__conversation", "reporter", "reviewed_by")
    return [r for r in qs if can_review(account, r.message.conversation)]


def remove_message(*, account, message: Message, reason: str) -> Message:
    """A moderator removes a message directly, without waiting for a report (finance plan, Part D6).
    Everyone then sees "Removed by a moderator" and the reason; its text is kept only as a version for
    review, and its files close with it (the chat-file rule leaves out removed messages)."""
    conversation = message.conversation
    if not can_review(account, conversation):
        raise PermissionDeniedError("You can't remove messages in this conversation.")
    if message.author_id == account.id:
        raise PermissionDeniedError("Delete your own message instead.")
    reason = (reason or "").strip()
    if not reason:
        raise ValidationPlatformError("Say why it's removed: the author is told.")
    if message.moderated_at:
        raise ValidationPlatformError("It's already been removed.")
    with transaction.atomic():
        MessageVersion.objects.create(message=message, body=message.body, replaced_by=account, reason="moderated")
        message.moderated_at, message.moderated_by, message.moderation_reason = timezone.now(), account, reason[:255]
        message.save(update_fields=["moderated_at", "moderated_by", "moderation_reason", "updated_at"])
        MessagePin.objects.filter(message=message).delete()
        MessageReport.objects.filter(message=message, status=MessageReport.Status.OPEN).update(
            status=MessageReport.Status.ACTIONED, reviewed_by=account, decision=reason[:500])
    _audit(conversation, account, "message_removed", "A message was removed by a moderator", after={"reason": reason})
    if message.author_id:
        from apps.platform.notifications.services import create_notification

        create_notification(recipient=message.author, department="D10", family_group=conversation.family_group,
                            title="A moderator removed one of your messages", body=reason[:500], locked_preview="A message was removed",
                            source_object_type="Conversation", source_object_id=str(conversation.id))
    return message


def decide_report(*, account, report_obj: MessageReport, remove: bool, decision: str) -> MessageReport:
    """Remove the message (with a reason the author is told) or dismiss the
    report. Every decision is recorded (§14.2)."""
    conversation = report_obj.message.conversation
    if not can_review(account, conversation):
        raise PermissionDeniedError("You can't review reports in this conversation.")
    if report_obj.message.author_id == account.id:
        raise PermissionDeniedError("Someone else must review a report about your own message.")
    decision = (decision or "").strip()
    if not decision:
        raise ValidationPlatformError("Record the reason for the decision.")
    if report_obj.status != MessageReport.Status.OPEN:
        raise ValidationPlatformError("This report has already been decided.")
    msg = report_obj.message
    with transaction.atomic():
        if remove and not msg.moderated_at:
            MessageVersion.objects.create(message=msg, body=msg.body, replaced_by=account, reason="moderated")
            msg.moderated_at, msg.moderated_by, msg.moderation_reason = timezone.now(), account, decision[:255]
            msg.save(update_fields=["moderated_at", "moderated_by", "moderation_reason", "updated_at"])
            MessagePin.objects.filter(message=msg).delete()
        report_obj.status = MessageReport.Status.ACTIONED if remove else MessageReport.Status.DISMISSED
        report_obj.reviewed_by, report_obj.decision = account, decision[:500]
        report_obj.save()
        MessageReport.objects.filter(message=msg, status=MessageReport.Status.OPEN).exclude(id=report_obj.id).update(
            status=report_obj.status, reviewed_by=account, decision=report_obj.decision)
    _audit(conversation, account, "report_decided", f"Report {'actioned' if remove else 'dismissed'}")
    from apps.platform.notifications.services import create_notification

    if remove and msg.author_id:
        create_notification(recipient=msg.author, department="D10", family_group=conversation.family_group,
                            title="One of your messages was removed by a moderator", body=f"Reason: {decision}",
                            locked_preview="Moderation notice", opens=("Conversation", conversation.id))
    create_notification(recipient=report_obj.reporter, department="D10", family_group=conversation.family_group,
                        title="Your report was reviewed", body="The message was removed." if remove else "No action was taken.",
                        locked_preview="Moderation notice", opens=("Conversation", conversation.id))
    return report_obj


def restrict_posting(*, account, conversation, member, target_account, allowed: bool, reason="") -> ConversationMember:
    _require_admin(member)
    target = conversation.members.filter(account=target_account, left_at__isnull=True).first()
    if target is None:
        raise ValidationPlatformError("They aren't in this conversation.")
    if target_account.id == account.id:
        raise ValidationPlatformError("You can't restrict yourself.")
    if not allowed and not (reason or "").strip():
        raise ValidationPlatformError("Give the reason; they'll see it.")
    target.can_post, target.posting_restriction_reason = bool(allowed), "" if allowed else reason.strip()[:255]
    target.save(update_fields=["can_post", "posting_restriction_reason", "updated_at"])
    _audit(conversation, account, "posting_restricted" if not allowed else "posting_restored",
           f"{target_account.username} {'may post again' if allowed else 'can no longer post'}")
    return target


def update_policy(*, account, conversation, member, posting_policy=None, edit_window_minutes="unchanged",
                  mention_everyone_policy=None, add_members_policy=None, edit_info_policy=None) -> Conversation:
    _require_admin(member)
    if conversation.kind == Conversation.Kind.DIRECT:
        raise ValidationPlatformError("One-to-one conversations don't have a posting policy.")
    if posting_policy is not None:
        if posting_policy not in ("everyone", "admins"):
            raise ValidationPlatformError("Everyone posts, or administrators only.")
        conversation.posting_policy = posting_policy
    # The group permissions, like WhatsApp's group settings.
    if mention_everyone_policy is not None:
        if mention_everyone_policy not in ("everyone", "admins", "nobody"):
            raise ValidationPlatformError("@all is for every member, administrators only, or no one.")
        conversation.mention_everyone_policy = mention_everyone_policy
    for field, value in (("add_members_policy", add_members_policy), ("edit_info_policy", edit_info_policy)):
        if value is not None:
            if value not in ("everyone", "admins"):
                raise ValidationPlatformError("Every member, or administrators only.")
            setattr(conversation, field, value)
    if edit_window_minutes != "unchanged":
        if edit_window_minutes is not None and not 0 <= int(edit_window_minutes) <= 10080:
            raise ValidationPlatformError("Editing is allowed for 0 to 10080 minutes, or always.")
        conversation.edit_window_minutes = None if edit_window_minutes is None else int(edit_window_minutes)
    conversation.save()
    _audit(conversation, account, "policy_changed", "Conversation posting/edit policy changed")
    return conversation


def search(*, conversation, member, q: str, limit=50) -> list[Message]:
    q = (q or "").strip()
    if len(q) < 2:
        raise ValidationPlatformError("Search for at least two characters.")
    return list(_visible_messages(conversation, member).filter(body__icontains=q, retracted_at__isnull=True,
                                                               moderated_at__isnull=True).select_related("author")
                .order_by("-created_at")[:limit])


def thread(*, conversation, member, message: Message) -> list[Message]:
    return list(_visible_messages(conversation, member).filter(reply_to=message).select_related("author").order_by("created_at"))
