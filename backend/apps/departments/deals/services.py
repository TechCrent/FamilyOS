"""Setting up and looking after a deal: creating, editing, partners, copying, turning it into a business, calling it off.

Money moves are in moves.py and the closing in closing.py. Everything here takes the account doing it and checks the same
rules the screens use (access.py), so a button the server wouldn't accept is never shown."""

from __future__ import annotations

import datetime
import uuid
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.departments.places import handover, people
from apps.platform.audit.services import record_audit
from apps.platform.authz.authority import is_minor
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.home import home_currency
from apps.platform.notifications.models import Notification

from . import access, money
from .models import Deal, DealMove, DealPartner

NOT_FOUND = "Not found, or you don't have access to it."
S = Deal.Status
LIVE = (S.DRAFT, S.OPEN, S.CLOSING)


# --- reading what was sent ------------------------------------------------------------------------------------------------


def text(value, what, *, limit=255, required=False) -> str:
    if value in (None, ""):
        if required:
            raise ValidationPlatformError(f"Give {what}.")
        return ""
    if not isinstance(value, str):
        raise ValidationPlatformError(f"Give {what} as text.")
    value = value.strip()
    if required and not value:
        raise ValidationPlatformError(f"Give {what}.")
    return value[:limit]


def day(value, what):
    if value in (None, ""):
        return None
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError as exc:
        raise ValidationPlatformError(f"Enter {what} as YYYY-MM-DD.") from exc


def amount(value, what="amount", *, required=True):
    from apps.departments.finance import ledger

    if value in (None, "") and not required:
        return None
    return ledger.positive(value, what)


def uid(value):
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


def choice(value, allowed, what, default):
    value = default if value in (None, "") else value
    if value not in allowed:
        raise ValidationPlatformError(f"Choose {what}.")
    return value


# --- finding, telling, recording -----------------------------------------------------------------------------------------


def get(account, family_group, deal_id) -> tuple[Deal, set]:
    """A deal this account may know about, with what it may do. Anything else reads as not found."""
    deal = Deal.objects.filter(id=deal_id, family_group=family_group, is_archived=False).select_related("owner_person", "entity", "account").first() \
        if uid(deal_id) else None
    acts = access.acts_of(account, deal) if deal is not None else set()
    if not acts and deal is not None:
        from apps.platform.authz import private_access

        if private_access.opened_for(account=account, family_group=family_group, object_type="Deal", object_id=str(deal.id)):
            acts = {"basic", "see", "amounts"}  # to look only
    if not acts:
        raise PermissionDeniedError(NOT_FOUND)
    return deal, acts


def require(acts, *needed, deal=None, action="record"):
    """Refuse unless the account has one of the acts; and refuse every change while a private deal is on hold."""
    if not acts & set(needed):
        raise PermissionDeniedError("You can't do this with this deal.")
    if deal is not None:
        not_on_hold(deal, action)


def not_on_hold(deal, action) -> None:
    """A private deal on hold doesn't change, whoever's answer it was waiting for."""
    stop = handover.blocks("deal", deal, action)
    if stop:
        raise ValidationPlatformError(stop)


def audit(deal, action, summary, actor=None) -> None:
    if access.is_private(deal):
        summary = f"Something private: {action.replace('_', ' ')}"
    record_audit(department="D06", action=f"deals.{action}", summary=summary[:255], actor=actor, family_group=deal.family_group,
                 object_type="Deal", object_id=str(deal.id))


def tell(accounts, deal, title, body="", preview="About a deal") -> None:
    """One notice per real person. A private deal is never told to the console."""
    from apps.platform.notifications.services import create_notification

    seen, private, given = set(), access.is_private(deal), (title, body)
    for a in accounts:
        if a is None or not a.is_active or (private and people.is_console(a)):
            continue
        key = people.human_id(a) or a.id
        if key in seen:
            continue
        seen.add(key)
        title, body = given
        if private and not access.can_see(a, deal):  # the keeper of an account it uses: they answer for the money, not told which deal
            title, body = (t.replace(deal.name, "a private deal") for t in given)
        create_notification(recipient=a, department="D06", family_group=deal.family_group, title=title[:255], body=body, locked_preview=preview,
                            source_object_type="Deal", source_object_id=str(deal.id), tag=Notification.Tag.PRIVATE if private else Notification.Tag.FAMILY)


