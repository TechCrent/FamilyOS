"""D10 Communications and Messaging, Phase 1 foundation (spec §3.1-3.2, §4, §5.3, §12, §17, §29).

Access to a conversation comes only from membership of that conversation
(§12.1, §27 rules 1-2): family membership, family administration and
technical roles give no access to message content. Removing someone stops
future access but never erases what they wrote (§4.2).

Replies, reactions, edit/delete policies, announcements, attachments,
record-linked discussions and external participants belong to later phases.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel


class Conversation(UUIDPrimaryKeyModel, TimeStampedModel):
    class Kind(models.TextChoices):
        DIRECT = "direct", "One-to-one"
        GROUP = "group", "Group"

    class Category(models.TextChoices):  # §3.2 (labels only in Phase 1)
        CUSTOM = "custom", "Custom group"
        FAMILY = "family", "Family-wide"
        BRANCH = "branch", "Family branch"
        HOUSEHOLD = "household", "Household"
        SIBLINGS = "siblings", "Siblings"
        PROJECT = "project", "Project"
        PROPERTY = "property", "Property"
        EVENT = "event", "Event"
        TEMPORARY = "temporary", "Temporary"

    class Status(models.TextChoices):  # §4 (Phase 1 subset)
        ACTIVE = "active", "Active"
        CLOSED = "closed", "Closed (read-only)"
        ARCHIVED = "archived", "Archived"

    family_group = models.ForeignKey(
        "families.FamilyGroup", on_delete=models.CASCADE, related_name="conversations"
    )
    kind = models.CharField(max_length=8, choices=Kind.choices)
    category = models.CharField(max_length=16, choices=Category.choices, default=Category.CUSTOM)
    title = models.CharField(max_length=255, blank=True)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="conversations_created"
    )
    history_visible_to_new_members = models.BooleanField(
        default=True, help_text="If off, people who join see only messages sent after they joined."
    )
    # For one-to-one conversations: the two account ids, sorted, so there is
    # exactly one per pair in a family group.
    direct_key = models.CharField(max_length=80, blank=True, db_index=True)
    last_message_at = models.DateTimeField(null=True, blank=True, db_index=True)
    # Phase 2
    posting_policy = models.CharField(
        max_length=8, choices=[("everyone", "Every member"), ("admins", "Administrators only (announcement channel)")],
        default="everyone")
    # Group permissions, like WhatsApp's group settings.
    mention_everyone_policy = models.CharField(
        max_length=8, choices=[("everyone", "Every member"), ("admins", "Administrators only"), ("nobody", "No one")],
        default="admins")
    add_members_policy = models.CharField(
        max_length=8, choices=[("everyone", "Every member"), ("admins", "Administrators only")], default="admins")
    edit_info_policy = models.CharField(
        max_length=8, choices=[("everyone", "Every member"), ("admins", "Administrators only")], default="admins")
    edit_window_minutes = models.PositiveIntegerField(
        null=True, blank=True, default=15, help_text="How long authors may edit a message; blank = always.")
    legal_hold = models.BooleanField(default=False, help_text="Retractions keep the text for authorised review.")

    class Meta:
        ordering = ["-last_message_at", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["family_group", "direct_key"],
                condition=models.Q(kind="direct"),
                name="uniq_direct_conversation",
            )
        ]

    def __str__(self) -> str:
        return self.title or f"Conversation {self.id}"


class ConversationMember(UUIDPrimaryKeyModel, TimeStampedModel):
    """One row per person per conversation. `left_at` set means they are no
    longer a member; the row stays so authorship and history remain."""

    class Role(models.TextChoices):
        ADMIN = "admin", "Administrator"
        MEMBER = "member", "Member"

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="members")
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="conversation_memberships"
    )
    role = models.CharField(max_length=8, choices=Role.choices, default=Role.MEMBER)
    joined_at = models.DateTimeField()
    # Where this person's view of the chat starts (group-history plan). Empty: from the
    # beginning. Set when they were added "from now on", or the group didn't share earlier messages.
    sees_history_from = models.DateTimeField(null=True, blank=True)
    left_at = models.DateTimeField(null=True, blank=True)
    last_read_at = models.DateTimeField(null=True, blank=True)
    muted = models.BooleanField(default=False)
    # The member's own arrangement of their chat list: private to them.
    pinned_at = models.DateTimeField(null=True, blank=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    can_post = models.BooleanField(default=True)
    posting_restriction_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["conversation", "account"], name="uniq_conversation_member")
        ]


class MembershipEvent(UUIDPrimaryKeyModel, TimeStampedModel):
    """Membership history (§4.2, §17)."""

    class Action(models.TextChoices):
        JOINED = "joined", "Joined"
        ADDED = "added", "Added"
        REMOVED = "removed", "Removed"
        LEFT = "left", "Left"
        ROLE_CHANGED = "role_changed", "Role changed"

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="membership_events")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    action = models.CharField(max_length=16, choices=Action.choices)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    detail = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["created_at"]


class Message(UUIDPrimaryKeyModel, TimeStampedModel):
    class Kind(models.TextChoices):
        TEXT = "text", "Text"
        SYSTEM = "system", "System notice"
        ANNOUNCEMENT = "announce", "Announcement"
        POLL = "poll", "Poll"
        AI = "ai", "FamilyAI"  # an answer from FamilyAI, called with @ai (author is empty; `ai_asked_by` called it)

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="messages_sent"
    )
    kind = models.CharField(max_length=8, choices=Kind.choices, default=Kind.TEXT)
    body = models.TextField()
    # Client-chosen id so a retried send is not stored twice.
    client_id = models.CharField(max_length=64, blank=True)
    # Phase 2
    reply_to = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="replies")
    edited_at = models.DateTimeField(null=True, blank=True)
    retracted_at = models.DateTimeField(null=True, blank=True)
    moderated_at = models.DateTimeField(null=True, blank=True)
    moderated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    moderation_reason = models.CharField(max_length=255, blank=True)
    requires_ack = models.BooleanField(default=False)
    expires_at = models.DateTimeField(null=True, blank=True)
    # Who the message @mentions: usernames of members at the time, and whether it was @everyone.
    mentions = models.JSONField(default=list, blank=True)
    mentions_everyone = models.BooleanField(default=False)
    # A copy of a message from another chat. Where it came from isn't kept:
    # the other chat's members and content stay private to it.
    forwarded = models.BooleanField(default=False)
    # FamilyAI's replies (kind "ai"): who called it, the cards it prepared for them (assistant PendingAction ids) and the
    # event draft it wrote (ChatEventDraft id).
    ai_asked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    ai_cards = models.JSONField(default=list, blank=True)
    ai_draft_id = models.UUIDField(null=True, blank=True)

    @property
    def hidden(self) -> bool:
        return self.retracted_at is not None or self.moderated_at is not None

    class Meta:
        ordering = ["created_at"]
        indexes = [models.Index(fields=["conversation", "created_at"])]
        constraints = [
            models.UniqueConstraint(
                fields=["conversation", "author", "client_id"],
                condition=~models.Q(client_id=""),
                name="uniq_message_client_id",
            )
        ]



class MessageVersion(UUIDPrimaryKeyModel, TimeStampedModel):
    """Earlier text of an edited or retracted message (§5.2). Never shown to
    members; kept for authorised review."""

    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="versions")
    body = models.TextField()
    replaced_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    reason = models.CharField(max_length=16)  # edited | retracted | moderated


class MessageReaction(UUIDPrimaryKeyModel, TimeStampedModel):
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="reactions")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    emoji = models.CharField(max_length=8)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["message", "account", "emoji"], name="uniq_reaction")]


class MessagePin(UUIDPrimaryKeyModel, TimeStampedModel):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="pins")
    message = models.OneToOneField(Message, on_delete=models.CASCADE, related_name="pin")
    pinned_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    expires_at = models.DateTimeField(null=True, blank=True)


class MessageBookmark(UUIDPrimaryKeyModel, TimeStampedModel):
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="bookmarks")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="message_bookmarks")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["message", "account"], name="uniq_bookmark")]


class MessageAck(UUIDPrimaryKeyModel, TimeStampedModel):
    """'I have read this' for announcements that need it (§8.3). Viewing is
    not acknowledging, and acknowledging is not agreeing."""

    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="acks")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["message", "account"], name="uniq_ack")]


class MessageAttachment(UUIDPrimaryKeyModel, TimeStampedModel):
    """A reference to a D11 document (§16). Seeing the message never grants
    access to the document."""

    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="attachments")
    document_id = models.UUIDField()


class Poll(UUIDPrimaryKeyModel, TimeStampedModel):
    """An informal poll (§6.2) - never a governance decision (D14)."""

    message = models.OneToOneField(Message, on_delete=models.CASCADE, related_name="poll")
    question = models.CharField(max_length=255)
    options = models.JSONField()
    multiple = models.BooleanField(default=False)
    anonymous = models.BooleanField(default=False)
    closes_at = models.DateTimeField(null=True, blank=True)


class PollVote(UUIDPrimaryKeyModel, TimeStampedModel):
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="votes")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    option = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["poll", "account", "option"], name="uniq_poll_vote")]


class MessageReport(UUIDPrimaryKeyModel, TimeStampedModel):
    """A report (§14). The reported text is preserved here, so reviewers need
    no wider access to the conversation (§14.3)."""

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        ACTIONED = "actioned", "Message removed"
        DISMISSED = "dismissed", "No action"

    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="reports")
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    reason = models.CharField(max_length=500)
    snapshot = models.TextField()
    snapshot_author = models.CharField(max_length=150)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decision = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["-created_at"]


class ScheduledMessage(UUIDPrimaryKeyModel, TimeStampedModel):
    """An announcement waiting for its publishing time (§8.2)."""

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="scheduled")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    body = models.TextField()
    requires_ack = models.BooleanField(default=False)
    expires_at = models.DateTimeField(null=True, blank=True)
    publish_at = models.DateTimeField(db_index=True)
    status = models.CharField(max_length=12, default="pending")  # pending | published | cancelled
    message = models.OneToOneField(Message, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")


class ChatAIRun(UUIDPrimaryKeyModel, TimeStampedModel):
    """One call of FamilyAI in a chat with @ai. Shows "FamilyAI is writing..." while it works. The
    question is kept only until it is answered."""

    class Kind(models.TextChoices):
        ANSWER = "answer", "Answer"
        RECORD = "record", "Record an event"

    class Status(models.TextChoices):
        WORKING = "working", "Working"
        DONE = "done", "Done"
        REFUSED = "refused", "Refused"
        FAILED = "failed", "Failed"

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="ai_runs")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    message = models.ForeignKey(Message, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    kind = models.CharField(max_length=8, choices=Kind.choices, default=Kind.ANSWER)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.WORKING, db_index=True)
    question = models.TextField(blank=True)
    # Shown only to the person who asked, when it didn't answer ("Your usage for this month is finished.").
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-created_at"]


class ChatEventDraft(UUIDPrimaryKeyModel, TimeStampedModel):
    """A family event FamilyAI drafted from a chat. It stays inside the chat until the person who asked adds it to the
    family's Timeline, choosing who can see it. Anyone in the chat may suggest a correction."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ADDED = "added", "Added"
        DROPPED = "dropped", "Dropped"

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="event_drafts")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.DRAFT)
    title = models.CharField(max_length=255)
    event_type = models.CharField(max_length=32, default="custom")
    summary = models.TextField(blank=True)
    occurred_on = models.DateField(null=True, blank=True)
    place = models.CharField(max_length=255, blank=True)
    # [{"label": "What|When|Where|Who", "value": str, "message": id or "", "sure": bool}]
    facts = models.JSONField(default=list, blank=True)
    uncertain = models.JSONField(default=list, blank=True)
    # Ids of the family members it is about; shown only to the person who asked.
    people = models.JSONField(default=list, blank=True)
    # [{"by": username, "text": str, "at": iso}]
    suggestions = models.JSONField(default=list, blank=True)
    # Deaths, divorces and the like are never added from a chat: the person finishes them on the ordinary form.
    sensitive = models.BooleanField(default=False)
    expires_at = models.DateTimeField(db_index=True)
    record_id = models.UUIDField(null=True, blank=True)
