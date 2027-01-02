"""D07 Family Finance and Accounting.

Multiple independent financial contexts (people, households, funds, trusts),
never one shared family ledger (§2, §4.2). Every financial entity keeps its own
double-entry ledger: users record transactions, payments, claims, loans and
contributions, and each money movement posts a balanced journal behind the
scenes (§4.1, §60.6). Posted journals are never edited; corrections are
reversals (§4.4). Business accounting stays in D06.
"""

from __future__ import annotations

import secrets
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.platform.common.home import home_currency
from apps.platform.common.models import SoftArchiveModel, TimeStampedModel, UUIDPrimaryKeyModel

from . import charge_scope
from .managers import NotArchivedManager, NotDeletedManager

MONEY = {"max_digits": 18, "decimal_places": 2}
RATE = {"max_digits": 20, "decimal_places": 8}
ZERO = Decimal("0.00")


def _ref(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(4).upper()}"


class FinancialEntity(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    class EntityType(models.TextChoices):
        PERSON = "person", "Individual member"
        HOUSEHOLD = "household", "Household"
        BRANCH = "branch", "Family branch"
        FAMILY_FUND = "family_fund", "Family fund"
        PURPOSE_FUND = "purpose_fund", "Purpose-specific fund"
        TRUST = "trust", "Trust"
        OTHER = "other", "Other authorised entity"
        BUSINESS = "business", "Business"
        PROPERTY = "property", "Property"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ACTIVE = "active", "Active"
        INACTIVE = "inactive", "Inactive"
        CLOSED = "closed", "Closed"
        HISTORICAL = "historical", "Historical"

    family_group = models.ForeignKey(
        "families.FamilyGroup",
        on_delete=models.CASCADE,
        related_name="financial_entities",
    )
    public_id = models.CharField(max_length=32, unique=True, editable=False)
    name = models.CharField(max_length=255)
    entity_type = models.CharField(max_length=32, choices=EntityType.choices)
    status = models.CharField(
        max_length=32, choices=Status.choices, default=Status.DRAFT, db_index=True
    )
    description = models.TextField(blank=True)
    primary_currency = models.CharField(max_length=8, default=home_currency)
    jurisdiction = models.CharField(max_length=128, blank=True)
    owner_person = models.ForeignKey(
        "identity.Person",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="owned_financial_entities",
        help_text="Optional personal context owner; null for collective entities.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_financial_entities",
    )
    metadata = models.JSONField(default=dict, blank=True)
    # Fund configuration (§10.2) - meaningful for fund-type entities.
    purpose = models.TextField(blank=True)
    restricted = models.BooleanField(
        default=False, help_text="Restricted fund: money may only be used for its stated purpose."
    )
    # Approvers are the fund's "approve" grants, or else the family-wide approvers (FamilyFinanceApprover). One approval
    # is always enough. `keeper` and `second_keeper` are no longer used: each account has its own keeper
    #. They stay for one release, so that change can be undone.
    keeper = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    second_keeper = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    default_account = models.ForeignKey("FinancialAccount", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                        help_text="Where money requests are paid from unless a manager picks another.")
    # Payment authorisation policy (§18.3): every payment needs one approver other than
    # its preparer. One approval is always enough, however
    # many approvers there are (the two-approval threshold was removed).

    # A book deleted with approval is archived, and its default manager hides it (changes.py).
    objects = NotArchivedManager()
    all_objects = models.Manager()

    class Meta:
        verbose_name_plural = "financial entities"
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if not self.public_id:
            self.public_id = f"FIN-{secrets.token_hex(5).upper()}"
        super().save(*args, **kwargs)

    @property
    def is_personal(self) -> bool:
        """Private money: someone's own book, or the book of a private business or property (place_ownership.py)."""
        return self.entity_type == self.EntityType.PERSON or self.owner_person_id is not None


class LedgerAccount(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """Chart of accounts (§4.3), one per financial entity. Income and expense
    accounts double as the categories people pick when recording money."""

    class Kind(models.TextChoices):
        ASSET = "asset", "Asset"
        LIABILITY = "liability", "Liability"
        EQUITY = "equity", "Equity / net assets"
        INCOME = "income", "Income"
        EXPENSE = "expense", "Expense"

    entity = models.ForeignKey(FinancialEntity, on_delete=models.CASCADE, related_name="ledger_accounts")
    code = models.CharField(max_length=16)
    name = models.CharField(max_length=128)
    kind = models.CharField(max_length=16, choices=Kind.choices)
    system_role = models.CharField(
        max_length=32, blank=True,
        help_text="Set on accounts the system posts to (opening_equity, contributions, "
        "reimbursements_payable, loans_receivable, loans_payable, interest_income, "
        "interest_expense, fx_difference).",
    )

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(fields=["entity", "code"], name="uniq_ledger_code_per_entity"),
        ]

    @property
    def debit_normal(self) -> bool:
        return self.kind in (self.Kind.ASSET, self.Kind.EXPENSE)


class FinancialAccount(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """A real-world account (bank, mobile money, cash, loan...). Its balance
    lives on its own ledger account."""

    class AccountType(models.TextChoices):
        CASH = "cash", "Cash"
        BANK = "bank", "Bank"
        SAVINGS = "savings", "Savings"
        MOBILE_MONEY = "mobile_money", "Mobile money"
        INVESTMENT = "investment", "Investment"
        CREDIT = "credit", "Credit card / credit line"
        LIABILITY = "liability", "Loan or other liability"
        OTHER = "other", "Other"
        MULTI = "multi", "Multi-account"

    class Status(models.TextChoices):
        PROPOSED = "proposed", "Proposed"
        ACTIVE = "active", "Active"
        RESTRICTED = "restricted", "Restricted"
        FROZEN = "frozen", "Frozen"
        DORMANT = "dormant", "Dormant"
        CLOSED = "closed", "Closed"

    LIABILITY_TYPES = {AccountType.CREDIT, AccountType.LIABILITY}
    # What a multi-account's places may be. An "other" place is named in institution_name.
    PLACE_TYPES = {AccountType.CASH, AccountType.BANK, AccountType.SAVINGS, AccountType.MOBILE_MONEY, AccountType.OTHER}

    entity = models.ForeignKey(
        FinancialEntity, on_delete=models.CASCADE, related_name="accounts"
    )
    # Who physically holds this money. Null: nobody yet, or a personal book.
    # A place always has its multi-account's keeper; keepers.py changes them together.
    keeper = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="kept_accounts")
    # Held by a relative who doesn't use the app, and recorded by people who do.
    # Never together with a keeper. A place has its multi-account's `held_by`; the recorders are only on the multi-account.
    held_by = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.PROTECT, related_name="held_accounts")
    recorders = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="recorded_accounts")
    # The multi-account this is a place of. One level only: a multi-account has no parent and no ledger account.
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="places")
    name = models.CharField(max_length=255)
    account_type = models.CharField(
        max_length=32, choices=AccountType.choices, default=AccountType.BANK
    )
    currency = models.CharField(max_length=8, default=home_currency)
    institution_name = models.CharField(max_length=255, blank=True)
    # Who runs it, and its own charges where they differ from that provider's (charges.py). `institution_name` keeps the name for older phones.
    provider = models.ForeignKey("finance.ChargeProvider", null=True, blank=True, on_delete=models.SET_NULL, related_name="accounts")
    charge_rates = models.JSONField(null=True, blank=True)
    masked_reference = models.CharField(
        max_length=64,
        blank=True,
        help_text="Masked account reference only; never store full secrets here.",
    )
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    ledger_account = models.OneToOneField(
        LedgerAccount, null=True, blank=True, on_delete=models.PROTECT, related_name="financial_account"
    )
    opened_on = models.DateField(null=True, blank=True)
    closed_on = models.DateField(null=True, blank=True)
    credit_limit = models.DecimalField(**MONEY, null=True, blank=True)
    interest_rate = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True)

    # An account deleted with approval is archived, and its default manager hides it (changes.py).
    objects = NotArchivedManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(condition=models.Q(keeper__isnull=True) | models.Q(held_by__isnull=True), name="kept_or_held_not_both"),
        ]

    @property
    def is_multi(self) -> bool:
        return self.account_type == self.AccountType.MULTI

    @property
    def is_kept(self) -> bool:
        """Someone has this money: a keeper, or a relative whose recorders write it down."""
        return self.keeper_id is not None or self.held_by_id is not None


