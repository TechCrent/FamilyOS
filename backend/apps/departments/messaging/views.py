from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.response import Response
from apps.platform.common.paging import paged
from rest_framework.views import APIView

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import ValidationPlatformError
from apps.platform.identity.models import UserAccount

from django.db.models import Count, prefetch_related_objects
from django.utils import timezone

from apps.platform.authz.record_visibility import can_view_record
from apps.platform.common.exceptions import PermissionDeniedError

from . import features, services
from .models import Conversation, MessageReport, ScheduledMessage


def _reply_preview(m) -> dict:
    return {"id": str(m.id), "author": m.author.username if m.author_id else None,
            "snippet": "" if m.hidden else m.body[:140], "hidden": m.hidden}


def _reactions(m, account) -> list:
    counts: dict = {}
    for r in m.reactions.all():
        row = counts.setdefault(r.emoji, {"emoji": r.emoji, "count": 0, "mine": False})
        row["count"] += 1
        row["mine"] = row["mine"] or r.account_id == account.id
    return list(counts.values())


def _attachment(a, conv, account, docs=None, kinds=None) -> dict:
    """Seeing the message doesn't open the document (§16): its name shows only
    to people who may open it in D11. `docs` is the reader's visible documents by id, worked out once
    per request by _prefetch; without it, this one attachment is checked on its own."""
    from apps.departments.documents.models import Document

    if docs is not None:
        doc = docs.get(str(a.document_id))
        ok = doc is not None
    elif services._is_circle(account):
        from .chat_files import opens_through_chat

        doc = opens_through_chat(account, conv, [a.document_id]).get(str(a.document_id))
        ok = doc is not None
    else:
        ok = can_view_record(account=account, family_group=conv.family_group, object_type="Document", object_id=str(a.document_id))
        doc = Document.objects.filter(id=a.document_id).select_related("file").first() if ok else None
    out = {"id": str(a.id), "document_id": str(a.document_id) if ok else None, "title": getattr(doc, "title", None) if ok else None,
           "accessible": bool(ok and doc)}
    if ok and doc:
        # Enough for the phone to draw a photo or a file with its type and size.
        out.update({"filename": doc.file.original_filename, "content_type": doc.file.content_type, "size_bytes": doc.file.size_bytes,
                    # How it was sent into this chat: "photo", "file" (kept as it was) or "voice_note".
                    "sent_as": (kinds or {}).get(str(a.document_id))})
    return out


def _reader_docs(account, conv, messages) -> dict:
    """The documents this reader may open among these messages' attachments, by id. A Family Circle
    person opens only chat files on messages they can see (§2b); everyone else goes through Documents."""
    if services._is_circle(account):
        from .chat_files import opens_through_chat

        return opens_through_chat(account, conv, [a.document_id for m in messages for a in m.attachments.all()])
    from apps.departments.documents.services import visible_documents

    return {str(d.id): d for d in visible_documents(account=account, family_group=conv.family_group)}


def _prefetch(messages, conv=None, account=None):
    """Everything _message needs, fetched once for the whole list: with `conv` and `account`, also the
    read ticks of the reader's own messages and the documents they may open, so a long chat costs the
    same few queries as a short one."""
    prefetch_related_objects(messages, "reactions", "bookmarks", "acks", "attachments", "reply_to__author", "poll", "pin")
    counts = dict(features.Message.objects.filter(reply_to__in=messages).values_list("reply_to").annotate(n=Count("id")))
    reads, docs, kinds = {}, None, None
    if conv is not None and account is not None:
        from . import chat

        reads = chat.read_info(conv, account, messages)
        if any(m.attachments.all() for m in messages):
            docs = _reader_docs(account, conv, messages)
            from apps.departments.documents.models import DocumentLink

            kinds = {str(d): k for d, k in DocumentLink.objects.filter(
                record_type="Conversation", record_id=str(conv.id),
                document_id__in=[a.document_id for m in messages for a in m.attachments.all()]).values_list("document_id", "kind")}
    for m in messages:
        m.reply_count = counts.get(m.id, 0)
        if conv is not None and account is not None:
            m._read = reads.get(m.id)
            m._docs = docs
            m._kinds = kinds
    return messages


def _account(username) -> UserAccount:
    account = UserAccount.objects.filter(username=str(username or "").strip()).first()
    if account is None:
        raise ValidationPlatformError("No such user.")
    return account


def _bool(value) -> bool:
    return str(value).lower() in {"1", "true", "yes", "on"}


