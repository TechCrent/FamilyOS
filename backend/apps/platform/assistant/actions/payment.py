"""Record a payment received against a contribution due (Sensitive; stage 4.6). Runs finance's
own `pay_due` as the person, a manager of the fund or a keeper of one of its accounts; into an account someone else
keeps, it waits for that keeper's yes. Nothing is paid: it notes money that has already
arrived in one of the fund's accounts. Confirm needs the password or the phone's lock (ADR 0004, A5)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django.utils import timezone

from . import Action, ActionError, Field, Prepared, date, text
from apps.platform.common.text import money_text


def _manageable_entities(account, family_group):
    from apps.departments.finance.services import access_of, visible_entities

    out = []
    for entity in visible_entities(account=account, family_group=family_group):
        a = access_of(account, entity)
        if (a.manage or a.keeper) and not a.via_emergency:
            out.append(entity)
    return out


def _words(value) -> list[str]:
    return [w for w in " ".join(str(value or "").split()).lower().split() if w]


def _unpaid(entities) -> list:
    from apps.departments.finance.models import ContributionDue

    return list(ContributionDue.objects.filter(
        plan__entity__in=entities, status__in=(ContributionDue.Status.DUE, ContributionDue.Status.PARTIALLY_PAID))
        .select_related("plan", "plan__entity", "contributor"))


def _accounts(due, account) -> list:
    """Where this person may record it: a manager in any account, a keeper in their own. Never a multi-account itself."""
    from apps.departments.finance.keepers import may_move
    from apps.departments.finance.models import FinancialAccount
    from apps.departments.finance.services import access_of

    found = FinancialAccount.objects.filter(entity=due.plan.entity, is_archived=False, currency=due.plan.currency).exclude(
        status__in=(FinancialAccount.Status.CLOSED, FinancialAccount.Status.FROZEN)).exclude(
        account_type=FinancialAccount.AccountType.MULTI).select_related("entity", "parent", "keeper__person", "held_by")
    return list(found) if access_of(account, due.plan.entity).manage else [a for a in found if may_move(account, a)]


class RecordDuePayment(Action):
    code = "record_due_payment"
    kind = "sensitive"
    label = "Record a contribution payment"
    done = "Payment recorded"

    def prepare(self, *, account, family_group, contributor="", fund="", amount="", into_account="", paid_on="",
                due_date="", reference="", due="", **kw) -> Prepared:
        from apps.departments.finance.keepers import answers_for, may_move, place_label

        entities = _manageable_entities(account, family_group)
        if not entities:
            raise ActionError("You don't manage any fund's money, so you can't record payments.")
        dues = _unpaid(entities)
        who, which = _words(contributor), _words(fund)
        if due:  # chosen from the list
            dues, which, due_date = [d for d in dues if str(d.id) == due], [], ""
        elif not who:
            raise ActionError("Say who the payment is from.")
        else:
            dues = [d for d in dues if all(w in str(d.contributor).lower() for w in who)]
        if which:
            dues = [d for d in dues if all(w in f"{d.plan.entity.name} {d.plan.name}".lower() for w in which)]
        if due_date:
            day = date(due_date, what="due date", allow_past=True)
            dues = [d for d in dues if d.due_on == day]
        if not dues:
            raise ActionError("No unpaid contribution you manage matches that.")
        if len(dues) > 1:
            listed = "; ".join(f"{d.plan.entity.name} ({d.plan.name}), due {d.due_on:%d %b %Y}" for d in dues[:6])
            raise ActionError(f"More than one unpaid contribution matches: {listed}. Say which fund and due date.")
        due = dues[0]
        try:
            value = Decimal(str(amount).replace(",", "").strip()) if str(amount or "").strip() else due.outstanding
        except InvalidOperation as exc:
            raise ActionError("The amount must be a number.") from exc
        if value <= 0:
            raise ActionError("The amount must be more than zero.")
        if value > due.outstanding:
            raise ActionError(f"That's more than the {money_text(due.plan.currency, due.outstanding)} still owed.")
        accounts = _accounts(due, account)
        named = _words(into_account)
        if named:
            accounts = [a for a in accounts if str(a.id) == into_account] or [a for a in accounts if all(w in place_label(a).lower() for w in named)]
        if len(accounts) != 1:
            if not accounts:
                raise ActionError(f"{due.plan.entity.name} has no open {due.plan.currency} account by that name.")
            raise ActionError("Say which account it went into: " + ", ".join(place_label(a) for a in accounts[:8]) + ".")
        into = accounts[0]
        day = date(paid_on, what="date received", allow_past=True) if paid_on else timezone.localdate()
        if day > timezone.localdate():
            raise ActionError("The date received can't be in the future.")
        ref = text(reference, what="reference", limit=128, required=False)
        rows = [("Fund", due.plan.entity.name), ("Contribution", due.plan.name), ("From", str(due.contributor)),
                ("Due", f"{due.due_on:%a %d %b %Y}, {money_text(due.plan.currency, due.outstanding)} owed"),
                ("Amount received", money_text(due.plan.currency, value)), ("Into", place_label(into)),
                ("Date received", f"{day:%a %d %b %Y}")] + ([("Reference", ref)] if ref else []) + [
                ("Note", "This records money already received. Nothing is paid or sent." if may_move(account, into) else
                 f"It counts once {answers_for(into) or 'its keeper'} confirms it.")]
        return Prepared(title="Record this payment?", rows=rows, values={
            "due_id": str(due.id), "amount": str(value), "account_id": str(into.id), "date": day.isoformat(),
            "reference": ref})

    def fields(self, *, account, family_group, inputs, values, chosen=None) -> list[Field]:
        from apps.departments.finance.keepers import place_label

        dues = _unpaid(_manageable_entities(account, family_group))
        chosen = str((chosen or {}).get("due") or values["due_id"])
        same = chosen == values["due_id"]
        due = next((d for d in dues if str(d.id) == chosen), None)
        accounts = _accounts(due, account) if due else []
        into = values["account_id"] if same else str(accounts[0].id) if len(accounts) == 1 else ""
        return [
            Field("due", "Contribution", chosen if due else "", "choice", required=True, reload=True, options=tuple(
                (str(d.id), f"{d.contributor}: {d.plan.entity.name}, {d.plan.name}, due {d.due_on:%d %b %Y}") for d in dues)),
            Field("amount", "Amount received", values["amount"] if same or not due else str(due.outstanding), "number", required=True, depends=True, money=True),
            Field("into_account", "Into", into, "choice", tuple((str(a.id), place_label(a)) for a in accounts), required=True, depends=True),
            Field("paid_on", "Date received", values["date"], "date", required=True),
            Field("reference", "Reference", values["reference"], extra=not values["reference"])]

    def run(self, *, account, family_group, values) -> dict:
        from apps.departments.finance.keepers import answers_for
        from apps.departments.finance.models import ContributionDue, DuePaymentNotice
        from apps.departments.finance.services import pay_due
        from apps.platform.common.exceptions import ValidationPlatformError

        due = ContributionDue.objects.select_related("plan", "plan__entity").filter(
            id=values["due_id"], plan__entity__family_group=family_group).first()
        if due is None:
            raise ValidationPlatformError("That contribution is no longer there.")
        done = pay_due(actor=account, due=due, amount=Decimal(values["amount"]), account_id=values["account_id"],
                       date=values["date"], external_reference=values["reference"])
        waits = {"waiting_for": answers_for(done.account)} if isinstance(done, DuePaymentNotice) else {}
        return {**waits, "type": "FinancialEntity", "id": str(due.plan.entity_id),
                "label": f"{values['amount']} {due.plan.currency} from {due.contributor}"}