class AccountHandover(UUIDPrimaryKeyModel, TimeStampedModel):
    """An account given to a keeper, and the balance they say they got. Handed over by the old keeper, it takes effect
    when the new one confirms; set by the console, it already has, and only the balance waits."""

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting for the new keeper"
        CONFIRMED = "confirmed", "Confirmed"
        DECLINED = "declined", "Declined"
        CANCELLED = "cancelled", "Cancelled"

    account = models.ForeignKey(FinancialAccount, on_delete=models.CASCADE, related_name="handovers")
    from_keeper = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    to_keeper = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    reason = models.TextField(blank=True)
    immediate = models.BooleanField(default=False, help_text="They were made the keeper at once; only the balance waits.")
    # [{"account_id", "name", "currency", "recorded", "counted"}], one for each place.
    balances = models.JSONField(default=list, blank=True)
    differs = models.BooleanField(default=False)
    note = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.WAITING)
    decided_at = models.DateTimeField(null=True, blank=True)
    reminded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["account"], condition=models.Q(status="waiting"), name="one_waiting_handover_per_account"),
        ]


class FinancialAccessGrant(UUIDPrimaryKeyModel, TimeStampedModel, SoftArchiveModel):
    """Explicit access to a financial entity - membership alone is insufficient.

    summary  - balances and reports, never individual transactions (§3.3)
    view     - everything, read-only
    manage   - record money, run budgets, funds, loans, prepare payments
    approve  - approve payments, claims and budgets, reopen periods (implies view)
    """

    class AccessLevel(models.TextChoices):
        SUMMARY = "summary", "Summary only"
        # Linked to the fund: may ask it for money, sees its summary (phase 1).
        MEMBER = "member", "Linked member"
        VIEW = "view", "View"
        MANAGE = "manage", "Manage"
        APPROVE = "approve", "Approve payments"

    entity = models.ForeignKey(
        FinancialEntity, on_delete=models.CASCADE, related_name="access_grants"
    )
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="financial_access_grants",
    )
    access_level = models.CharField(
        max_length=32, choices=AccessLevel.choices, default=AccessLevel.VIEW
    )
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="issued_financial_access_grants",
    )
    reason = models.TextField(blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["entity", "account", "access_level"],
                name="uniq_finance_access_level",
            )
        ]


class FamilyFinanceApprover(UUIDPrimaryKeyModel, TimeStampedModel):
    """A family-wide approver: approves for every family and purpose fund that has no
    approvers of its own. One or more per family."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="finance_approvers")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reason = models.TextField(blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["family_group", "account"], name="uniq_family_finance_approver")]


class ChildMoneyAccess(UUIDPrimaryKeyModel, TimeStampedModel):
    """Lets a child (under 18) see amounts in one fund, or in every fund they can already see,
    before they turn 18 (finance plan, Part A). Given by their parent or guardian, or the console's
    family manager, with a reason. It never lets a child manage, approve or hold money."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="child_money_access")
    child = models.ForeignKey("identity.Person", on_delete=models.CASCADE, related_name="money_access")
    # Empty: every fund the child can already see.
    entity = models.ForeignKey(FinancialEntity, null=True, blank=True, on_delete=models.CASCADE, related_name="child_access")
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    reason = models.TextField()
    ends_on = models.DateField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    ended_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    end_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]