def _other_name(conv, account, batch=None):
    """A one-to-one conversation is titled with the other person's name."""
    others = (batch["others"].get(conv.id, []) if batch else list(conv.members.exclude(account=account).select_related("account__person")))[:2]
    if not others:
        return "Conversation"
    # Read by someone outside it (the console under a grant): name both people.
    return " and ".join(services._name(o.account) for o in others)


_SENT_AS = {"photo": ("Photo", "photos"), "voice_note": ("Voice note", "voice notes")}


def _file_words(messages) -> dict:
    """For last messages that are only files: "Photo", "Voice note", "File", "3 photos" or "2 files",
    so the chat list never shows an empty line. One query for the files, one for how they were sent."""
    from apps.departments.documents.models import DocumentLink

    from .models import MessageAttachment

    bare = [m for m in messages if m and not m.body and m.kind == features.Message.Kind.TEXT]
    if not bare:
        return {}
    files = list(MessageAttachment.objects.filter(message__in=bare).values_list("message_id", "message__conversation_id", "document_id"))
    sent_as = {(rid, str(d)): k for rid, d, k in DocumentLink.objects.filter(
        record_type="Conversation", record_id__in={str(c) for _, c, _ in files},
        document_id__in=[d for _, _, d in files]).values_list("record_id", "document_id", "kind")}
    kinds: dict = {}
    for mid, cid, d in files:
        kinds.setdefault(mid, []).append(sent_as.get((str(cid), str(d))))
    words = {}
    for mid, ks in kinds.items():
        one, many = _SENT_AS.get(ks[0], ("File", "files")) if len(set(ks)) == 1 else ("File", "files")
        words[mid] = one if len(ks) == 1 else f"{len(ks)} {many}"
    return words


def _list_batch(rows, account) -> dict:
    """For a list of (conversation, membership): each chat's last message, your unread count and the
    other people in direct chats, in three queries rather than three per chat."""
    from django.db.models import OuterRef, Q, Subquery

    from .models import ConversationMember, Message

    convs = [c for c, _ in rows]
    if not convs:
        return {"last": {}, "unread": {}, "others": {}, "words": {}}
    latest = (Conversation.objects.filter(id__in=[c.id for c in convs])
              .annotate(last_id=Subquery(Message.objects.filter(conversation=OuterRef("pk")).order_by("-created_at").values("id")[:1]))
              .values_list("id", "last_id"))
    last_ids = {cid: mid for cid, mid in latest if mid}
    last = {m.conversation_id: m for m in Message.objects.filter(id__in=list(last_ids.values())).select_related("author")}
    where = Q()
    for c, m in rows:
        if services.is_observer(m):
            continue
        one = Q(conversation_id=c.id)
        start = services.history_start(m)
        if start is not None:
            one &= Q(created_at__gte=start)
        if m.last_read_at:
            one &= Q(created_at__gt=m.last_read_at)
        where |= one
    unread = {}
    if where:
        unread = dict(Message.objects.filter(where, kind__in=[Message.Kind.TEXT, Message.Kind.AI]).exclude(author=account)
                      .values_list("conversation_id").annotate(n=Count("id")))
    others: dict = {}
    direct = [c.id for c in convs if c.kind != Conversation.Kind.GROUP]
    if direct:
        for o in (ConversationMember.objects.filter(conversation_id__in=direct).exclude(account=account)
                  .select_related("account__person").order_by("joined_at")):
            others.setdefault(o.conversation_id, []).append(o)
    return {"last": last, "unread": unread, "others": others, "words": _file_words(list(last.values()))}


