"""The assistant.

Nothing here is in one AI company's format: questions and answers are plain text, sources are our own record
references, and usage is counted in plain units (words in and out of the provider, as it reports them) with the
cost in US dollars. Switching provider changes none of these tables."""

import datetime
from decimal import Decimal

from django.conf import settings
from django.db import models

from apps.platform.common.models import UUIDPrimaryKeyModel


class FamilyAssistantSetting(models.Model):
    """Off by default. The console turns it on for the family and sets the monthly spending cap."""

    family_group = models.OneToOneField("families.FamilyGroup", on_delete=models.CASCADE, primary_key=True,
                                        related_name="assistant_setting")
    enabled = models.BooleanField(default=False)
    monthly_cap_usd = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("10.00"))
    # Stage 10: may adults' questions use the internet (web.py)?
    web_enabled = models.BooleanField(default=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)


class PersonalAssistantSetting(models.Model):
    """Each person also turns it on for themselves, in Me. Off by default."""

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="assistant_settings")
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    enabled = models.BooleanField(default=False)
    # "Let FamilyAI do things" (stage 2; ADR 0004, A14). Off by default; with it off no action is offered at all.
    actions_enabled = models.BooleanField(default=False)
    # Easy mode (ADR 0005 C64), off by default: harmless things this person asks for run without a card.
    easy_mode = models.BooleanField(default=False)
    # Set only by the console (ADR 0005 C66, C68): blocked turns everything off whatever the switches above say; no
    # limit of their own means an equal share of the family's.
    blocked = models.BooleanField(default=False)
    monthly_limit_usd = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    usage_warned = models.DateField(null=True, blank=True)  # the month they were last told they're past 80%
    # "Remember things I tell you" (stage 5). Off by default.
    memory_enabled = models.BooleanField(default=False)
    # Stage 6, each off by default: the daily briefing (when, what it covers, an AI one-line summary) and reminders.
    briefing_enabled = models.BooleanField(default=False)
    briefing_time = models.TimeField(default=datetime.time(7, 0))
    briefing_covers = models.JSONField(default=list, blank=True)  # empty means everything
    briefing_summary = models.BooleanField(default=False)
    briefing_last_on = models.DateField(null=True, blank=True)  # the person's local date of the last one
    reminders_enabled = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["account", "family_group"], name="uniq_assistant_personal")]


class AssistantConversation(UUIDPrimaryKeyModel):
    """Private to the person who asked. Deleted 30 days after the last question, or sooner by them."""

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="assistant_conversations")
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    title = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(db_index=True)
    # Stage 5: up to when the person's questions here have been read for memories.
    memory_read_at = models.DateTimeField(null=True, blank=True)
    # History: "Actions" holds conversations whose first question asked for something to be done;
    # a chat that gets an action later stays a chat. Set once, when the conversation starts.
    began_with_action = models.BooleanField(default=False)

    class Meta:
        ordering = ["-updated_at"]


class AssistantMessage(UUIDPrimaryKeyModel):
    class Role(models.TextChoices):
        QUESTION = "question", "Question"
        ANSWER = "answer", "Answer"

    conversation = models.ForeignKey(AssistantConversation, on_delete=models.CASCADE, related_name="messages")
    role = models.CharField(max_length=8, choices=Role.choices)
    text = models.TextField()
    # Questions only: the console screen it was asked on ("finance"), so the mini chat opens there again.
    screen = models.CharField(max_length=60, blank=True, default="")
    # Answers only: [{"kind": "fact"|"summary"|"guess", "text": str, "sources": [ref, ...]}]
    parts = models.JSONField(default=list, blank=True)
    # [{"ref": "S1", "type": "Document", "id": "...", "title": "..."}], as the person could see them when asked.
    sources = models.JSONField(default=list, blank=True)
    # [{"label": str, "area": str}]: links to the normal screens, never actions taken.
    suggestions = models.JSONField(default=list, blank=True)
    # Stage 10: [{"id", "title", "url", "site", "credit"}], shown under the answer and fetched through our server.
    pictures = models.JSONField(default=list, blank=True)
    # Stage 1: the areas the assistant looked in for this answer, e.g. ["Money", "Calendar"].
    checked = models.JSONField(default=list, blank=True)
    # A short question offering the detailed breakdown, when the answer was a summary of more.
    offer = models.CharField(max_length=200, blank=True, default="")
    provider = models.CharField(max_length=32, blank=True)
    # {"id": device, "name": "Ama's test phone"} when it used something on that phone (C72): another phone can't show it.
    phone = models.JSONField(default=dict, blank=True)
    # Answers only: words from outside were read for it, or for an earlier answer it could repeat (C84). Never shown.
    outside = models.BooleanField(default=False)
    # Answers only: something private was read for it, or for an earlier answer it could repeat (C91). Never shown.
    private = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class AssistantUsage(models.Model):
    """One row per family per calendar month: what the assistant used and cost."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    month = models.DateField(help_text="The first day of the month.")
    questions = models.PositiveIntegerField(default=0)
    units_in = models.PositiveBigIntegerField(default=0)
    units_out = models.PositiveBigIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=10, decimal_places=4, default=Decimal("0"))

    class Meta:
        constraints = [models.UniqueConstraint(fields=["family_group", "month"], name="uniq_assistant_usage")]


class AssistantMemberUsage(models.Model):
    """One row per person per family per calendar month: how much they used the assistant and what it cost. Counts
    only: never what was asked, answered or remembered, nor when in the month."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    month = models.DateField(help_text="The first day of the month.")
    questions = models.PositiveIntegerField(default=0, help_text="Questions answered.")
    calls = models.PositiveIntegerField(default=0, help_text="Requests to the AI, background ones included.")
    units_in = models.PositiveBigIntegerField(default=0)
    units_out = models.PositiveBigIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=10, decimal_places=4, default=Decimal("0"))

    class Meta:
        constraints = [models.UniqueConstraint(fields=["family_group", "account", "month"],
                                               name="uniq_assistant_member_usage")]