class ChildMoneyGuardian(UUIDPrimaryKeyModel, TimeStampedModel):
    """Who looks after a child's own money for them: any adult in the family (a parent, brother or sister, aunt...),
    named by the family's manager with a reason. They keep the child's own books and investments;
    it opens nothing else of the child's, and ends by itself at 18."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="child_money_guardians")
    child = models.ForeignKey("identity.Person", on_delete=models.CASCADE, related_name="money_guardians")
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="looks_after_money_of")
    named_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    reason = models.TextField()
    ended_at = models.DateTimeField(null=True, blank=True)
    ended_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    end_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["family_group", "child", "account"], condition=Q(ended_at__isnull=True),
                                               name="one_live_money_guardian")]


class ExchangeRate(UUIDPrimaryKeyModel, TimeStampedModel):
    """Historical rates are kept, never overwritten (§63.6)."""

    family_group = models.ForeignKey("families.FamilyGroup", on_delete=models.CASCADE, related_name="exchange_rates")
    from_currency = models.CharField(max_length=3)
    to_currency = models.CharField(max_length=3)
    rate = models.DecimalField(**RATE)
    as_of = models.DateField()
    source = models.CharField(max_length=128, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-as_of"]
        constraints = [
            models.UniqueConstraint(fields=["family_group", "from_currency", "to_currency", "as_of"], name="uniq_rate_per_day"),
        ]


class AccountingPeriod(UUIDPrimaryKeyModel, TimeStampedModel):
    """Calendar-month periods, created as needed. A closed period accepts no
    postings until an approver reopens it with a reason (§47)."""

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"

    entity = models.ForeignKey(FinancialEntity, on_delete=models.CASCADE, related_name="periods")
    starts_on = models.DateField()
    ends_on = models.DateField()
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.OPEN)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)
    history = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-starts_on"]
        constraints = [
            models.UniqueConstraint(fields=["entity", "starts_on"], name="uniq_period_start"),
        ]


class JournalEntry(UUIDPrimaryKeyModel, TimeStampedModel):
    """A posted, balanced journal (§4.4). Immutable once created."""

    entity = models.ForeignKey(FinancialEntity, on_delete=models.PROTECT, related_name="journal_entries")
    number = models.PositiveIntegerField()
    date = models.DateField(help_text="Transaction date; decides the accounting period.")
    description = models.CharField(max_length=255)
    source_type = models.CharField(max_length=32, blank=True)
    source_id = models.CharField(max_length=64, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reversal_of = models.OneToOneField("self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversed_by")

    class Meta:
        ordering = ["-date", "-number"]
        verbose_name_plural = "journal entries"
        constraints = [
            models.UniqueConstraint(fields=["entity", "number"], name="uniq_journal_number"),
        ]

    @property
    def reference(self) -> str:
        return f"JE-{self.number:06d}"


class JournalLine(UUIDPrimaryKeyModel):
    """Amounts are in the entity's base currency; the original currency,
    amount and rate are kept alongside (§4.4, §49.1)."""

    entry = models.ForeignKey(JournalEntry, on_delete=models.CASCADE, related_name="lines")
    ledger_account = models.ForeignKey(LedgerAccount, on_delete=models.PROTECT, related_name="lines")
    debit = models.DecimalField(**MONEY, default=ZERO)
    credit = models.DecimalField(**MONEY, default=ZERO)
    currency = models.CharField(max_length=3)
    original_amount = models.DecimalField(**MONEY)
    exchange_rate = models.DecimalField(**RATE, default=Decimal("1"))
    memo = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(Q(debit__gt=0, credit=0) | Q(credit__gt=0, debit=0)),
                name="journal_line_one_sided_positive",
            ),
        ]


class Transaction(UUIDPrimaryKeyModel, TimeStampedModel):
    """What people record. Only settled actual transactions touch the ledger;
    pending ones are shown apart and expected ones are forecasts (§60.1)."""

    class Kind(models.TextChoices):
        INCOME = "income", "Income"
        EXPENSE = "expense", "Expense"
        TRANSFER = "transfer", "Transfer"
        CONTRIBUTION = "contribution", "Contribution"
        DISTRIBUTION = "distribution", "Distribution"
        REIMBURSEMENT = "reimbursement", "Reimbursement"
        LOAN_DISBURSEMENT = "loan_disbursement", "Loan paid out"
        LOAN_RECEIVED = "loan_received", "Loan received"
        LOAN_REPAYMENT = "loan_repayment", "Loan repayment"
        OPENING_BALANCE = "opening_balance", "Opening balance"
        INVESTED = "invested", "Money invested"
        INVESTMENT_RETURN = "investment_return", "Money back from an investment"

    class Status(models.TextChoices):
        EXPECTED = "expected", "Expected (forecast)"
        AWAITING = "awaiting", "Waiting for the keeper"  # recorded for, or moved to, someone else's account; not counted
        PENDING = "pending", "Pending"
        SETTLED = "settled", "Settled"
        RECONCILED = "reconciled", "Reconciled"
        DISPUTED = "disputed", "Disputed"
        REVERSED = "reversed", "Reversed"
        CANCELLED = "cancelled", "Cancelled"

    POSTED = {Status.SETTLED, Status.RECONCILED, Status.DISPUTED}

    entity = models.ForeignKey(FinancialEntity, on_delete=models.PROTECT, related_name="transactions")
    reference = models.CharField(max_length=16, unique=True, editable=False)
    kind = models.CharField(max_length=24, choices=Kind.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.SETTLED, db_index=True)
    date = models.DateField(db_index=True)
    amount = models.DecimalField(**MONEY)
    currency = models.CharField(max_length=3)
    exchange_rate = models.DecimalField(**RATE, default=Decimal("1"))
    description = models.CharField(max_length=255)
    account = models.ForeignKey(FinancialAccount, on_delete=models.PROTECT, related_name="transactions")
    to_account = models.ForeignKey(FinancialAccount, null=True, blank=True, on_delete=models.PROTECT, related_name="incoming_transfers")
    # A transfer into an account in another currency: what arrived, and its rate to base.
    to_amount = models.DecimalField(**MONEY, null=True, blank=True)
    to_exchange_rate = models.DecimalField(**RATE, null=True, blank=True)
    category = models.ForeignKey(LedgerAccount, null=True, blank=True, on_delete=models.PROTECT, related_name="categorised_transactions")
    counterparty = models.CharField(max_length=255, blank=True)
    external_reference = models.CharField(max_length=128, blank=True)
    document_id = models.UUIDField(null=True, blank=True, help_text="Supporting D11 document.")
    journal = models.OneToOneField(JournalEntry, null=True, blank=True, on_delete=models.PROTECT, related_name="transaction")
    reversal_journal = models.OneToOneField(JournalEntry, null=True, blank=True, on_delete=models.PROTECT, related_name="reversed_transaction")
    source_type = models.CharField(max_length=32, blank=True)
    source_id = models.CharField(max_length=64, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    reconciliation = models.ForeignKey("Reconciliation", null=True, blank=True, on_delete=models.SET_NULL, related_name="transactions")
    status_reason = models.TextField(blank=True)
    reminded_at = models.DateTimeField(null=True, blank=True)  # while it waits for a keeper
    # The payment this is the bank's or network's charge on (charges.py). They are confirmed, undone and corrected together.
    charge_of = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="charges")

    class Meta:
        ordering = ["-date", "-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["charge_of"], condition=Q(charge_of__isnull=False) & ~Q(status__in=["reversed", "cancelled"]),
                                    name="one_live_charge_per_payment"),
        ]

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = _ref("TX")
        new = self._state.adding
        super().save(*args, **kwargs)
        if new:
            charge_scope.note(self)


class TransactionRevision(UUIDPrimaryKeyModel, TimeStampedModel):
    """Every change to an expected amount, with who, when and why.
    `changes` maps a field to [old, new]."""

    transaction = models.ForeignKey(Transaction, on_delete=models.CASCADE, related_name="revisions")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=24)  # edited | arrived | cancelled | converted
    reason = models.TextField(blank=True)
    changes = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["created_at"]


class Reconciliation(UUIDPrimaryKeyModel, TimeStampedModel):
    """Matching an account's ledger to a statement (§63.3)."""

    class Status(models.TextChoices):
        BALANCED = "balanced", "Balanced"
        DISCREPANCY = "discrepancy", "Discrepancy"

    account = models.ForeignKey(FinancialAccount, on_delete=models.CASCADE, related_name="reconciliations")
    statement_date = models.DateField()
    statement_balance = models.DecimalField(**MONEY)
    ledger_balance = models.DecimalField(**MONEY)
    difference = models.DecimalField(**MONEY)
    status = models.CharField(max_length=16, choices=Status.choices)
    performed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-statement_date", "-created_at"]