def _conversation(conv, member, account, batch=None) -> dict:
    last = batch["last"].get(conv.id) if batch else conv.messages.order_by("-created_at").select_related("author").first()
    start = services.history_start(member)
    visible_last = last if last and (start is None or last.created_at >= start) else None
    words = (batch["words"] if batch else _file_words([visible_last])).get(visible_last.id, "") if visible_last else ""
    return {
        "id": str(conv.id),
        "kind": conv.kind,
        "category": conv.category,
        "title": conv.title if conv.kind == Conversation.Kind.GROUP else _other_name(conv, account, batch),
        "description": conv.description,
        "status": conv.status,
        "my_role": "observer" if services.is_observer(member) else member.role,
        # The console reads public conversations as an observer; it joins openly when it posts.
        "observer": services.is_observer(member),
        "public": services.is_public(conv),
        "posting_policy": conv.posting_policy,
        # Group permissions and what this person may do under them.
        "mention_everyone_policy": conv.mention_everyone_policy,
        "add_members_policy": conv.add_members_policy,
        "edit_info_policy": conv.edit_info_policy,
        "can_mention_everyone": features.can_mention_everyone(conv, member) and not services.is_observer(member),
        "can_add_members": conv.kind == Conversation.Kind.GROUP and conv.status == Conversation.Status.ACTIVE
        and not services.is_observer(member) and (member.role == "admin" or conv.add_members_policy == "everyone"),
        "can_edit_info": conv.kind == Conversation.Kind.GROUP and conv.status == Conversation.Status.ACTIVE
        and not services.is_observer(member) and (member.role == "admin" or conv.edit_info_policy == "everyone"),
        "can_post": (services.is_public(conv) and conv.status == Conversation.Status.ACTIVE)
        if services.is_observer(member) else features.can_post(conv, member),
        "muted": member.muted,
        # Your own arrangement of the list, private to you.
        "pinned": bool(getattr(member, "pinned_at", None)),
        "archived": bool(getattr(member, "archived_at", None)),
        "history_visible_to_new_members": conv.history_visible_to_new_members,
        # May remove other people's messages here (group admin or family moderator). Only on a single
        # chat's details, so the chat list stays cheap.
        **({} if batch else {"can_moderate": features.can_review(account, conv)}),
        "unread": 0 if services.is_observer(member) else (batch["unread"].get(conv.id, 0) if batch else services.unread_count(conv, member)),
        # Where you'd read up to, so the phone can put the "unread messages" line in the right place.
        "last_read_at": None if services.is_observer(member) else member.last_read_at,
        "last_message": (
            {
                "author": visible_last.author.username if visible_last.author_id else None,
                # Never the text of a retracted or removed message (review finding).
                "body": ("This message was removed by a moderator." if visible_last.moderated_at else "This message was retracted.")
                if visible_last.hidden else (visible_last.body[:140] or words),
                "at": visible_last.created_at,
            }
            if visible_last
            else None
        ),
        "created_at": conv.created_at,
        # Whether @ai is offered to this person here (not in a chat with a Family Circle person).
        **({} if batch else {"ai_available": _ai_offered(conv, member, account)}),
        # A Family Circle person in a one-to-one: family members see who they are.
        "circle": _circle_of_direct(conv, account, batch),
    }


def _ai_offered(conv, member, account) -> bool:
    from apps.platform.assistant import in_chat

    return in_chat.offered(conv, member, account)


def _circle_of_direct(conv, account, batch=None):
    if conv.kind == Conversation.Kind.GROUP or services._is_circle(account):
        return None
    others = batch["others"].get(conv.id, []) if batch else list(conv.members.exclude(account=account).select_related("account__person"))
    other = next((o.account for o in others if services._is_circle(o.account)), None)
    if other is None:
        return None
    from apps.departments.circle.services import circle_person_card

    return circle_person_card(other)


def _message(m, conv, account) -> dict:
    hidden = m.hidden
    data = {
        "id": str(m.id),
        "kind": m.kind,
        "author": m.author.username if m.author_id else None,
        # A retracted or removed message shows only that it was (§5.2, §14);
        # older clients that read only `body` get a neutral notice, never the text.
        "body": ("This message was removed by a moderator." if m.moderated_at else "This message was retracted.") if hidden else m.body,
        "created_at": m.created_at,
        # Phase 2 (additive: older clients ignore these)
        "retracted": m.retracted_at is not None,
        "removed": m.moderated_at is not None,
        "removed_reason": m.moderation_reason if m.moderated_at else "",
        "edited": m.edited_at is not None and not hidden,
        "reply_to": _reply_preview(m.reply_to) if m.reply_to_id else None,
        "reply_count": getattr(m, "reply_count", None),
        "reactions": _reactions(m, account),
        "pinned": hasattr(m, "pin") and (m.pin.expires_at is None or m.pin.expires_at > timezone.now()),
        "bookmarked": any(b.account_id == account.id for b in m.bookmarks.all()),
        "requires_ack": m.requires_ack,
        "acknowledged": any(a.account_id == account.id for a in m.acks.all()) if m.requires_ack else None,
        "ack_count": len(m.acks.all()) if m.requires_ack else None,
        "expires_at": m.expires_at,
        "expired": bool(m.expires_at and m.expires_at <= timezone.now()),
        "attachments": [] if hidden else [_attachment(a, conv, account, getattr(m, "_docs", None), getattr(m, "_kinds", None)) for a in m.attachments.all()],
        "poll": features.poll_results(m.poll, account) if (m.kind == "poll" and not hidden and hasattr(m, "poll")) else None,
        "can_edit": m.author_id == account.id and not hidden and m.kind in ("text", "announce"),
        # Who it @mentions (usernames), and whether it was @everyone; nothing for a hidden message.
        "mentions": [] if hidden else (m.mentions or []),
        "mentions_everyone": False if hidden else m.mentions_everyone,
        "forwarded": getattr(m, "forwarded", False),
    }
    if m.kind == "ai" and not hidden:
        # FamilyAI's reply (@ai): who called it, its cards and any event draft, as this reader may see them.
        from apps.platform.assistant import in_chat

        data["ai"] = in_chat.present_message(m, account)
    if m.author_id == account.id:
        # "sent" until someone else has read it; we never claim delivery (§5.3). Two gold ticks in a
        # group only when everyone who could see it has read it.
        from . import chat

        info = m._read if hasattr(m, "_read") else chat.read_info(conv, account, [m]).get(m.id)
        if info:
            data.update(info)
    return data