def index(deal) -> None:
    """The search entry. Who may see a result is decided by the deal's own visibility rule, so a private deal never shows up for others."""
    from apps.platform.search.models import SearchIndexEntry
    from apps.platform.search.services import upsert_index_entry

    if deal.is_archived or deal.status == S.CANCELLED:
        SearchIndexEntry.objects.filter(family_group=deal.family_group, object_type="Deal", object_id=str(deal.id)).delete()
        return
    upsert_index_entry(family_group=deal.family_group, department="D06", object_type="Deal", object_id=str(deal.id), title=deal.name,
                       body=f"{deal.get_status_display()} · {deal.get_ownership_display()} deal"[:1000], indexed_text=f"{deal.name}\n{deal.what}")


def guardian_accounts(child, family_group) -> list:
    """Whoever looks after this child: the people who hold parental authority or guardianship, and who look after their money."""
    from apps.departments.finance.services import guardians_of
    from apps.platform.authz.authority import GUARDIAN_BASES
    from apps.platform.authz.models import DelegatedAuthority

    found = list(guardians_of(child, family_group))
    rows = DelegatedAuthority.objects.filter(family_group=family_group, represented=child, status=DelegatedAuthority.Status.APPROVED,
                                             basis__in=[b.value for b in GUARDIAN_BASES]).select_related("representative")
    for d in rows:
        acc = getattr(d.representative, "account", None)
        if acc is not None:
            found.append(acc)
    return list({a.id: a for a in found if a.is_active}.values())


def accounts_of_partners(deal, *, only_family=True) -> list:
    """The accounts of family partners, and of whoever looks after a child partner."""
    out = []
    for p in deal.partners.filter(ours=False, person__isnull=False).select_related("person"):
        acc = getattr(p.person, "account", None)
        if is_minor(p.person):
            out += guardian_accounts(p.person, deal.family_group)
        elif acc is not None:
            out.append(acc)
    return out


def runners(deal) -> list:
    """Whoever runs it now, for notices."""
    if access.is_private(deal):
        owner = deal.owner_person
        acc = getattr(owner, "account", None) if owner is not None else None
        if owner is not None and is_minor(owner):
            return guardian_accounts(owner, deal.family_group)
        caretaker = handover.caretaker_of("deal", deal)
        return [caretaker] if caretaker is not None else ([acc] if acc is not None else [])
    return [deal.run_by] if deal.run_by_id and deal.run_by.is_active else []


# --- the book --------------------------------------------------------------------------------------------------------------


def _check_book(actor, deal, entity_id, account_id):
    """The book and account a deal uses: a book its runner may use, and for a private deal the owner's, for a family one never a personal one."""
    from apps.departments.finance import keepers
    from apps.departments.finance.models import FinancialAccount, FinancialEntity
    from apps.departments.finance.services import CONSOLE_FUND_TYPES, access_of

    entity = FinancialEntity.objects.filter(id=entity_id, family_group=deal.family_group, is_archived=False).first() if uid(entity_id) else None
    if entity is None:
        raise ValidationPlatformError("Choose one of your books.")
    fa = None
    if account_id:
        fa = FinancialAccount.objects.filter(id=account_id, entity=entity, is_archived=False).first() if uid(account_id) else None
        if fa is None:
            raise ValidationPlatformError("Choose an account in that book.")
    if access.is_private(deal):
        if entity.owner_person_id != deal.owner_person_id:
            raise ValidationPlatformError("A private deal uses its owner's own book.")
    elif entity.owner_person_id is not None or entity.is_personal:
        raise ValidationPlatformError("A family deal uses a family book, never someone's personal one.")
    a = access_of(actor, entity)
    keeps = fa is not None and entity.entity_type in CONSOLE_FUND_TYPES and keepers.may_move(actor, fa)  # a place's own book: only its managers
    if not (a.manage or keeps):  # the console too: only the family's own funds, never a book closed to it
        raise PermissionDeniedError("You need access to that book to use it for a deal.")
    if entity.primary_currency != deal.currency:
        raise ValidationPlatformError(f"This deal is in {deal.currency}, so it needs a book kept in {deal.currency}.")
    if fa is not None and (fa.currency != deal.currency or fa.is_multi):
        raise ValidationPlatformError(f"Use one {deal.currency} account for this deal's money.")
    return entity, fa