class Budget(UUIDPrimaryKeyModel, TimeStampedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ACTIVE = "active", "Active"
        SUPERSEDED = "superseded", "Superseded by a revision"
        ARCHIVED = "archived", "Archived"

    entity = models.ForeignKey(FinancialEntity, on_delete=models.CASCADE, related_name="budgets")
    name = models.CharField(max_length=128)
    starts_on = models.DateField()
    ends_on = models.DateField()
    version = models.PositiveSmallIntegerField(default=1)
    revision_of = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="revisions")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    # Set when it is deleted with approval; the default manager then hides it (changes.py).
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)

    objects = NotDeletedManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ["-starts_on", "-version"]


class BudgetLine(UUIDPrimaryKeyModel):
    budget = models.ForeignKey(Budget, on_delete=models.CASCADE, related_name="lines")
    category = models.ForeignKey(LedgerAccount, on_delete=models.PROTECT, related_name="+")
    amount = models.DecimalField(**MONEY)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["budget", "category"], name="uniq_budget_category"),
        ]


class ContributionPlan(UUIDPrimaryKeyModel, TimeStampedModel):
    """An approved contribution rule for a fund (§10.3-10.4). Only the people
    named on it owe anything; the fund gets no access to their finances."""

    class Frequency(models.TextChoices):
        ONE_TIME = "one_time", "One time"
        MONTHLY = "monthly", "Monthly"
        QUARTERLY = "quarterly", "Quarterly"
        ANNUAL = "annual", "Annual"

    entity = models.ForeignKey(FinancialEntity, on_delete=models.CASCADE, related_name="contribution_plans")
    name = models.CharField(max_length=128)
    amount = models.DecimalField(**MONEY)
    currency = models.CharField(max_length=3)
    frequency = models.CharField(max_length=16, choices=Frequency.choices)
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True)
    mandatory = models.BooleanField(default=True)
    authority = models.CharField(max_length=255, help_text="The approved decision this rule rests on.")
    contributors = models.ManyToManyField("identity.Person", related_name="contribution_plans")
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    # Set when it is deleted with approval; the default manager then hides it (changes.py).
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)

    objects = NotDeletedManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ["name"]


class ContributionDue(UUIDPrimaryKeyModel, TimeStampedModel):
    class Status(models.TextChoices):
        DUE = "due", "Due"
        PARTIALLY_PAID = "partially_paid", "Partially paid"
        PAID = "paid", "Paid"
        WAIVED = "waived", "Waived"
        DISPUTED = "disputed", "Disputed"

    plan = models.ForeignKey(ContributionPlan, on_delete=models.CASCADE, related_name="dues")
    contributor = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="contribution_dues")
    due_on = models.DateField()
    amount_due = models.DecimalField(**MONEY)
    amount_paid = models.DecimalField(**MONEY, default=ZERO)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DUE)
    status_reason = models.TextField(blank=True)
    reminded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["due_on"]
        constraints = [
            models.UniqueConstraint(fields=["plan", "contributor", "due_on"], name="uniq_due_per_period"),
        ]

    @property
    def outstanding(self) -> Decimal:
        if self.status in (self.Status.WAIVED, self.Status.PAID):
            return ZERO
        return max(self.amount_due - self.amount_paid, ZERO)