def _admin_filters(rows, params):
    """The administrator view's filters. They only narrow."""
    from apps.platform.common.api.filters import person_ids

    from .models import ConversationMember

    people = person_ids(params)
    if people is not None:
        ids = {str(c.id) for c, _ in rows}
        with_them = {
            str(x) for x in ConversationMember.objects.filter(
                conversation_id__in=ids, left_at__isnull=True, account__person_id__in=people,
            ).values_list("conversation_id", flat=True)
        }
        rows = [(c, m) for c, m in rows if str(c.id) in with_them]
    if params.get("category"):
        wanted = set(params["category"].split(","))
        rows = [(c, m) for c, m in rows if (c.category if c.kind == Conversation.Kind.GROUP else "direct") in wanted]
    return rows


class ConversationListCreateView(APIView):
    def get(self, request):
        family = resolve_family_group(request)
        rows = services.my_conversations(
            account=request.user, family_group=family, include_archived=_bool(request.query_params.get("archived"))
        )
        rows = _admin_filters(rows, request.query_params)
        batch = _list_batch(rows, request.user)
        return paged(request, rows, lambda cm: _conversation(cm[0], cm[1], request.user, batch))

    def post(self, request):
        family = resolve_family_group(request)
        data = request.data
        usernames = data.get("members") or []
        if isinstance(usernames, str):
            usernames = [u for u in usernames.split(",") if u.strip()]
        conv = services.create_group(
            account=request.user,
            family_group=family,
            title=data.get("title") or "",
            members=[_account(u) for u in usernames],
            category=data.get("category") or Conversation.Category.CUSTOM,
            description=data.get("description") or "",
            history_visible_to_new_members=_bool(data.get("history_visible_to_new_members", True)),
        )
        member = services.membership(account=request.user, conversation=conv)
        return Response(_conversation(conv, member, request.user), status=status.HTTP_201_CREATED)


class DirectConversationView(APIView):
    def post(self, request):
        family = resolve_family_group(request)
        conv = services.direct_conversation(
            account=request.user, family_group=family, other=_account(request.data.get("username"))
        )
        member = services.membership(account=request.user, conversation=conv)
        return Response(_conversation(conv, member, request.user))


class ConversationDetailView(APIView):
    def get(self, request, conversation_id):
        family = resolve_family_group(request)
        conv, member = services.get_conversation(
            account=request.user, conversation_id=conversation_id, family_group=family
        )
        return Response(_conversation(conv, member, request.user))

    def patch(self, request, conversation_id):
        family = resolve_family_group(request)
        conv, member = services.get_conversation(
            account=request.user, conversation_id=conversation_id, family_group=family, write=True
        )
        changes = request.data.dict() if hasattr(request.data, "dict") else dict(request.data)
        if "history_visible_to_new_members" in changes:
            changes["history_visible_to_new_members"] = _bool(changes["history_visible_to_new_members"])
        conv = services.update_group(account=request.user, conversation=conv, member=member, changes=changes)
        return Response(_conversation(conv, member, request.user))


class ConversationStatusView(APIView):
    def post(self, request, conversation_id):
        family = resolve_family_group(request)
        conv, member = services.get_conversation(
            account=request.user, conversation_id=conversation_id, family_group=family, write=True
        )
        conv = services.set_status(
            account=request.user, conversation=conv, member=member, status=request.data.get("status") or ""
        )
        return Response(_conversation(conv, member, request.user))