# --- creating --------------------------------------------------------------------------------------------------------------


def _owner(actor, family_group, d):
    from apps.departments.businesses.services import _own_or_child
    from apps.platform.identity.models import Person

    if people.is_console(actor):
        raise PermissionDeniedError("The console can't make a private deal. A family member makes their own.")
    if not people.adult_ok(actor, family_group):
        raise PermissionDeniedError("Someone under 18 can't make a deal. A parent or guardian does it for them.")
    named = Person.objects.filter(id=d.get("owner_person_id")).first() if uid(d.get("owner_person_id")) else None
    return _own_or_child(actor, family_group, named)


def _runner(actor, family_group, d):
    from apps.departments.businesses.services import _run_by_account
    from apps.platform.identity.models import Person

    if people.is_console(actor):
        person = Person.objects.filter(id=d.get("run_by_person_id")).first() if uid(d.get("run_by_person_id")) else None
        return _run_by_account(person, family_group)
    if not people.adult_ok(actor, family_group):
        raise PermissionDeniedError("Someone under 18 can't make a deal. A parent or guardian does it for them.")
    return actor


def create_deal(*, actor, family_group, d: dict) -> Deal:
    if not people.is_member(actor, family_group) and not people.is_console(actor):
        raise PermissionDeniedError("You are not a member of this family group.")
    ownership = d.get("ownership")
    if ownership not in ("private", "family"):
        raise ValidationPlatformError("Say whether it is a private deal or a family deal.")
    name = text(d.get("name"), "a name", required=True)
    from apps.departments.finance import ledger

    owner = _owner(actor, family_group, d) if ownership == "private" else None
    runner = actor if owner is not None else _runner(actor, family_group, d)  # a private deal is run by its owner, or the guardian who made it
    starts, ends = day(d.get("starts_on"), "the start date"), day(d.get("ends_on"), "the end date")
    if starts and ends and ends < starts:
        raise ValidationPlatformError("The deal can't end before it starts.")
    holder = choice(d.get("holder"), ("us", "partner"), "who holds the money", "us")
    profit, loss = (choice(d.get(k), Deal.Split.values, "how it is shared", Deal.Split.MONEY) for k in ("profit_split", "loss_split"))
    rows = d.get("partners") or []
    if not isinstance(rows, list):
        raise ValidationPlatformError("Name the partners in a list.")
    with transaction.atomic():
        deal = Deal.objects.create(
            family_group=family_group, name=name, what=text(d.get("what"), "what it is", limit=4000), ownership=ownership, owner_person=owner,
            run_by=runner, currency=ledger.currency(text(d.get("currency"), "the currency") or home_currency()),
            starts_on=starts, ends_on=ends, expected_return=amount(d.get("expected_return"), "the expected return", required=False), holder=holder,
            profit_split=profit, loss_split=loss, status=S.OPEN, notes=text(d.get("notes"), "notes", limit=4000), created_by=actor)
        DealPartner.objects.create(deal=deal, ours=True, person=owner if ownership == "private" else None, agreed_at=timezone.now(),
                                   name="" if ownership == "private" else "The family", percent=_percent(d.get("our_percent")))
        for row in rows:
            add_partner_row(deal, actor, row)
        if d.get("entity_id"):
            _set_book(actor, deal, d["entity_id"], d.get("account_id"))
        audit(deal, "created", f"Deal made: {deal.name}", actor)
    index(deal)
    _tell_named(deal, actor)
    return deal


