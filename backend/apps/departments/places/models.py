"""What businesses and properties have in common: requests about them, successors and handovers.

The records themselves stay in their own departments. A row here points at one by type and id (`target_type`,
`target_id`), and registry.py knows how to find it and what may be done with it."""

from django.conf import settings
from django.db import models

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel


class PlaceRequest(UUIDPrimaryKeyModel, TimeStampedModel):
    """Something asked about a place, and what became of it. The answer itself is an ordinary approval request, so it shows
    in "Needs you" on the phone and the console. An approval counts only when this row holds its id."""

    class Kind(models.TextChoices):
        REGISTER = "register", "Register"
        TO_FAMILY = "to_family", "Make it a family one"
        TO_PRIVATE = "to_private", "Make it private"
        DELETE = "delete", "Delete"
        CLAIM = "claim", "Confirm a share"
        SHARE_CHANGE = "share_change", "Change a share"
        CLOSE_DEAL = "close_deal", "Close a deal"
        BUILD_COST = "build_cost", "Agree a building cost"
        BUILD_LIMIT = "build_limit", "Raise a building limit"
        UPKEEP_LIMIT = "upkeep_limit", "Raise an upkeep limit"

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting for an answer"
        SENT_BACK = "sent_back", "Sent back for more information"
        DONE = "done", "Done"  # a delete: hidden, and can be restored for 30 days
        REJECTED = "rejected", "Turned down"
        WITHDRAWN = "withdrawn", "Withdrawn"
        LAPSED = "lapsed", "No longer possible"
        FAILED = "failed", "Could not be carried out"
        RESTORED = "restored", "Restored"
        ERASED = "erased", "Erased"  # never used: gone for good after 30 days
        KEPT = "kept", "Kept hidden"  # had real records: stays hidden, records kept

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    target_type = models.CharField(max_length=32)  # business, property, business_interest, property_interest, ...
    target_id = models.UUIDField(db_index=True)
    target_name = models.CharField(max_length=255)
    # Private: only the owner ever sees this row, whoever holds the console or a role.
    private = models.BooleanField(default=False)
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    reason = models.TextField(blank=True)
    approval = models.ForeignKey("approvals.ApprovalRequest", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.WAITING, db_index=True)
    # What it looked like when asked: if it differs when approved, the request lapses.
    fingerprint = models.CharField(max_length=64, blank=True)
    details = models.JSONField(default=dict, blank=True)
    cascaded = models.JSONField(default=dict, blank=True, help_text="What was hidden with it, so a restore brings back exactly that.")
    note = models.TextField(blank=True)
    # One adult in the family: a deletion goes ahead by itself after this.
    goes_ahead_at = models.DateTimeField(null=True, blank=True, db_index=True)
    restorable_until = models.DateTimeField(null=True, blank=True, db_index=True)
    restored_at = models.DateTimeField(null=True, blank=True)
    restored_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["family_group", "status"]), models.Index(fields=["target_type", "target_id"])]
        constraints = [models.UniqueConstraint(fields=["target_type", "target_id", "kind"], condition=models.Q(status__in=["waiting", "sent_back"]),
                                               name="uniq_open_place_request")]


class PlaceSuccessor(UUIDPrimaryKeyModel, TimeStampedModel):
    """Who takes over a private place if its owner dies, leaves or is seriously ill. They are asked, and say yes or no."""

    class Answer(models.TextChoices):
        ASKED = "asked", "Asked"
        YES = "yes", "Agreed"
        NO = "no", "Declined"

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    owner = models.ForeignKey("identity.Person", on_delete=models.CASCADE, related_name="+")
    target_type = models.CharField(max_length=32, blank=True)  # blank: every private place they own
    target_id = models.UUIDField(null=True, blank=True, db_index=True)
    position = models.PositiveSmallIntegerField(default=1)
    person = models.ForeignKey("identity.Person", on_delete=models.CASCADE, related_name="+")
    answer = models.CharField(max_length=8, choices=Answer.choices, default=Answer.ASKED)
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["position", "created_at"]


class Handover(UUIDPrimaryKeyModel, TimeStampedModel):
    """A private place whose owner died, left, or is seriously ill, on its way to someone else. While it is open the place is
    frozen (or run by a caretaker): nothing is sold, deleted, shared or given a new owner."""

    class Cause(models.TextChoices):
        DEATH = "death", "Death"
        LEFT = "left", "Left the family"
        ILLNESS = "illness", "Serious illness"
        SUSPENDED = "suspended", "Suspended for now"  # freezes only: nobody is offered it

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting"  # the 72 hours, or for a new console holder
        OFFERED = "offered", "Offered"
        CHOOSING = "choosing", "The console and an adult are choosing"
        CARETAKER = "caretaker", "Looked after"
        DONE = "done", "Handed over"
        CANCELLED = "cancelled", "Called off"  # corrected, recovered or back again

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="+")
    target_type = models.CharField(max_length=32)
    target_id = models.UUIDField(db_index=True)
    target_name = models.CharField(max_length=255)
    from_person = models.ForeignKey("identity.Person", on_delete=models.CASCADE, related_name="+")
    cause = models.CharField(max_length=12, choices=Cause.choices)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.WAITING, db_index=True)
    starts_at = models.DateTimeField()
    offered_to = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    offer_ends_at = models.DateTimeField(null=True, blank=True)
    passed_over = models.JSONField(default=list, blank=True, help_text="Successors who declined or could not take it, by person id.")
    to_person = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    approval = models.ForeignKey("approvals.ApprovalRequest", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["target_type", "target_id"],
                                               condition=models.Q(status__in=["waiting", "offered", "choosing", "caretaker"]),
                                               name="uniq_open_handover")]
