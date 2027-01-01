"""Money sent to be recorded. Someone who runs a business, property or deal, or may record for it, but has no access to its
book, sends a sale or a cost. The keeper of an account, or a manager of the book, confirms it, and only then is it recorded, by
`record_transaction`, so every rule that applies to money recorded in a book applies here too: keeper confirmation, closed months,
duplicates, budget and large-payment alerts.

  - The sender never sees the book, its balance or its accounts: only their own sending (submissions_view.py).
  - Nobody sends and confirms the same one, unless they keep that account alone (compared by person, never by account).
  - A private place's money goes only to its owner's book; the console never sends for a private place.
  - If nobody could answer, it is refused before anything is saved.
  - A confirm that is repeated, or whose answer got lost, never records twice: the row is locked, and one already recorded by the
    same person is simply shown again."""

from __future__ import annotations

import datetime

from django.db import transaction
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import charge_scope, keepers, ledger, marks
from . import services as fin
from .models import FinancialEntity, LedgerAccount, Transaction
from .marks_api import DEAL_MONEY
from .models_submissions import MoneySubmission

S = MoneySubmission.Status
T = Transaction
NOT_FOUND = "Not found."
KINDS = ("business", "property", "deal")
REMIND_AFTER = datetime.timedelta(days=3)
NOBODY = "Nobody can confirm it yet. Someone has to be named to keep an account, or to manage its book, first."


# --- who may send, who may answer --------------------------------------------------------------------------------------------


def _people():
    from apps.departments.places import people

    return people


def _keeps_alone(person, book) -> bool:
    """This person alone keeps at least one open account of the book (or the book is a personal one that is theirs)."""
    if book.is_personal:
        return fin.access_of(person, book).owner
    for fa in keepers.main_accounts(book):
        for leaf in keepers.leaves(fa):
            who = keepers.people_of(leaf)
            if who and all(_people().same(p, person) for p in who):
                return True
    return False


def _candidates(book) -> list:
    """Everyone who might confirm money in this book: its managers, whoever keeps or records for its accounts, and for a personal one
    its owner and whoever looks after the owner's money."""
    found = {a.id: a for a in keepers.keepers_of(book)}
    for g in fin.active_grants(book).filter(access_level=fin.G.MANAGE).select_related("account__person"):
        found[g.account_id] = g.account
    for a in fin.owner_side(book):
        found[a.id] = a
    return [a for a in found.values() if a.is_active]


def _may_answer(account, book) -> bool:
    a = fin.access_of(account, book)
    return bool((a.manage or a.keeper) and not a.minor and not a.via_emergency)


def answerers(book, sender) -> list:
    """The people who could confirm what `sender` sends: not the sender, unless they keep an account of the book alone. One per person."""
    same = _people().same
    alone = sender is not None and _keeps_alone(sender, book)
    out: list = []
    for c in _candidates(book):
        if _people().is_console(c):
            continue  # only when nobody in the family could (_console_instead)
        if not _may_answer(c, book) or (sender is not None and same(c, sender) and not alone):
            continue
        if not any(same(c, o) for o in out):
            out.append(c)
    return out or _console_instead(book, sender)


def _console_instead(book, sender) -> list:
    """Nobody else could answer: the console, when it may record in this family book and isn't the sender's own second account."""
    console = _people().console_account()
    if console is None or book.is_personal or not _may_answer(console, book) or (sender is not None and _people().same(console, sender)):
        return []
    return [console]


def may_answer(actor, sub) -> bool:
    """This person is one of those who could confirm or decline it now."""
    return any(a.id == actor.id for a in answerers(sub.entity, sub.sender)) or (
        sub.sender_id is not None and _people().same(actor, sub.sender) and _keeps_alone(actor, sub.entity) and _may_answer(actor, sub.entity))


def _is_sender(actor, sub) -> bool:
    return sub.sender_id is not None and (sub.sender_id == actor.id or _people().same(actor, sub.sender))


def _sender_check(actor, family, place, private) -> None:
    """Whoever runs the place or may record for it. The console only for a family place. Never someone under 18."""
    people = _people()
    if fin.is_child(actor):
        raise PermissionDeniedError("Someone under 18 can't send money to be recorded. A parent or guardian does it for them.")
    if private:
        if people.is_console(actor):
            raise PermissionDeniedError("Not found.")
        if not marks.may_mark(actor, place.target_type, place.record.id):
            raise PermissionDeniedError(NOT_FOUND if not marks.can_see(actor, place) else "Only whoever runs it can send money for it.")
        return
    if people.is_console(actor):
        if "basic" not in marks._actions(actor, place):
            raise PermissionDeniedError(NOT_FOUND)
        return
    if not marks.may_mark(actor, place.target_type, place.record.id):
        raise PermissionDeniedError(NOT_FOUND if not marks.can_see(actor, place) else "Only someone who runs it, or records in its book, can send money for it.")