def _percent(value):
    if value in (None, ""):
        return None
    try:
        v = Decimal(str(value))
    except Exception as exc:  # noqa: BLE001
        raise ValidationPlatformError("Enter a percentage as a number.") from exc
    if not v.is_finite() or v < 0 or v > 100:
        raise ValidationPlatformError("A percentage is between 0 and 100.")
    return v


def _set_book(actor, deal, entity_id, account_id) -> None:
    entity, fa = _check_book(actor, deal, entity_id, account_id)
    deal.entity, deal.account = entity, fa
    deal.save(update_fields=["entity", "account", "updated_at"])


def _tell_named(deal, actor) -> None:
    for p in deal.partners.filter(ours=False, agreed_at__isnull=True, person__isnull=False).select_related("person"):
        tell(_accounts_for_partner(deal, p), deal, f"You are named as a partner in a deal: {deal.name}", "Open it to say yes or no.", "A deal names you")
    if not access.is_private(deal):
        tell([deal.run_by] if deal.run_by_id and deal.run_by_id != getattr(actor, "id", None) and not people.same(deal.run_by, actor) else [],
             deal, f"You run the deal {deal.name}", "", "A deal you run")


def _accounts_for_partner(deal, partner) -> list:
    if partner.person_id is None:
        return []
    if is_minor(partner.person):
        return guardian_accounts(partner.person, deal.family_group)
    acc = getattr(partner.person, "account", None)
    return [acc] if acc is not None else []


# --- partners --------------------------------------------------------------------------------------------------------------


def add_partner_row(deal, actor, row) -> DealPartner:
    from apps.platform.identity.models import Person

    if not isinstance(row, dict):
        raise ValidationPlatformError("Name the partner.")
    percent = _percent(row.get("percent"))
    person = None
    if row.get("person_id"):
        person = Person.objects.filter(id=row["person_id"]).first() if uid(row["person_id"]) else None
        acc = getattr(person, "account", None) if person is not None else None
        from apps.platform.authz.services import has_active_membership

        if person is None or not has_active_membership(person=person, family_group=deal.family_group) or person.is_deceased:
            raise ValidationPlatformError("A partner from the family must be an active family member.")
        if acc is not None and (acc.is_console_holder or people.is_console(acc)):
            raise ValidationPlatformError("The console can't be a partner.")
        if not is_minor(person) and (acc is None or not acc.is_active):
            raise ValidationPlatformError(f"{person.display_name} doesn't use the app, so they can't say yes there. Add them by name instead.")
        if deal.owner_person_id == person.id:
            raise ValidationPlatformError("The owner can't also be a partner.")
        if deal.partners.filter(person=person).exists():
            raise ValidationPlatformError("They are a partner already.")
    name = text(row.get("name"), "the partner's name", required=person is None)
    return DealPartner.objects.create(deal=deal, person=person, name="" if person is not None else name, percent=percent,
                                      agreed_at=None if person is not None else timezone.now())


def _held(actor, family_group, deal_id):
    """The deal, locked and read again, with what this account may do with it: two changes at once wait for each other."""
    deal, _ = get(actor, family_group, deal_id)
    Deal.objects.select_for_update(of=("self",)).get(pk=deal.pk)
    return get(actor, family_group, deal_id)


def _need_open(deal, what="change this"):
    if deal.status not in (S.DRAFT, S.OPEN):
        raise ValidationPlatformError(f"It is {deal.get_status_display().lower()}, so you can't {what}.")


@transaction.atomic
def add_partner(*, actor, deal, row) -> DealPartner:
    deal, acts = _held(actor, deal.family_group, deal.id)
    require(acts, "run", "owner", deal=deal, action="record")
    _need_open(deal, "add a partner")
    p = add_partner_row(deal, actor, row)
    audit(deal, "partner_added", f"Partner added to {deal.name}", actor)
    if p.person_id:
        tell(_accounts_for_partner(deal, p), deal, f"You are named as a partner in a deal: {deal.name}", "Open it to say yes or no.", "A deal names you")
    return p


