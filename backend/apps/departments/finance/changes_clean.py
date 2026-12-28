"""The daily clean-up of deleted records (a part of finance_daily_task; safe to run again and again).

Thirty days after a delete was approved it can no longer be restored. Then:
  - something never used (no ledger entries, no records of any kind) is erased for good;
  - anything with real records stays hidden for good, with every record kept, so other books and past reports
    still add up. Nothing is ever cascaded away.
Requests nobody answered in 14 days lapse."""

from __future__ import annotations

import datetime
import logging

from django.db import transaction
from django.db.models import ProtectedError
from django.utils import timezone

from . import changes_checks as chk
from apps.platform.audit.services import record_audit
from .changes import ASK_VALID_DAYS, S, _finish
from .models import Budget, ContributionPlan, FinancialAccount, FinancialEntity, Investment, LedgerAccount
from .models_changes import FinanceChange

log = logging.getLogger(__name__)


def run(now=None) -> dict:
    now = now or timezone.now()
    out = {"erased": 0, "kept": 0, "lapsed": 0}
    for c in FinanceChange.objects.filter(kind="delete", status=S.DONE, restorable_until__lt=now):
        with transaction.atomic():
            c = FinanceChange.objects.select_for_update().get(pk=c.pk)
            if c.status != S.DONE:
                continue
            ok = _erase(c)
            c.status, c.closed_at = (S.ERASED if ok else S.KEPT), now
            c.note = "Erased for good: it was never used." if ok else "Kept hidden: it has real records, which are kept."
            c.save(update_fields=["status", "closed_at", "note", "updated_at"])
            record_audit(department="D07", action="finance.change_erased" if ok else "finance.change_kept",
                         summary=f"{'Erased' if ok else 'Kept hidden'}: {c.get_target_type_display() if hasattr(c, 'get_target_type_display') else c.target_type} "
                                 f"{c.target_name}, deleted at {c.requester}'s request"[:255], actor=None,
                         family_group=c.family_group, object_type="FinanceChange", object_id=str(c.id))
            out["erased" if ok else "kept"] += 1
    stale = now - datetime.timedelta(days=ASK_VALID_DAYS)
    for c in FinanceChange.objects.filter(status=S.WAITING, created_at__lt=stale):
        with transaction.atomic():
            c = FinanceChange.objects.select_for_update().get(pk=c.pk)
            if c.status == S.WAITING:
                _finish(c, S.LAPSED, "Nobody answered in 14 days.")
                out["lapsed"] += 1
    return out


def _erase(change) -> bool:
    """True when erased, False when it has to stay (it has records, or something still points at it)."""
    found = chk.find_deleted(change.family_group, change.target_type, change.target_id)
    if found is None:
        return True  # already gone
    obj, entity = found
    t = change.target_type
    if t in ("account", "book") and chk.has_history(t, obj):
        return False
    if t in ("investment", "plan") and chk.has_history(t, obj):
        return False
    if _has_documents(change, obj):
        return False
    try:
        with transaction.atomic():
            if t == "account":
                _erase_account(obj)
            elif t == "book":
                for a in FinancialAccount.all_objects.filter(entity=obj).order_by("-parent_id"):
                    _erase_account(a)
                obj.delete()
            else:
                obj.delete()
    except ProtectedError:
        log.info("finance clean-up kept %s %s: something still points at it", t, change.target_id)
        return False
    return True


def _has_documents(change, obj) -> bool:
    """Documents attached to it (or, for a book, to anything in it) keep it hidden rather than erased."""
    from apps.departments.documents.models import DocumentLink

    ids = {str(obj.id)}
    if change.target_type == "book":
        ids |= {str(i) for i in FinancialAccount.all_objects.filter(entity=obj).values_list("id", flat=True)}
        ids |= {str(i) for i in Investment.all_objects.filter(entity=obj).values_list("id", flat=True)}
    return DocumentLink.objects.filter(family_group=change.family_group, record_id__in=ids).exists()


def _erase_account(fa) -> None:
    for place in FinancialAccount.all_objects.filter(parent=fa):
        _erase_account(place)
    ledger_id = fa.ledger_account_id
    fa.delete()
    if ledger_id:
        LedgerAccount.objects.filter(id=ledger_id).delete()