class DuePaymentNotice(UUIDPrimaryKeyModel, TimeStampedModel):
    """A member saying "I've paid" a contribution they owe. It changes nothing until a keeper (or a
    manager) confirms the money arrived, which records the payment; a decline gives the member the
    reason."""

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting for the keeper"
        CONFIRMED = "confirmed", "Confirmed"
        DECLINED = "declined", "Declined"
        WITHDRAWN = "withdrawn", "Withdrawn"

    due = models.ForeignKey(ContributionDue, on_delete=models.CASCADE, related_name="notices")
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    amount = models.DecimalField(**MONEY)
    # Where it was paid, so that account's keeper confirms it. Null on older ones.
    account = models.ForeignKey(FinancialAccount, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    paid_on = models.DateField()
    reference = models.CharField(max_length=128, blank=True)
    note = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.WAITING)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decline_reason = models.TextField(blank=True)
    transaction = models.ForeignKey("Transaction", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["due"], condition=models.Q(status="waiting"), name="one_waiting_notice_per_due"),
        ]


class RegularPayment(UUIDPrimaryKeyModel, TimeStampedModel):
    """Money a book expects to pay out: a worker's wage, rent, a subscription."""

    class Frequency(models.TextChoices):
        ONE_TIME = "one_time", "Once"
        WEEKLY = "weekly", "Every week"
        MONTHLY = "monthly", "Every month"
        QUARTERLY = "quarterly", "Every three months"
        ANNUAL = "annual", "Every year"

    entity = models.ForeignKey(FinancialEntity, on_delete=models.CASCADE, related_name="regular_payments")
    name = models.CharField(max_length=128)
    payee = models.CharField(max_length=255)
    amount = models.DecimalField(**MONEY)
    currency = models.CharField(max_length=3)
    frequency = models.CharField(max_length=16, choices=Frequency.choices)
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True)
    account = models.ForeignKey(FinancialAccount, on_delete=models.PROTECT, related_name="+")
    category = models.ForeignKey(LedgerAccount, on_delete=models.PROTECT, related_name="+")
    note = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    stopped_reason = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["name"]


class PaymentDue(UUIDPrimaryKeyModel, TimeStampedModel):
    """One date a regular payment falls due. The keeper marks it; an approver takes note."""

    class Status(models.TextChoices):
        EXPECTED = "expected", "Expected"
        PART_PAID = "part_paid", "Part paid"
        PAID = "paid", "Paid"
        NOT_PAID = "not_paid", "Not paid"

    plan = models.ForeignKey(RegularPayment, on_delete=models.CASCADE, related_name="dues")
    due_on = models.DateField(db_index=True)
    amount_due = models.DecimalField(**MONEY)
    amount_paid = models.DecimalField(**MONEY, default=ZERO)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.EXPECTED, db_index=True)
    reason = models.TextField(blank=True, help_text="Why it wasn't paid, or not in full.")
    marked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    marked_at = models.DateTimeField(null=True, blank=True)
    waiting = models.BooleanField(default=False, db_index=True, help_text="The last marking still waits for an approver.")
    acknowledged_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    concern = models.TextField(blank=True)
    reminded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["due_on"]
        constraints = [models.UniqueConstraint(fields=["plan", "due_on"], name="uniq_payment_due_per_date")]

    @property
    def outstanding(self) -> Decimal:
        return max(self.amount_due - self.amount_paid, ZERO)