@transaction.atomic
def change_partner(*, actor, deal, partner_id, d) -> DealPartner:
    deal, acts = _held(actor, deal.family_group, deal.id)
    require(acts, "run", "owner", deal=deal, action="record")
    _need_open(deal, "change a partner")
    p = deal.partners.filter(id=partner_id).first() if uid(partner_id) else None
    if p is None:
        raise PermissionDeniedError(NOT_FOUND)
    if "percent" in d:
        p.percent = _percent(d["percent"])
    if "name" in d and p.person_id is None and not p.ours:
        p.name = text(d["name"], "the partner's name", required=True)
    p.save()
    audit(deal, "partner_changed", f"Partner changed in {deal.name}", actor)
    return p


@transaction.atomic
def remove_partner(*, actor, deal, partner_id) -> None:
    deal, acts = _held(actor, deal.family_group, deal.id)
    require(acts, "run", "owner", deal=deal, action="record")
    _need_open(deal, "remove a partner")
    p = deal.partners.filter(id=partner_id, ours=False).first() if uid(partner_id) else None
    if p is None:
        raise PermissionDeniedError(NOT_FOUND)
    if p.moves.exists():
        raise ValidationPlatformError("They have money in this deal. Undo it first.")
    p.delete()
    audit(deal, "partner_removed", f"Partner removed from {deal.name}", actor)


@transaction.atomic
def answer_naming(*, actor, deal_id, family_group, yes: bool) -> Deal:
    """A named family member (or whoever looks after a child who is named) says yes or no to being a partner."""
    deal, acts = _held(actor, family_group, deal_id)
    rows = [p for p in access.partner_rows(actor, deal) if p.agreed_at is None]
    if not rows:
        raise ValidationPlatformError("Nobody is waiting for your answer here.")
    for p in rows:
        if yes:
            p.agreed_at = timezone.now()
            p.save(update_fields=["agreed_at", "updated_at"])
        elif p.moves.exists():
            raise ValidationPlatformError("There is money from you in this deal. Ask for it to be undone first.")
        else:
            p.delete()
    audit(deal, "partner_agreed" if yes else "partner_left", f"{people.who(actor)} {'agreed to be' if yes else 'declined to be'} a partner in {deal.name}", actor)
    tell(runners(deal), deal, f"{people.who(actor)} {'said yes to' if yes else 'said no to'} being a partner in {deal.name}")
    return deal


# --- changing it -----------------------------------------------------------------------------------------------------------

SPLITS = ("profit_split", "loss_split")


def needs_book(deal) -> bool:
    """It came to a new owner with money in it, and they have not chosen their own book for it yet."""
    return deal.entity_id is None and deal.moves.filter(status=DealMove.Status.RECORDED).exists()


def _money_is_in(deal, entity_id) -> bool:
    """That book holds the deal's money already (it came to the same new owner), so nothing has to be brought over."""
    last = deal.moves.filter(status=DealMove.Status.RECORDED, journal__isnull=False).select_related("journal").order_by("-seq").first()
    return last is not None and last.journal.entity_id == entity_id