def places_for_sending(actor, family) -> list[dict]:
    """The places this person may send money for: [{kind, id, name, has_book, can_set_up}] (can_set_up: it has no book and this person may make one)."""
    from apps.departments.places import registry

    registry.load()
    out = []
    for kind_name, kind in registry.kinds().items():
        if kind_name not in KINDS:
            continue
        for row in _all_places(kind_name, family):
            place = marks._load(kind_name, row.id)
            if place is None:
                continue
            try:
                _sender_check(actor, family, place, bool(kind.is_private(place.place)))
            except PermissionDeniedError:
                continue
            from .place_books import can_set_up

            if kind_name == "deal" and (marks._book_id(place) is not None or not can_set_up(actor, family, kind_name, place.place)):
                continue  # a deal's money is added from the deal; it is listed only while it needs a book
            out.append({"kind": kind_name, "id": str(row.id), "name": row.name, "has_book": marks._book_id(place) is not None,
                        "can_set_up": can_set_up(actor, family, kind_name, place.place)})
    return sorted(out, key=lambda r: (r["kind"], r["name"].lower()))


def _all_places(kind_name, family):
    from django.apps import apps

    model = marks.deal_model() if kind_name == "deal" else apps.get_model(*marks.PLACE_RAW[kind_name])
    return list(model.objects.filter(family_group=family, is_archived=False)) if model is not None else []


# --- sending -----------------------------------------------------------------------------------------------------------------


def _document(actor, family, value):
    if not value:
        return None
    from apps.departments.documents.models import Document
    from apps.departments.documents.services import can_view

    doc = Document.objects.filter(id=value, family_group=family).first() if marks._is_uuid(value) else None
    if doc is None or not can_view(account=actor, document=doc):
        raise ValidationPlatformError("Choose a document you can open.")
    return doc.id


def _category(actor, book, value, direction):
    if not value:
        return None
    if not fin.access_of(actor, book).view:
        raise ValidationPlatformError("You can't choose a category in that book. Leave it for the person who confirms it.")
    kind = LedgerAccount.Kind.INCOME if direction == "in" else LedgerAccount.Kind.EXPENSE
    return fin._category(book, value, [kind])


def send(*, actor, family, d) -> MoneySubmission:
    """`d`: target_type, target_id, direction (in|out), amount, date, description, currency?, category_id?, document_id?."""
    kind_name = d.get("target_type") or ""
    if kind_name == "deal":
        raise ValidationPlatformError(DEAL_MONEY)
    place = marks._load(kind_name, d.get("target_id")) if kind_name in KINDS else None
    if place is None or place.place.family_group_id != family.id:
        raise PermissionDeniedError(NOT_FOUND)
    kind = marks._kind(place)
    private = bool(kind.is_private(place.place))
    _sender_check(actor, family, place, private)
    from apps.departments.places import handover

    stop = handover.blocks(kind_name, place.place, "record")
    if stop:
        raise ValidationPlatformError(stop)
    book_id = marks._book_id(place)
    book = FinancialEntity.objects.filter(id=book_id, is_archived=False).first() if book_id else None
    if book is None:
        raise ValidationPlatformError("It has no book to send this to yet. Set up its book first.")
    marks._check_book_rules(place, book)
    if private and book.owner_person_id != kind.owner_person(place.place).id:
        raise ValidationPlatformError("A private place's money goes only to its owner's own book.")
    direction = d.get("direction")
    if direction not in ("in", "out"):
        raise ValidationPlatformError("Say whether money came in or went out.")
    amount = ledger.positive(d.get("amount"))
    day = fin._parse_date(d.get("date"))
    if day > timezone.localdate():
        raise ValidationPlatformError("The date can't be in the future.")
    description = str(d.get("description") or "").strip()
    if not description:
        raise ValidationPlatformError("Say what it was for.")
    currency = ledger.currency(str(d.get("currency") or book.primary_currency))
    category, document = _category(actor, book, d.get("category_id"), direction), _document(actor, family, d.get("document_id"))
    who = answerers(book, actor)
    if not who:
        raise ValidationPlatformError(NOBODY)
    with transaction.atomic():
        sub = MoneySubmission.objects.create(
            entity=book, target_type=kind_name, target_id=place.record.id, direction=direction, amount=amount, currency=currency, date=day,
            description=description[:255], category=category, document_id=document, sender=actor)
        charge_scope.sent()
        marks.mark_record(sub, kind_name, place.record.id, actor=actor)  # all of it is this place's, so the figures follow it when confirmed
        fin._event(book, actor, "money_sent", "Money was sent to be recorded.", sub)
    _tell_answerers(sub, who, actor)
    return sub