class PaymentRequest(UUIDPrimaryKeyModel, TimeStampedModel):
    """Money going out of an entity, under maker-checker (§18.4): the preparer
    can never approve, and initiation is not settlement (§18.5)."""

    class Kind(models.TextChoices):
        VENDOR = "vendor", "Vendor or bill"
        DISTRIBUTION = "distribution", "Fund distribution"
        REIMBURSEMENT = "reimbursement", "Reimbursement"
        LOAN_DISBURSEMENT = "loan_disbursement", "Loan disbursement"
        ASSISTANCE = "assistance", "Welfare assistance"
        OTHER = "other", "Other"
        # A member asks a fund for money.
        MEMBER_REQUEST = "member_request", "Money request"

    class Status(models.TextChoices):
        PENDING_APPROVAL = "pending_approval", "Pending approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        INITIATED = "initiated", "Initiated"
        SETTLED = "settled", "Settled"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"
        # Money requests only.
        REQUESTED = "requested", "Requested"
        RELEASED = "released", "Released"
        ACKNOWLEDGED = "acknowledged", "Released and acknowledged"
        NOT_RELEASED = "not_released", "Not released"
        DISPUTED = "disputed", "Concern raised"

    entity = models.ForeignKey(FinancialEntity, on_delete=models.PROTECT, related_name="payment_requests")
    reference = models.CharField(max_length=16, unique=True, editable=False)
    kind = models.CharField(max_length=24, choices=Kind.choices)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.PENDING_APPROVAL)
    amount = models.DecimalField(**MONEY)
    currency = models.CharField(max_length=3)
    from_account = models.ForeignKey(FinancialAccount, on_delete=models.PROTECT, related_name="+")
    category = models.ForeignKey(LedgerAccount, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    payee = models.CharField(max_length=255)
    payee_person = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    description = models.CharField(max_length=255)
    required_approvals = models.PositiveSmallIntegerField(default=1)
    prepared_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    executed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    provider_reference = models.CharField(max_length=128, blank=True)
    status_reason = models.TextField(blank=True)
    transaction = models.OneToOneField(Transaction, null=True, blank=True, on_delete=models.PROTECT, related_name="payment")
    source_type = models.CharField(max_length=32, blank=True)
    source_id = models.CharField(max_length=64, blank=True)
    # Money requests (phase 2). The requester asks; an approver decides; a keeper releases.
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    needed_by = models.DateField(null=True, blank=True)
    account_change_reason = models.TextField(blank=True)
    released_early = models.BooleanField(default=False, help_text="Released before anyone approved it.")
    self_requested = models.BooleanField(default=False, help_text="Released without an independent approval or releaser.")
    acknowledged_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    concern_reason = models.TextField(blank=True)
    # "I'll pay it back" (phase 4): releasing it creates a loan to the requester.
    is_loan = models.BooleanField(default=False)
    repay_by = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = _ref("PAY")
        super().save(*args, **kwargs)


class PaymentApproval(UUIDPrimaryKeyModel, TimeStampedModel):
    class Decision(models.TextChoices):
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    payment = models.ForeignKey(PaymentRequest, on_delete=models.CASCADE, related_name="approvals")
    approver = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    decision = models.CharField(max_length=16, choices=Decision.choices)
    reason = models.TextField(blank=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(fields=["payment", "approver"], name="one_decision_per_approver"),
        ]


class ExpenseClaim(UUIDPrimaryKeyModel, TimeStampedModel):
    """Spent personally on the entity's behalf (§24). The claimant sees their
    own claim without any access to the entity."""

    class Status(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        APPROVED = "approved", "Approved"
        PARTIALLY_APPROVED = "partially_approved", "Partially approved"
        REJECTED = "rejected", "Rejected"
        AWAITING_PAYMENT = "awaiting_payment", "Awaiting payment"
        REIMBURSED = "reimbursed", "Reimbursed"
        DISPUTED = "disputed", "Disputed"
        CANCELLED = "cancelled", "Cancelled"

    entity = models.ForeignKey(FinancialEntity, on_delete=models.PROTECT, related_name="expense_claims")
    reference = models.CharField(max_length=16, unique=True, editable=False)
    claimant = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="expense_claims")
    category = models.ForeignKey(LedgerAccount, on_delete=models.PROTECT, related_name="+")
    amount = models.DecimalField(**MONEY)
    currency = models.CharField(max_length=3)
    spent_on = models.DateField()
    description = models.CharField(max_length=255)
    receipt_document_id = models.UUIDField(null=True, blank=True)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.SUBMITTED)
    approved_amount = models.DecimalField(**MONEY, null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decision_reason = models.TextField(blank=True)
    possible_duplicate_of = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    accrual_journal = models.OneToOneField(JournalEntry, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    payment = models.OneToOneField(PaymentRequest, null=True, blank=True, on_delete=models.SET_NULL, related_name="claim")

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = _ref("CLM")
        super().save(*args, **kwargs)


class Loan(UUIDPrimaryKeyModel, TimeStampedModel):
    """A loan the entity gave (lent) or took (borrowed) (§12). A borrower who
    is a member sees their own loan. Recorded is not the same as verified (§12.4)."""

    class Direction(models.TextChoices):
        LENT = "lent", "Lent by this entity"
        BORROWED = "borrowed", "Borrowed by this entity"

    class Status(models.TextChoices):
        APPLICATION = "application", "Application"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        ACTIVE = "active", "Active"
        SETTLED = "settled", "Settled"
        WRITTEN_OFF = "written_off", "Written off"
        CANCELLED = "cancelled", "Cancelled"  # a family debt recorded by mistake, nobody had repaid it

    entity = models.ForeignKey(FinancialEntity, on_delete=models.PROTECT, related_name="loans")
    reference = models.CharField(max_length=16, unique=True, editable=False)
    direction = models.CharField(max_length=16, choices=Direction.choices)
    counterparty = models.CharField(max_length=255)
    counterparty_person = models.ForeignKey("identity.Person", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    principal = models.DecimalField(**MONEY)
    currency = models.CharField(max_length=3)
    annual_interest_rate = models.DecimalField(max_digits=7, decimal_places=4, default=Decimal("0"))
    # A family loan from a money request (phase 4) has no term or schedule, only an
    # optional date to pay it back by; older formal loans keep their term and schedule.
    term_months = models.PositiveSmallIntegerField(null=True, blank=True)
    first_due_on = models.DateField(null=True, blank=True)
    repay_by = models.DateField(null=True, blank=True)
    request = models.OneToOneField("PaymentRequest", null=True, blank=True, on_delete=models.SET_NULL, related_name="loan")
    purpose = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.APPLICATION)
    verified = models.BooleanField(default=False, help_text="Backed by a signed agreement or statement.")
    agreement_document_id = models.UUIDField(null=True, blank=True)
    principal_outstanding = models.DecimalField(**MONEY, default=ZERO)
    interest_paid = models.DecimalField(**MONEY, default=ZERO)
    last_interest_date = models.DateField(null=True, blank=True)
    # Interest up to last_interest_date that a payment didn't cover. It stays owed, and never earns interest itself.
    interest_unpaid = models.DecimalField(**MONEY, default=ZERO)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    status_reason = models.TextField(blank=True)
    # Family debt: a debt the family already had when it was recorded
    # (it moved no money into any account), when it was owed from, what the lender let go, and the reminder last sent.
    opening = models.BooleanField(default=False)
    owed_since = models.DateField(null=True, blank=True)
    forgiven = models.DecimalField(**MONEY, default=ZERO)
    last_reminded_on = models.DateField(null=True, blank=True)
    reminder_mark = models.CharField(max_length=40, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = _ref("LN")
        super().save(*args, **kwargs)


class RepaymentReport(UUIDPrimaryKeyModel, TimeStampedModel):
    """A borrower says "I've paid back X". It counts only once the keeper confirms it."""

    class Status(models.TextChoices):
        REPORTED = "reported", "Waiting for the keeper"
        CONFIRMED = "confirmed", "Confirmed"
        DECLINED = "declined", "Not confirmed"

    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="repayment_reports")
    amount = models.DecimalField(**MONEY)
    paid_on = models.DateField()
    note = models.CharField(max_length=255, blank=True)
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.REPORTED)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_reason = models.TextField(blank=True)
    transaction = models.ForeignKey(Transaction, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]


class FinanceEvent(UUIDPrimaryKeyModel, TimeStampedModel):
    """Per-entity history for the people who can see the entity (the platform
    audit chain holds the tamper-evident copy)."""

    entity = models.ForeignKey(FinancialEntity, on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=64)
    summary = models.CharField(max_length=255)
    object_type = models.CharField(max_length=32, blank=True)
    object_id = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["-created_at"]


# --- investments --------------------------------


class Investment(UUIDPrimaryKeyModel, TimeStampedModel):
    """Money put to work: a T-bill, a fixed deposit, coins, a stake in a relative's business...
    It belongs to one book (which decides who sees it) and names the family members who put
    money in. Finance never stores keys, seed phrases or passwords (spec §14.2): only where
    they are kept ("Recovery phrase in Ada's vault")."""

    class Kind(models.TextChoices):
        TBILL = "tbill", "Treasury bill"
        BOND = "bond", "Bond"
        FIXED_DEPOSIT = "fixed_deposit", "Fixed deposit"
        DIGITAL_ASSET = "digital_asset", "Digital asset"
        BUSINESS_STAKE = "business_stake", "Business stake"
        SHARES = "shares", "Shares and funds"
        REAL_ESTATE = "real_estate", "Real estate"
        OTHER = "other", "Other"

    class ReturnKind(models.TextChoices):
        PERCENT_YEAR = "percent_year", "Percentage a year"
        PERCENT_TOTAL = "percent_total", "Percentage over the term"
        AMOUNT = "amount", "Expected amount of profit"
        PROFIT_SHARE = "profit_share", "Share of profits"
        NOT_AGREED = "not_agreed", "Not agreed"

    class Access(models.TextChoices):
        MATURITY = "maturity", "On a maturity date"
        PAYOUTS = "payouts", "On payout dates"
        LOCK_IN = "lock_in", "Any time after a lock-in date"
        ON_REQUEST = "on_request", "On request"
        NOT_AGREED = "not_agreed", "Not agreed"

    class Frequency(models.TextChoices):
        ONCE = "once", "Once"
        MONTHLY = "monthly", "Monthly"
        QUARTERLY = "quarterly", "Quarterly"
        HALF_YEARLY = "half_yearly", "Half-yearly"
        YEARLY = "yearly", "Yearly"

    class Risk(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        CLOSED = "closed", "Closed"
        WRITTEN_OFF = "written_off", "Written off"

    class Confirmation(models.TextChoices):
        CONFIRMED = "confirmed", "Confirmed"
        UNCONFIRMED = "unconfirmed", "Recorded by the console, not yet confirmed"
        DISPUTED = "disputed", "Disputed"

    entity = models.ForeignKey(FinancialEntity, on_delete=models.PROTECT, related_name="investments")
    reference = models.CharField(max_length=16, unique=True, editable=False)
    name = models.CharField(max_length=255)
    kind = models.CharField(max_length=24, choices=Kind.choices)
    kind_other = models.CharField(max_length=120, blank=True, help_text="What it is, when the kind is Other.")
    # Where the money went: typed, with optional links to a contact, business or property.
    platform = models.CharField(max_length=255)
    contact_id = models.UUIDField(null=True, blank=True)
    business_id = models.UUIDField(null=True, blank=True)
    property_id = models.UUIDField(null=True, blank=True)
    external_reference = models.CharField(max_length=128, blank=True)
    currency = models.CharField(max_length=3)
    invested_on = models.DateField(help_text="The purchase date: when the money left.")
    # Bills, bonds and deposits: interest runs from here (empty: from the purchase date).
    start_on = models.DateField(null=True, blank=True)
    term_days = models.PositiveIntegerField(null=True, blank=True, help_text="Bills and deposits: how many days it runs.")
    face_value = models.DecimalField(**MONEY, null=True, blank=True, help_text="Bonds: what interest is worked on; the amount invested is the price paid.")
    amount_invested = models.DecimalField(**MONEY, help_text="All the money put in, top-ups included.")
    capital = models.DecimalField(**MONEY, default=ZERO, help_text="Money still in it (cost), after money taken out.")
    capital_base = models.DecimalField(**MONEY, default=ZERO, help_text="That cost in the book's currency, at the rates it went in.")
    paid_from = models.ForeignKey(FinancialAccount, null=True, blank=True, on_delete=models.PROTECT, related_name="+",
                                  help_text="Empty: paid from outside the books.")
    # Expected return.
    return_kind = models.CharField(max_length=16, choices=ReturnKind.choices, default=ReturnKind.NOT_AGREED)
    return_value = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    # When the money can be taken.
    access = models.CharField(max_length=16, choices=Access.choices, default=Access.NOT_AGREED)
    maturity_on = models.DateField(null=True, blank=True)
    first_payout_on = models.DateField(null=True, blank=True)
    payout_frequency = models.CharField(max_length=12, choices=Frequency.choices, blank=True)
    payout_amount = models.DecimalField(**MONEY, null=True, blank=True)
    lock_in_until = models.DateField(null=True, blank=True)
    expected_total = models.DecimalField(**MONEY, null=True, blank=True, help_text="Expected back at the end, if known.")
    # Paper trail.
    document_ids = models.JSONField(default=list, blank=True)
    notes = models.TextField(blank=True)
    risk = models.CharField(max_length=8, choices=Risk.choices, blank=True)
    # Digital assets (§6). Pointers only, never keys.
    network = models.CharField(max_length=64, blank=True)
    address = models.CharField(max_length=128, blank=True)
    keys_kept = models.CharField(max_length=255, blank=True, help_text="Where the keys are, never the keys themselves.")
    # Latest value, typed by hand (§6).
    value = models.DecimalField(**MONEY, null=True, blank=True)
    value_on = models.DateField(null=True, blank=True)
    value_source = models.CharField(max_length=120, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE, db_index=True)
    status_reason = models.TextField(blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    confirmation = models.CharField(max_length=16, choices=Confirmation.choices, default=Confirmation.CONFIRMED)
    dispute_reason = models.TextField(blank=True)
    # Alerts already sent ("2026-12-01:soon"), so each goes once.
    alerts_sent = models.JSONField(default=list, blank=True)
    # Roll-over plan: what happens at maturity (it is never posted by itself: the rate usually changes).
    rollover_kind = models.CharField(max_length=20, blank=True, default="none")
    rollover_for = models.CharField(max_length=8, blank=True, help_text="times, until or open")
    rollover_times = models.PositiveIntegerField(null=True, blank=True)
    rollover_until = models.DateField(null=True, blank=True)
    # What the person typed themselves (kept so top-ups and undoing them can move it and put it back exactly).
    typed_total = models.DecimalField(**MONEY, null=True, blank=True, help_text="The expected total as typed, before top-ups and withdrawals after it.")
    typed_total_at = models.DateTimeField(null=True, blank=True)
    maturity_from_term = models.BooleanField(default=False, help_text="The maturity date was worked out from the term (so a new start moves it).")
    typed_payout_base = models.DecimalField(**MONEY, null=True, blank=True, help_text="The principal the typed payment amount was typed for.")
    rolled_from = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="rolled_onward")
    # Set when it is deleted with approval; the default manager then hides it (changes.py).
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)

    objects = NotDeletedManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ["-invested_on", "-created_at"]

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = _ref("INV")
        super().save(*args, **kwargs)


class InvestmentInvestor(UUIDPrimaryKeyModel, TimeStampedModel):
    """A family member who put money in, with their amount or share when several did."""

    investment = models.ForeignKey(Investment, on_delete=models.CASCADE, related_name="investors")
    person = models.ForeignKey("identity.Person", on_delete=models.PROTECT, related_name="+")
    amount = models.DecimalField(**MONEY, null=True, blank=True)
    share = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True, help_text="Percentage of the investment.")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["investment", "person"], name="uniq_investment_investor")]