@transaction.atomic
def update_deal(*, actor, deal, d: dict) -> Deal:
    deal, acts = _held(actor, deal.family_group, deal.id)
    require(acts, "run", deal=deal, action="record")
    if deal.status == S.CLOSING and not (needs_book(deal) and set(d) <= {"entity_id", "account_id"}):
        raise ValidationPlatformError("It is being closed. Call the closing off first.")
    if deal.status in (S.CLOSED, S.CANCELLED):
        raise ValidationPlatformError(f"It is {deal.get_status_display().lower()}, so it can't be changed.")
    has_money = deal.moves.exclude(status__in=(DealMove.Status.DECLINED, DealMove.Status.WITHDRAWN)).exists()
    if "name" in d:
        deal.name = text(d["name"], "a name", required=True)
    for f, label in (("what", "what it is"), ("notes", "notes")):
        if f in d:
            setattr(deal, f, text(d[f], label, limit=4000))
    for f, label in (("starts_on", "the start date"), ("ends_on", "the end date")):
        if f in d:
            setattr(deal, f, day(d[f], label))
    if deal.starts_on and deal.ends_on and deal.ends_on < deal.starts_on:
        raise ValidationPlatformError("The deal can't end before it starts.")
    if "expected_return" in d:
        deal.expected_return = amount(d["expected_return"], "the expected return", required=False)
    for f in SPLITS:
        if f in d:
            setattr(deal, f, choice(d[f], Deal.Split.values, "how it is shared", Deal.Split.MONEY))
    if set(d) & {"currency", "holder"} and has_money:
        raise ValidationPlatformError("Money is in this deal already. Undo it before changing the currency or who holds the money.")
    if "currency" in d:
        from apps.departments.finance import ledger

        deal.currency = ledger.currency(text(d["currency"], "the currency", required=True))
    if "holder" in d:
        deal.holder = choice(d["holder"], ("us", "partner"), "who holds the money", "us")
    deal.save()
    if set(d) & {"entity_id", "account_id"}:
        bring = needs_book(deal)
        if has_money and not bring:
            raise ValidationPlatformError("Money is in this deal already. Undo it before changing its book or account.")
        if bring and not d.get("account_id"):
            raise ValidationPlatformError("Choose the account its money goes through too.")
        _set_book(actor, deal, d.get("entity_id") or (deal.entity_id and str(deal.entity_id)), d.get("account_id"))
        if bring and not _money_is_in(deal, deal.entity_id):
            from . import moves

            moves.bring_over(deal, actor)
    if "our_percent" in d:
        ours = money.ours_row(deal)
        ours.percent = _percent(d["our_percent"])
        ours.save(update_fields=["percent", "updated_at"])
    audit(deal, "changed", f"Deal changed: {deal.name}", actor)
    index(deal)
    return deal


@transaction.atomic
def set_runner(*, actor, deal, person_id) -> Deal:
    """Who runs a family deal: changed by whoever runs it, or by the console (so a deal whose runner has left is never stuck)."""
    from apps.departments.businesses.services import _run_by_account
    from apps.platform.identity.models import Person

    deal, acts = _held(actor, deal.family_group, deal.id)
    if access.is_private(deal) or not ("run" in acts or people.is_console(actor)):
        raise PermissionDeniedError("You can't choose who runs this deal.")
    if deal.status not in LIVE:
        raise ValidationPlatformError(f"It is {deal.get_status_display().lower()}, so it can't be changed.")
    person = Person.objects.filter(id=person_id).first() if uid(person_id) else None
    runner = _run_by_account(person, deal.family_group)
    if deal.run_by_id == runner.id:
        return deal
    deal.run_by = runner
    deal.save(update_fields=["run_by", "updated_at"])
    audit(deal, "runner_changed", f"{person.display_name} runs {deal.name} now", actor)
    if not people.same(runner, actor):
        tell([runner], deal, f"You run the deal {deal.name}", "", "A deal you run")
    return deal


# --- calling it off, doing it again, turning it into a business -------------------------------------------------------


@transaction.atomic
def cancel(*, actor, deal_id, family_group) -> Deal:
    """Calls off a deal that has no money in it. While it is being closed, this calls the closing off instead."""
    from . import closing

    deal, acts = _held(actor, family_group, deal_id)
    require(acts, "run", deal=deal, action="record")
    if deal.status == S.CLOSING:
        return closing.call_off(deal, actor)
    if deal.status not in (S.DRAFT, S.OPEN):
        raise ValidationPlatformError(f"It is {deal.get_status_display().lower()} already.")
    if deal.moves.exclude(status__in=(DealMove.Status.DECLINED, DealMove.Status.WITHDRAWN)).exists():
        raise ValidationPlatformError("There is money in this deal, or waiting to go in. Undo it first, then cancel.")
    deal.status = S.CANCELLED
    deal.save(update_fields=["status", "updated_at"])
    audit(deal, "cancelled", f"Deal cancelled: {deal.name}", actor)
    tell([*runners(deal), *accounts_of_partners(deal)], deal, f"Cancelled: {deal.name}", "", "A deal was cancelled")
    index(deal)
    return deal