def _tell_answerers(sub, who, actor) -> None:
    from apps.platform.common.text import money_text

    from .private_names import scrub

    for a in who:
        fin._notify([a], sub.entity, f"{keepers.name(actor)} sent {money_text(sub.currency, sub.amount)} to be recorded",
                    scrub(sub.description, a, sub.entity.family_group) + ". Confirm it if that's right.", sub)


# --- answering ---------------------------------------------------------------------------------------------------------------


def _locked(sub_id, family) -> MoneySubmission:
    """The row, locked (`of=self`: Postgres refuses a lock across a join that can be empty)."""
    row = MoneySubmission.objects.select_for_update(of=("self",)).select_related("entity", "sender").filter(
        id=sub_id if marks._is_uuid(sub_id) else None, entity__family_group=family).first()
    if row is None:
        raise PermissionDeniedError(NOT_FOUND)
    return row


def _answered(sub) -> ValidationPlatformError:
    return ValidationPlatformError({S.RECORDED: "It was already recorded.", S.DECLINED: "It was already turned down.",
                                    S.WITHDRAWN: "It was already taken back."}.get(sub.status, "It was already answered."))


def _check_can_answer(actor, sub) -> None:
    """Someone who could confirm it, or the sender (who is told to take it back instead)."""
    if not (may_answer(actor, sub) or _is_sender(actor, sub)):
        raise PermissionDeniedError(NOT_FOUND)


def confirm(*, actor, family, sub_id, d) -> MoneySubmission:
    """`d`: account_id, category_id? (else the sender's), date?, allow_duplicate?. Records it through `record_transaction`."""
    with transaction.atomic():
        sub = _locked(sub_id, family)
        _check_can_answer(actor, sub)
        if sub.status == S.RECORDED and sub.decided_by_id == actor.id:
            charge_scope.again()
            return sub  # the answer was lost on the way: it is recorded once, here it is again
        if sub.status != S.WAITING:
            raise _answered(sub)
        if not may_answer(actor, sub):  # the sender: told before anything here can name the book
            raise ValidationPlatformError("Someone else has to confirm what you sent. If it is wrong, take it back.")
        book = sub.entity
        place = marks._load(sub.target_type, sub.target_id)
        if place is None:
            raise ValidationPlatformError("The place it was for is gone. Turn it down.")
        if marks._book_id(place) != book.id:
            raise ValidationPlatformError("It now keeps its money in another book. Turn this down and send it again.")
        from apps.departments.places import handover

        stop = handover.blocks(sub.target_type, place.place, "record")  # put on hold since it was sent
        if stop:
            raise ValidationPlatformError(stop)
        if not marks.may_mark(actor, sub.target_type, sub.target_id):
            raise PermissionDeniedError("Ask someone who runs that place, or records in its book, to confirm this.")
        fa = fin._account(book, d.get("account_id"))
        if fa.currency != sub.currency:
            raise ValidationPlatformError(f"It is in {sub.currency}. Choose an account kept in {sub.currency}.")
        a = fin.access_of(actor, book)
        if a.minor or a.via_emergency or not (a.manage or keepers.may_move(actor, fa)):
            raise PermissionDeniedError("Only the keeper of that account, or a manager of the book, can confirm this.")
        if _is_sender(actor, sub) and not _alone(actor, book, fa):
            raise ValidationPlatformError("Someone else has to confirm what you sent. If it is wrong, take it back.")
        tx = fin.record_transaction(
            actor=actor, entity=book, kind=T.Kind.INCOME if sub.direction == "in" else T.Kind.EXPENSE, amount=sub.amount,
            date=fin._parse_date(d.get("date")) if d.get("date") else sub.date, description=sub.description, account_id=fa.id,
            category_id=d.get("category_id") or sub.category_id, document_id=sub.document_id,
            allow_duplicate=bool(d.get("allow_duplicate")),
            marks_rows=[{"target_type": sub.target_type, "target_id": sub.target_id, "amount": None}])
        sub.status, sub.account, sub.transaction, sub.decided_by, sub.decided_at = S.RECORDED, fa, tx, actor, timezone.now()
        sub.save(update_fields=["status", "account", "transaction", "decided_by", "decided_at", "updated_at"])
        fin._event(book, actor, "money_sent_recorded", "Money that was sent was recorded.", sub)
    _tell_sender(sub, actor, "was recorded" if tx.status == T.Status.SETTLED else "was recorded and waits to be confirmed")  # never who keeps the account
    return sub


