"""What the family paid back on a debt it borrowed.

One row for each repayment, with how it split between interest and what was borrowed, and what the debt looked like
before it, so the latest one can be undone exactly. The money itself is in the ledger; this row only points to it."""

from django.conf import settings
from django.db import models

from apps.platform.common.models import TimeStampedModel, UUIDPrimaryKeyModel

from .models import MONEY, ZERO, FinancialAccount, Loan, Transaction


class LoanPayment(UUIDPrimaryKeyModel, TimeStampedModel):
    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="payments")
    account = models.ForeignKey(FinancialAccount, on_delete=models.PROTECT, related_name="+")
    transaction = models.OneToOneField(Transaction, null=True, blank=True, on_delete=models.SET_NULL, related_name="loan_payment")
    amount = models.DecimalField(**MONEY)
    principal = models.DecimalField(**MONEY)
    interest = models.DecimalField(**MONEY)
    paid_on = models.DateField()
    before_last_interest_date = models.DateField(null=True, blank=True)
    before_interest_unpaid = models.DecimalField(**MONEY, default=ZERO)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    undone_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-paid_on", "-created_at"]