# --- AI providers and job routes (FamilyAI stage 1.7; ADR 0005) -----------------------------------------------
# Keys stay in the server's settings file, one per provider: never in these tables.


class AIProvider(models.Model):
    """One AI company the installation may use. Prices are per million units (as the provider counts them)."""

    code = models.CharField(max_length=32, primary_key=True, help_text="The adapter's name, e.g. anthropic.")
    name = models.CharField(max_length=80)
    trusted = models.BooleanField(default=False, help_text="Allowed to see family data.")
    enabled = models.BooleanField(default=True)
    price_in_per_million = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    price_out_per_million = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]


class AIRoute(models.Model):
    """Which provider and model does each job. Without a route, the settings file decides."""

    class Job(models.TextChoices):
        CHAT = "chat", "Chat"
        PLANNING = "planning", "Planning"
        SUMMARIES = "summaries", "Summaries"
        VOICE = "voice", "Voice"
        MEMORY = "memory", "Memory"
        # Stage 8: short phone requests ("timer 10 minutes"), sent with no family data. Used only when routed.
        PHONE = "phone", "Phone commands"

    job = models.CharField(max_length=16, choices=Job.choices, primary_key=True)
    provider = models.ForeignKey(AIProvider, on_delete=models.PROTECT, related_name="routes")
    model = models.CharField(max_length=80, blank=True, help_text="Empty means the provider's default model.")
    fallback = models.ForeignKey(AIProvider, null=True, blank=True, on_delete=models.SET_NULL, related_name="fallback_routes")
    fallback_model = models.CharField(max_length=80, blank=True, default="", help_text="The fallback provider's model.")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)