class InvestmentActivity(UUIDPrimaryKeyModel, TimeStampedModel):
    """Something that happened to an investment (§3). Money movements post to the book's
    ledger; nothing is deleted (mistakes are reversed with a reason)."""

    class Kind(models.TextChoices):
        INVESTED = "invested", "Invested"
        TOP_UP = "top_up", "Top-up"
        PAYOUT = "payout", "Payout received"
        WITHDRAWAL = "withdrawal", "Money taken out"
        MATURED = "matured", "Matured"
        ROLLED_OVER = "rolled_over", "Rolled over"
        VALUATION = "valuation", "Valuation"
        BUY = "buy", "Bought"
        SELL = "sell", "Sold"
        MOVE = "move", "Moved"
        FEE = "fee", "Fee"
        WRITTEN_OFF = "written_off", "Written off"
        REVERSAL = "reversal", "Reversed"

    investment = models.ForeignKey(Investment, on_delete=models.CASCADE, related_name="activity")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    date = models.DateField()
    amount = models.DecimalField(**MONEY, null=True, blank=True)
    account = models.ForeignKey(FinancialAccount, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    # For money coming back: the cost returned, and the gain (negative: a loss).
    capital = models.DecimalField(**MONEY, null=True, blank=True)
    gain = models.DecimalField(**MONEY, null=True, blank=True)
    # The cost added or released in the book's currency, so a reversal undoes it exactly.
    capital_base = models.DecimalField(**MONEY, null=True, blank=True)
    # Coins and units (digital assets, shares).
    asset = models.CharField(max_length=24, blank=True)
    quantity = models.DecimalField(max_digits=30, decimal_places=10, null=True, blank=True)
    price = models.DecimalField(max_digits=24, decimal_places=8, null=True, blank=True)
    tx_hash = models.CharField(max_length=128, blank=True)
    note = models.CharField(max_length=255, blank=True)
    document_id = models.UUIDField(null=True, blank=True)
    transaction = models.ForeignKey(Transaction, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    journal = models.ForeignKey(JournalEntry, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reverses = models.OneToOneField("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="reversed_by")
    rolled_into = models.ForeignKey(Investment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["date", "created_at"]


class LargePaymentAlert(UUIDPrimaryKeyModel, TimeStampedModel):
    """D19 Phase 5 keeper alert: tell the book's keepers about any payment out over this amount."""

    entity = models.OneToOneField(FinancialEntity, on_delete=models.CASCADE, related_name="large_payment_alert")
    threshold = models.DecimalField(**MONEY)
    set_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

from .models_changes import FinanceChange  # noqa: E402,F401  (kept in its own file)

from .models_debts import CostSplit, DebtChange, DebtEvent, DebtRepayment, PersonDebt  # noqa: E402,F401  (debts between people, in their own file)
from .models_family_debt import LoanPayment  # noqa: E402,F401  (family debt, in its own file)
from .models_charges import ChargeProvider  # noqa: E402,F401  (kept in its own file)
from .models_disputes import DecisionDispute  # noqa: E402,F401  (kept in its own file)
from .models_marks import MoneyMark  # noqa: E402,F401  (kept in its own file)
from .models_submissions import MoneySubmission  # noqa: E402,F401  (kept in its own file)