class MemberListView(APIView):
    def get(self, request, conversation_id):
        family = resolve_family_group(request)
        conv, _ = services.get_conversation(
            account=request.user, conversation_id=conversation_id, family_group=family
        )
        return Response(
            [
                {"username": m.account.username, "name": services._name(m.account), "role": m.role, "joined_at": m.joined_at,
                 "circle": services._is_circle(m.account),
                 # So an admin can let a paused person post again.
                 "can_post": m.can_post,
                 # Added without earlier messages (group-history plan).
                 "from_now_on": m.sees_history_from is not None}
                for m in conv.members.filter(left_at__isnull=True).select_related("account__person")
            ]
        )

    def post(self, request, conversation_id):
        family = resolve_family_group(request)
        conv, member = services.get_conversation(
            account=request.user, conversation_id=conversation_id, family_group=family, write=True
        )
        row = services.add_member(
            account=request.user,
            conversation=conv,
            member=member,
            new_account=_account(request.data.get("username")),
            role=request.data.get("role") or "member",
            share_history=None if request.data.get("share_history") is None else _bool(request.data.get("share_history")),
        )
        return Response({"username": row.account.username, "role": row.role, "from_now_on": row.sees_history_from is not None},
                        status=status.HTTP_201_CREATED)


class MemberDetailView(APIView):
    def patch(self, request, conversation_id, username):
        family = resolve_family_group(request)
        conv, member = services.get_conversation(
            account=request.user, conversation_id=conversation_id, family_group=family, write=True
        )
        row = services.set_role(
            account=request.user,
            conversation=conv,
            member=member,
            target_account=_account(username),
            role=request.data.get("role") or "",
        )
        return Response({"username": row.account.username, "role": row.role})

    def delete(self, request, conversation_id, username):
        """Remove someone (administrators), or leave (your own username)."""
        family = resolve_family_group(request)
        conv, member = services.get_conversation(
            account=request.user, conversation_id=conversation_id, family_group=family, write=True
        )
        services.remove_member(
            account=request.user, conversation=conv, member=member, target_account=_account(username)
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class MessageListView(APIView):
    def get(self, request, conversation_id):
        family = resolve_family_group(request)
        conv, member = services.get_conversation(
            account=request.user, conversation_id=conversation_id, family_group=family
        )
        before = request.query_params.get("before")
        before_dt = parse_datetime(before) if before else None
        if before and before_dt is None:
            raise ValidationPlatformError("before must be an ISO date-time.")
        messages = services.list_messages(
            account=request.user,
            conversation=conv,
            member=member,
            before=before_dt,
            limit=request.query_params.get("limit") or 50,
        )
        return Response([_message(m, conv, request.user) for m in _prefetch(messages, conv, request.user)])

    def post(self, request, conversation_id):
        family = resolve_family_group(request)
        conv, member = services.get_conversation(
            account=request.user, conversation_id=conversation_id, family_group=family, write="post"
        )
        d = request.data
        expires = parse_datetime(str(d.get("expires_at") or "")) if d.get("expires_at") else None
        if d.get("publish_at"):
            publish_at = parse_datetime(str(d["publish_at"]))
            if publish_at is None:
                raise ValidationPlatformError("publish_at must be an ISO date-time.")
            item = features.schedule_announcement(account=request.user, conversation=conv, member=member, body=d.get("body") or "",
                                                  publish_at=publish_at, requires_ack=_bool(d.get("requires_ack")), expires_at=expires)
            return Response({"scheduled": str(item.id), "publish_at": item.publish_at}, status=status.HTTP_201_CREATED)
        message = features.post_message(
            account=request.user,
            conversation=conv,
            member=member,
            body=d.get("body") or "",
            client_id=d.get("client_id") or "",
            reply_to_id=d.get("reply_to") or None,
            announcement=_bool(d.get("announcement")),
            requires_ack=_bool(d.get("requires_ack")),
            expires_at=expires,
            document_ids=d.get("document_ids") or [],
            poll=d.get("poll") or None,
        )
        data = _message(_prefetch([message], conv, request.user)[0], conv, request.user)
        from apps.platform.assistant import in_chat

        called = in_chat.on_message(message=message, conversation=conv, member=member, account=request.user)
        if called:
            data["ai_call"] = called  # only to the person who wrote it
        return Response(data, status=status.HTTP_201_CREATED)


class MarkReadView(APIView):
    def post(self, request, conversation_id):
        family = resolve_family_group(request)
        conv, member = services.get_conversation(
            account=request.user, conversation_id=conversation_id, family_group=family
        )
        services.mark_read(conversation=conv, member=member)
        return Response({"unread": 0})


class MuteView(APIView):
    def post(self, request, conversation_id):
        family = resolve_family_group(request)
        _, member = services.get_conversation(
            account=request.user, conversation_id=conversation_id, family_group=family, write=True
        )
        member = services.set_muted(member=member, muted=_bool(request.data.get("muted", True)))
        return Response({"muted": member.muted})


class MembershipHistoryView(APIView):
    def get(self, request, conversation_id):
        family = resolve_family_group(request)
        conv, _ = services.get_conversation(
            account=request.user, conversation_id=conversation_id, family_group=family
        )
        return Response(
            [
                {
                    "account": e.account.username,
                    "action": e.action,
                    "by": e.by.username if e.by_id else None,
                    "detail": e.detail,
                    "at": e.created_at,
                }
                for e in conv.membership_events.select_related("account", "by")
            ]
        )



# ---- Phase 2 ---------------------------------------------------------------


def _ctx(request, conversation_id):
    family = resolve_family_group(request)
    # Anything but reading needs real membership; the console's observer view is read-only.
    write = request.method not in ("GET", "HEAD", "OPTIONS")
    return services.get_conversation(account=request.user, conversation_id=conversation_id, family_group=family, write=write)


class MessageActionView(APIView):
    """POST {action: edit|retract|react|pin|unpin|bookmark|acknowledge|vote|report, ...}"""

    def post(self, request, conversation_id, message_id):
        if request.data.get("action") == "remove":
            # A moderator removes a message; reading the chat is enough to reach it (finance plan, Part D6).
            conv, member = services.get_conversation(account=request.user, conversation_id=conversation_id,
                                                     family_group=resolve_family_group(request), write=False)
            msg = features.remove_message(account=request.user, message=features._message_in(conv, member, message_id),
                                          reason=request.data.get("reason") or "")
            return Response(_message(_prefetch([msg], conv, request.user)[0], conv, request.user))
        conv, member = _ctx(request, conversation_id)
        msg = features._message_in(conv, member, message_id)
        d, me = request.data, request.user
        action = d.get("action")
        result = {}
        if action == "edit":
            features.edit_message(account=me, conversation=conv, member=member, message=msg, body=d.get("body") or "")
        elif action == "retract":
            features.retract_message(account=me, conversation=conv, member=member, message=msg)
        elif action == "react":
            result["on"] = features.react(account=me, conversation=conv, member=member, message=msg, emoji=d.get("emoji") or "")
        elif action in ("pin", "unpin"):
            expires = parse_datetime(str(d.get("expires_at") or "")) if d.get("expires_at") else None
            features.pin(account=me, conversation=conv, member=member, message=msg, pinned=action == "pin", expires_at=expires)
        elif action == "bookmark":
            result["on"] = features.bookmark(account=me, message=msg)
        elif action == "acknowledge":
            features.acknowledge(account=me, conversation=conv, member=member, message=msg)
        elif action == "vote":
            features.vote(account=me, conversation=conv, member=member, message=msg, options=d.get("options") or [])
        elif action == "report":
            features.report(account=me, conversation=conv, member=member, message=msg, reason=d.get("reason") or "")
            return Response({"reported": True}, status=status.HTTP_201_CREATED)
        elif action == "forward":
            from . import chat

            targets = d.get("to") or []
            if isinstance(targets, str):
                targets = [t for t in targets.split(",") if t.strip()]
            return Response(chat.forward(account=me, family_group=conv.family_group, message=msg, source_member=member,
                                         target_ids=targets), status=status.HTTP_201_CREATED)
        else:
            raise ValidationPlatformError("Unknown action.")
        msg.refresh_from_db()
        return Response({**_message(_prefetch([msg], conv, me)[0], conv, me), **result})


class ThreadView(APIView):
    def get(self, request, conversation_id, message_id):
        conv, member = _ctx(request, conversation_id)
        msg = features._message_in(conv, member, message_id)
        replies = features.thread(conversation=conv, member=member, message=msg)
        return Response({"root": _message(_prefetch([msg], conv, request.user)[0], conv, request.user),
                         "replies": [_message(m, conv, request.user) for m in _prefetch(replies, conv, request.user)]})


class PinnedView(APIView):
    def get(self, request, conversation_id):
        conv, member = _ctx(request, conversation_id)
        now = timezone.now()
        pins = [p for p in conv.pins.select_related("message__author") if not p.expires_at or p.expires_at > now]
        visible = set(services._visible_messages(conv, member).filter(id__in=[p.message_id for p in pins]).values_list("id", flat=True))
        msgs = [p.message for p in pins if p.message_id in visible]
        return Response([_message(m, conv, request.user) for m in _prefetch(msgs, conv, request.user)])


class SearchView(APIView):
    def get(self, request, conversation_id):
        conv, member = _ctx(request, conversation_id)
        found = features.search(conversation=conv, member=member, q=request.query_params.get("q") or "")
        return Response([_message(m, conv, request.user) for m in _prefetch(found, conv, request.user)])


class BookmarksView(APIView):
    """Your bookmarks across conversations you're still in."""

    def get(self, request):
        family = resolve_family_group(request)
        out = []
        for b in request.user.message_bookmarks.select_related("message__conversation", "message__author").order_by("-created_at")[:200]:
            conv = b.message.conversation
            if conv.family_group_id != family.id:
                continue
            member = services.membership(account=request.user, conversation=conv)
            if member is None or not services._visible_messages(conv, member).filter(id=b.message_id).exists():
                continue
            row = _message(_prefetch([b.message], conv, request.user)[0], conv, request.user)
            if row["retracted"] or row["removed"]:
                continue  # nothing left to read
            out.append({"conversation_id": str(conv.id),
                        "conversation": conv.title if conv.kind == Conversation.Kind.GROUP else _other_name(conv, request.user), **row})
        return Response(out)


class PolicyView(APIView):
    def post(self, request, conversation_id):
        conv, member = _ctx(request, conversation_id)
        d = request.data
        if "username" in d:
            target = features.restrict_posting(account=request.user, conversation=conv, member=member, target_account=_account(d["username"]),
                                               allowed=_bool(d.get("allowed")), reason=d.get("reason") or "")
            return Response({"username": target.account.username, "can_post": target.can_post})
        window = d.get("edit_window_minutes", "unchanged")
        if window == "":
            window = None
        features.update_policy(account=request.user, conversation=conv, member=member, posting_policy=d.get("posting_policy"),
                               edit_window_minutes=window, mention_everyone_policy=d.get("mention_everyone_policy"),
                               add_members_policy=d.get("add_members_policy"), edit_info_policy=d.get("edit_info_policy"))
        return Response({"posting_policy": conv.posting_policy, "edit_window_minutes": conv.edit_window_minutes,
                         "mention_everyone_policy": conv.mention_everyone_policy, "add_members_policy": conv.add_members_policy,
                         "edit_info_policy": conv.edit_info_policy,
                         "can_post": features.can_post(conv, member)})


class ScheduledView(APIView):
    def get(self, request, conversation_id):
        conv, member = _ctx(request, conversation_id)
        if member.role != "admin":
            return Response([])
        return Response([{"id": str(s.id), "body": s.body, "publish_at": s.publish_at, "requires_ack": s.requires_ack,
                          "status": s.status} for s in conv.scheduled.filter(status="pending").order_by("publish_at")])

    def delete(self, request, conversation_id):
        conv, member = _ctx(request, conversation_id)
        item = ScheduledMessage.objects.filter(id=request.query_params.get("id"), conversation=conv).first()
        if item is None:
            raise PermissionDeniedError("Not found.")
        features.cancel_scheduled(account=request.user, member=member, item=item)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ReportListView(APIView):
    """For reviewers: the preserved text of reported messages only - not the
    rest of the conversation (§14.3)."""

    def get(self, request):
        family = resolve_family_group(request)
        return Response([{"id": str(r.id), "conversation": r.message.conversation.title or "One-to-one", "status": r.status,
                          "reason": r.reason, "reported_by": r.reporter.username, "message_author": r.snapshot_author,
                          "text": r.snapshot, "decision": r.decision, "reviewed_by": r.reviewed_by.username if r.reviewed_by_id else None,
                          "message_id": str(r.message_id), "conversation_id": str(r.message.conversation_id),
                          "attachments": [_attachment(a, r.message.conversation, request.user) for a in r.message.attachments.all()],
                          "at": r.created_at} for r in features.visible_reports(account=request.user, family_group=family)])


class ReportDecisionView(APIView):
    def post(self, request, report_id):
        family = resolve_family_group(request)
        r = MessageReport.objects.select_related("message__conversation").filter(
            id=report_id, message__conversation__family_group=family).first()
        if r is None:
            raise PermissionDeniedError("Not found.")
        features.decide_report(account=request.user, report_obj=r, remove=_bool(request.data.get("remove")),
                               decision=request.data.get("decision") or "")
        return Response({"status": r.status})



# ---- everyday chat features ----------------------------------------------


class ChatPinView(APIView):
    def post(self, request, conversation_id):
        from . import chat

        conv, member = _ctx(request, conversation_id)
        chat.set_pinned(member=member, pinned=_bool(request.data.get("pinned", True)))
        return Response(_conversation(conv, services.membership(account=request.user, conversation=conv), request.user))


class ChatArchiveView(APIView):
    def post(self, request, conversation_id):
        from . import chat

        conv, member = _ctx(request, conversation_id)
        chat.set_archived(member=member, archived=_bool(request.data.get("archived", True)))
        return Response(_conversation(conv, services.membership(account=request.user, conversation=conv), request.user))


class SearchEverywhereView(APIView):
    """Messages matching the search in every chat you're in, newest first."""

    def get(self, request):
        from . import chat

        family = resolve_family_group(request)
        rows = chat.search_everywhere(account=request.user, family_group=family, q=request.query_params.get("q") or "")
        # Fetched together; then only the read ticks are worked out chat by chat.
        msgs = _prefetch([m for _c, _mb, m in rows])
        docs = None
        if any(m.attachments.all() for m in msgs) and not services._is_circle(request.user):
            from apps.departments.documents.services import visible_documents

            docs = {str(d.id): d for d in visible_documents(account=request.user, family_group=family)}
        by_conv: dict = {}
        for conv, _member, m in rows:
            by_conv.setdefault(conv.id, (conv, []))[1].append(m)
        for conv, group in by_conv.values():
            reads = chat.read_info(conv, request.user, group)
            # A Family Circle person's files are worked out chat by chat (§2b).
            seen = _reader_docs(request.user, conv, group) if docs is None and any(m.attachments.all() for m in group) else docs
            for m in group:
                m._read, m._docs = reads.get(m.id), seen
        return Response([
            {"conversation": {"id": str(conv.id), "kind": conv.kind,
                              "title": conv.title if conv.kind == Conversation.Kind.GROUP else _other_name(conv, request.user)},
             "message": _message(m, conv, request.user)}
            for conv, _member, m in rows
        ])


class TypingView(APIView):
    def post(self, request, conversation_id):
        from . import chat

        conv, member = _ctx(request, conversation_id)
        chat.mark_typing(account=request.user, conversation=conv, member=member)
        return Response(status=status.HTTP_204_NO_CONTENT)


class LiveView(APIView):
    """One quick check while a chat is open: what changed since `after`, and who is typing."""

    def get(self, request, conversation_id):
        from apps.platform.assistant import in_chat

        from . import chat

        conv, member = _ctx(request, conversation_id)
        now = timezone.now()
        after = parse_datetime(request.query_params.get("after") or "")
        rows = chat.changes_since(conversation=conv, member=member, after=after) if after else []
        typing_users = chat.who_is_typing(account=request.user, conversation=conv)
        names = {}
        if typing_users:
            from apps.platform.identity.models import UserAccount
            from apps.surfaces.console import name_of

            names = {a.username: name_of(a) for a in UserAccount.objects.filter(username__in=typing_users).select_related("person")}
        return Response({
            "now": now,
            "messages": [_message(m, conv, request.user) for m in _prefetch(rows, conv, request.user)],
            "typing": [names.get(u, u) for u in typing_users],
            "reads": [] if services.is_observer(member) else chat.read_states(account=request.user, conversation=conv),
            # FamilyAI is writing here; and why a call of yours got no answer (only you are told).
            "ai": {"writing": in_chat.working(conv), "notice": in_chat.notice_for(conv, request.user)},
        })


class ChatFileView(APIView):
    """A file sent in a chat, for a member who can see the message carrying it. Family Circle people
    open chat files only here; every download is logged."""

    def get(self, request, conversation_id, document_id):
        from django.http import FileResponse

        from apps.departments.documents.services import record_download

        from .chat_files import opens_through_chat

        family = resolve_family_group(request)
        conv, _member = services.get_conversation(account=request.user, conversation_id=conversation_id, family_group=family)
        doc = opens_through_chat(request.user, conv, [document_id]).get(str(document_id))
        if doc is None:
            raise PermissionDeniedError("This file isn't available.")
        record_download(account=request.user, document=doc)
        return FileResponse(doc.file.file.open("rb"), as_attachment=request.query_params.get("download") == "1",
                            filename=doc.file.original_filename, content_type=doc.file.content_type or "application/octet-stream")


class AskForAttachmentView(APIView):
    """Ask to see a file in a message you can see but can't open (Batch 12.2). The document's id never
    reaches the asker; the message proves they know it exists."""

    def post(self, request, conversation_id, attachment_id):
        from apps.departments.documents.services import ask_to_see

        from .models import MessageAttachment

        family = resolve_family_group(request)
        conv, member = services.get_conversation(account=request.user, conversation_id=conversation_id, family_group=family)
        a = MessageAttachment.objects.filter(id=attachment_id, message__conversation=conv).select_related("message").first()
        start = services.history_start(member) if member else None
        if a is None or a.message.hidden or (start is not None and a.message.created_at < start):
            raise PermissionDeniedError("Not found.")
        ask_to_see(account=request.user, document_id=a.document_id, family_group=family,
                   reason=str(request.data.get("reason") or ""), shown_by=conv)
        return Response({"status": "asked"}, status=201)