class QuestionSetRun(UUIDPrimaryKeyModel):
    """One run of the question set (stage 8), to compare a provider before a job moves to it. Never the answers:
    they hold family data. Only whether each question was handled right, how long it took and what it cost."""

    provider = models.CharField(max_length=32)
    model = models.CharField(max_length=80, blank=True)
    # "" for the question set; else the evaluation suite (family, phone_actions, use_apps), whose results are traces
    # with three scores each.
    suite = models.CharField(max_length=20, blank=True, default="")
    asked = models.PositiveIntegerField()
    passed = models.PositiveIntegerField()
    seconds = models.DecimalField(max_digits=8, decimal_places=1)
    cost_usd = models.DecimalField(max_digits=10, decimal_places=4)
    results = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class AssistantProviderUsage(models.Model):
    """What each provider was used for, per family and month, beside the family total (the cap stays one number)."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    month = models.DateField()
    provider = models.CharField(max_length=32)
    questions = models.PositiveIntegerField(default=0)
    units_in = models.PositiveBigIntegerField(default=0)
    units_out = models.PositiveBigIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=10, decimal_places=4, default=Decimal("0"))

    class Meta:
        constraints = [models.UniqueConstraint(fields=["family_group", "month", "provider"],
                                               name="uniq_assistant_provider_usage")]


class PendingAction(UUIDPrimaryKeyModel):
    """An action the assistant has prepared and the person has not yet confirmed (FamilyAI stage 2; ADR 0004).
    The values are frozen when the card is made, or corrected by the person; Confirm runs exactly these, as the person, only if the fingerprint
    the app shows still matches."""

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting for you"
        DONE = "done", "Done"
        SENT_FOR_APPROVAL = "sent_for_approval", "Sent for approval"
        CANCELLED = "cancelled", "Cancelled"
        EXPIRED = "expired", "Expired"
        FAILED = "failed", "Couldn't be done"

    class Kind(models.TextChoices):
        CHANGE = "change", "Change"
        SENSITIVE = "sensitive", "Sensitive"

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="assistant_actions")
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    conversation = models.ForeignKey(AssistantConversation, null=True, blank=True, on_delete=models.CASCADE,
                                     related_name="actions")
    message = models.ForeignKey(AssistantMessage, null=True, blank=True, on_delete=models.SET_NULL, related_name="actions")
    action = models.CharField(max_length=40)
    kind = models.CharField(max_length=12, choices=Kind.choices)
    values = models.JSONField()
    card = models.JSONField(help_text="The title and the rows shown on the card, in plain words.")
    # What it was prepared from, so the person can correct a detail (editing.py): corrected, it is prepared again.
    inputs = models.JSONField(null=True, blank=True)
    fingerprint = models.CharField(max_length=64)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.WAITING, db_index=True)
    expires_at = models.DateTimeField()
    result = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    # The multi-step task this card belongs to (stage 4), if any: its outcome moves the task on.
    task = models.ForeignKey("AssistantTask", null=True, blank=True, on_delete=models.CASCADE, related_name="cards")

    class Meta:
        ordering = ["-created_at"]


class AssistantTask(UUIDPrimaryKeyModel):
    """A request that takes several steps.
    The plan is shown first and runs only after the person taps Start. Agreeing to the plan is not consent to its
    steps: a step that changes anything makes a card, and the task waits for the person's tap (ADR 0004, A8).
    Private to the person; kept with its conversation."""

    class Status(models.TextChoices):
        PLANNED = "planned", "Waiting for you to start it"
        RUNNING = "running", "Running"
        WAITING = "waiting", "Waiting for you"
        DONE = "done", "Done"
        CANCELLED = "cancelled", "Cancelled"
        STOPPED = "stopped", "Stopped"

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="assistant_tasks")
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    conversation = models.ForeignKey(AssistantConversation, null=True, blank=True, on_delete=models.CASCADE,
                                     related_name="tasks")
    message = models.ForeignKey(AssistantMessage, null=True, blank=True, on_delete=models.SET_NULL, related_name="tasks")
    goal = models.CharField(max_length=300)
    # [{"text": str, "uses": str, "status": "pending"|"running"|"waiting"|"done"|"skipped"|"failed", "result": str}]
    steps = models.JSONField(default=list)
    current = models.PositiveSmallIntegerField(default=0)  # the step being worked on
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PLANNED, db_index=True)
    stop_reason = models.CharField(max_length=300, blank=True)
    phone = models.BooleanField(default=False)  # planned in the FamilyAI app: its steps may use the phone
    # The signed-in session that started it: its steps open pages as that session could. Signing out stops the task.
    session = models.ForeignKey("authn.AuthSession", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    cost_usd = models.DecimalField(max_digits=8, decimal_places=4, default=Decimal("0"))
    limit_usd = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("0.50"))
    # One worker at a time: whoever holds an unexpired lease runs the next step.
    lease_until = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    deadline = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]


class AssistantTaskEvent(models.Model):
    """What happened to a task, in plain words, for the activity history."""

    task = models.ForeignKey(AssistantTask, on_delete=models.CASCADE, related_name="events")
    at = models.DateTimeField(auto_now_add=True)
    text = models.CharField(max_length=300)

    class Meta:
        ordering = ["at", "id"]


class AssistantMemory(UUIDPrimaryKeyModel):
    """One short fact about the person (stage 5): a preference, a fact about them, or a routine. Never a copy of a
    family record: those are always read live. Private to the person; the console can't reach it."""

    class Kind(models.TextChoices):
        PREFERENCE = "preference", "Preference"
        FACT = "fact", "About you"
        ROUTINE = "routine", "Routine"
        RULE = "rule", "Your instruction"

    class Origin(models.TextChoices):
        SAID = "said", "You told it"
        INFERRED = "inferred", "It noticed"

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="assistant_memories")
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    text = models.CharField(max_length=200)
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.PREFERENCE)
    origin = models.CharField(max_length=10, choices=Origin.choices)
    message = models.ForeignKey(AssistantMessage, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        indexes = [models.Index(fields=["account", "family_group"])]


class AssistantMemoryEvent(models.Model):
    """Each add, change and delete of a memory, with the old and new text and who made it (stage 5). Deleted with
    the memories when the person deletes all, switches memory off with "delete all", or the account goes."""

    class Change(models.TextChoices):
        ADDED = "added", "Added"
        CHANGED = "changed", "Changed"
        DELETED = "deleted", "Deleted"

    class By(models.TextChoices):
        AI = "ai", "FamilyAI"
        PERSON = "person", "You"

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    memory_id = models.UUIDField(db_index=True)
    change = models.CharField(max_length=8, choices=Change.choices)
    old_text = models.CharField(max_length=200, blank=True)
    new_text = models.CharField(max_length=200, blank=True)
    by = models.CharField(max_length=8, choices=By.choices)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at"]


class AssistantBriefing(UUIDPrimaryKeyModel):
    """One daily briefing (stage 6): the lists as the person could see them when it was made. Its notification says
    only that it's ready; the details open in the app. Kept 30 days."""

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="assistant_briefings")
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    on = models.DateField(help_text="The person's local date.")
    sections = models.JSONField(default=list)  # [{"key", "title", "items": [{"text", "type", "id"}], "empty"}]
    summary = models.CharField(max_length=300, blank=True)
    cost_usd = models.DecimalField(max_digits=8, decimal_places=4, default=Decimal("0"))
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["account", "family_group", "on"], name="uniq_assistant_briefing")]