def not_confirmed(tx, actor, reason) -> None:
    """The keeper said no to the record made from it, or it was taken back: nothing was recorded after all, and the sender hears so."""
    sub = MoneySubmission.objects.select_related("entity", "sender").filter(transaction=tx, status=S.RECORDED).first()
    if sub is None:
        return
    _close(sub, S.DECLINED, actor, reason)
    _tell_sender(sub, actor, "was not recorded" + (f": {reason}" if reason else ""))


def _alone(actor, book, fa) -> bool:
    who = keepers.people_of(fa)
    return bool((book.is_personal and fin.access_of(actor, book).owner) or (who and all(_people().same(p, actor) for p in who)))


def decline(*, actor, family, sub_id, reason) -> MoneySubmission:
    reason = str(reason or "").strip()
    if not reason:
        raise ValidationPlatformError("Say why, so they know what to do.")
    with transaction.atomic():
        sub = _locked(sub_id, family)
        _check_can_answer(actor, sub)
        if sub.status != S.WAITING:
            raise _answered(sub)
        if not may_answer(actor, sub) or _is_sender(actor, sub):
            raise ValidationPlatformError("Take back what you sent. Someone else turns it down.")
        _close(sub, S.DECLINED, actor, reason)
        fin._event(sub.entity, actor, "money_sent_declined", "Money that was sent was not recorded.", sub)
    _tell_sender(sub, actor, f"was not recorded: {reason}")
    return sub


def withdraw(*, actor, family, sub_id) -> MoneySubmission:
    with transaction.atomic():
        sub = _locked(sub_id, family)
        if not _is_sender(actor, sub):
            raise PermissionDeniedError(NOT_FOUND)
        if sub.status != S.WAITING:
            raise _answered(sub)
        _close(sub, S.WITHDRAWN, actor, "")
        fin._event(sub.entity, actor, "money_sent_withdrawn", "Money that was sent was taken back.", sub)
    who = [a for a in answerers(sub.entity, sub.sender) if a.id != actor.id]
    fin._notify(who, sub.entity, f"No need to confirm: {keepers.name(actor)} took back what they sent", "", sub)
    return sub


def _close(sub, status, actor, reason) -> None:
    sub.status, sub.decided_by, sub.decided_at, sub.decline_reason = status, actor, timezone.now(), reason[:500]
    sub.save(update_fields=["status", "decided_by", "decided_at", "decline_reason", "updated_at"])


def _tell_sender(sub, actor, words) -> None:
    from apps.platform.common.text import money_text

    if sub.sender_id and sub.sender_id != actor.id:
        fin._notify([sub.sender], sub.entity, f"{money_text(sub.currency, sub.amount)} you sent {words}", "", sub)


# --- the place or the book goes away, and the daily reminder ------------------------------------------------------------------


def close_for_place(kind_name, place_id, actor=None, reason="The place it was for was deleted.") -> int:
    """A place was deleted: what was sent for it and not answered is closed, and the sender told."""
    n = 0
    for sub in MoneySubmission.objects.filter(target_type=kind_name, target_id=place_id, status=S.WAITING).select_related("entity", "sender"):
        with transaction.atomic():
            locked = MoneySubmission.objects.select_for_update(of=("self",)).get(pk=sub.pk)
            if locked.status != S.WAITING:
                continue
            _close(locked, S.DECLINED, actor, reason)
        _tell_sender(locked, actor or sub.sender, f"was not recorded: {reason}")
        n += 1
    return n


def waiting_for_book(book) -> int:
    return MoneySubmission.objects.filter(entity=book, status=S.WAITING).count()


def remind() -> int:
    """Every few days, whoever can answer what has waited too long."""
    now, sent = timezone.now(), 0
    for sub in MoneySubmission.objects.filter(status=S.WAITING, created_at__lt=now - REMIND_AFTER).select_related("entity", "sender"):
        if sub.reminded_at is not None and sub.reminded_at > now - REMIND_AFTER:
            continue
        who = answerers(sub.entity, sub.sender)
        if who:
            from apps.platform.common.text import money_text

            fin._notify(who, sub.entity, f"Still to confirm: {money_text(sub.currency, sub.amount)} sent to be recorded", "", sub)
            sent += 1
        MoneySubmission.objects.filter(pk=sub.pk).update(reminded_at=now)
    return sent