@transaction.atomic
def copy(*, actor, deal_id, family_group) -> Deal:
    """"Do it again": a new deal with the same sides and settings, no money and no dates."""
    old, acts = get(actor, family_group, deal_id)
    require(acts, "run", deal=old, action="record")
    new = Deal.objects.create(
        family_group=family_group, name=f"{old.name} (again)"[:255], what=old.what, ownership=old.ownership, owner_person=old.owner_person,
        run_by=old.run_by, currency=old.currency, holder=old.holder, profit_split=old.profit_split, loss_split=old.loss_split, status=S.OPEN,
        entity=old.entity, account=old.account, notes=old.notes, copied_from=old.id, created_by=actor)
    ours = money.ours_row(old)
    DealPartner.objects.create(deal=new, ours=True, person=ours.person, name=ours.name, percent=ours.percent, agreed_at=timezone.now())
    for p in old.partners.filter(ours=False):
        DealPartner.objects.create(deal=new, person=p.person, name=p.name, percent=p.percent, agreed_at=None if p.person_id else timezone.now())
    audit(new, "copied", f"Deal made again from {old.name}", actor)
    index(new)
    _tell_named(new, actor)
    return new


@transaction.atomic
def to_business(*, actor, deal_id, family_group) -> dict:
    """"Turn into a business": registers a business of the same kind (private or family) and remembers it on the deal."""
    from apps.departments.businesses import services as biz

    deal, acts = _held(actor, family_group, deal_id)
    require(acts, "run", deal=deal, action="record")
    if deal.business_id:
        raise ValidationPlatformError("It was turned into a business already.")
    if deal.status == S.CANCELLED:
        raise ValidationPlatformError("It was cancelled.")
    if access.is_private(deal):
        business = biz.propose_business(account=actor, family_group=family_group, name=deal.name, description=deal.what, ownership_choice="private",
                                        owner_person=deal.owner_person)
    else:
        business = biz.propose_business(account=actor, family_group=family_group, name=deal.name, description=deal.what, ownership_choice="family",
                                        confirm_duplicate=True)
    deal.business_id = business.id
    deal.save(update_fields=["business_id", "updated_at"])
    audit(deal, "to_business", f"Deal turned into a business: {deal.name}", actor)
    return {"business_id": str(business.id), "business_name": business.name, "needs_review": business.review_status != "approved"}


# --- the registry's answers (see place.py) --------------------------------------------------------------------------------


def live_money(deal) -> bool:
    """Is any money still in the deal, owed to someone, or waiting to move?"""
    if deal.moves.filter(status=DealMove.Status.WAITING).exists():
        return True
    pos = money.position(deal)
    if deal.status == S.CLOSED:
        return bool(pos.in_progress != 0 or _owed(deal, pos) > 0)
    return bool(pos.capital or pos.back)


def _owed(deal, pos) -> Decimal:
    from .closing import payouts

    return sum((max(v - pos.paid.get(k, Decimal(0)), Decimal(0)) for k, v in payouts(deal).items()), Decimal(0))


def blockers(deal, action) -> list[str]:
    out = []
    if deal.status == S.CLOSING:
        out.append("It is being closed. Finish or call off the closing first.")
    if live_money(deal):
        out.append("Money is still in it. Close it, or undo the money, first.")
    if deal.investment_id and deal.investment.status == "active" and deal.investment.capital > 0:
        out.append("The money a partner holds for it is still invested.")
    return out