class AssistantJob(UUIDPrimaryKeyModel):
    """Background mode (stage 9; ADR 0005 C69): one long question the server works on by itself. Goes with its
    conversation."""

    class Status(models.TextChoices):
        OFFERED = "offered", "Offered"
        RUNNING = "running", "Working"
        DONE = "done", "Ready"
        CANCELLED = "cancelled", "Cancelled"
        STOPPED = "stopped", "Stopped"

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="assistant_jobs")
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    conversation = models.ForeignKey(AssistantConversation, on_delete=models.CASCADE, related_name="jobs")
    message = models.ForeignKey(AssistantMessage, on_delete=models.CASCADE, related_name="jobs")  # the answer offering it
    session = models.ForeignKey("authn.AuthSession", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    question = models.CharField(max_length=1000)
    minutes = models.PositiveSmallIntegerField(default=1)  # the AI's estimate
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OFFERED)
    reason = models.CharField(max_length=300, blank=True, default="")
    # The texts it needs (C71): {"from", "to", "money", ...}. The phone sends them when the person starts it.
    texts_range = models.JSONField(null=True, blank=True)
    # Those texts, encrypted, only until a worker takes the job; then, or when it ends any other way, emptied.
    texts_encrypted = models.TextField(blank=True, default="")
    taken = models.BooleanField(default=False)  # a worker has it
    limit_usd = models.DecimalField(max_digits=8, decimal_places=4, default=0)
    cost_usd = models.DecimalField(max_digits=8, decimal_places=4, default=0)
    started_at = models.DateTimeField(null=True, blank=True)
    deadline = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    seen_at = models.DateTimeField(null=True, blank=True)
    notification = models.ForeignKey("notifications.Notification", null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["account"], condition=models.Q(status="running"),
                                               name="one_running_assistant_job")]


class AssistantReminder(UUIDPrimaryKeyModel):
    """A reminder the person asked for (stage 6), sent as a scheduled notification."""

    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        SENT = "sent", "Sent"
        CANCELLED = "cancelled", "Cancelled"

    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="assistant_reminders")
    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    text = models.CharField(max_length=200)
    # Kept to ask again when usage refreshes (C67); emptied once it's asked or not wanted.
    question = models.CharField(max_length=1000, blank=True, default="")
    remind_at = models.DateTimeField()
    # How long before `remind_at` it comes (notifications/lead.py), where it is about, and the app whose
    # phone also rings like an alarm at the time ("" = it doesn't).
    minutes = models.JSONField(default=list, blank=True)
    place = models.CharField(max_length=300, blank=True, default="")
    ring = models.CharField(max_length=12, blank=True, default="")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.SCHEDULED)
    # How it repeats (common/repeats.py). "" = once. A repeating one is one waiting row; after its last
    # notice the sweep makes the next one as a new row and clears this on the old one, so the old one stays in the list.
    repeat = models.CharField(max_length=8, blank=True, default="", db_default="")
    repeat_every = models.PositiveSmallIntegerField(default=1, db_default=1)
    repeat_days = models.JSONField(null=True, blank=True)
    repeat_until = models.DateField(null=True, blank=True)
    repeat_from = models.DateField(null=True, blank=True)  # the first day, so "the 31st" survives a short month
    # The last of its notices; all of them name it as their source.
    notification = models.ForeignKey("notifications.Notification", null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+")
    action = models.ForeignKey(PendingAction, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["remind_at"]
