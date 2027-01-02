"""What the review of the deals code found: each test failed before its fix."""

import datetime
from unittest import mock

import pytest
from django.utils import timezone

from apps.departments.deals import access, closing, moves, presenters, services
from apps.departments.finance import keepers
from apps.departments.places.models import Handover
from apps.platform.audit.models import AuditRecord
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from apps.departments.finance import services as fin

from .helpers import console, family_book, member, new_deal, personal_book
from .test_private import client
from .test_shapes import _child_with_guardian

pytestmark = pytest.mark.django_db


def _put(actor, deal, amount="1000", **kw):
    return moves.record(actor=actor, family_group=deal.family_group, deal_id=deal.id, d={"kind": "put_in", "amount": amount, **kw})


def _yes(account, deal):
    services.answer_naming(actor=account, deal_id=deal.id, family_group=deal.family_group, yes=True)


def test_a_child_partner_reads_no_amount_anywhere(family_group):
    from apps.platform.identity.models import UserAccount

    ama = member("ama", family_group)
    kid = _child_with_guardian(family_group, ama)
    kid_account = UserAccount.objects.create_user(username="kid", password="CorrectHorseBattery1!", person=kid)
    book, bank = family_book(family_group, ama)
    deal = new_deal(ama, family_group, entity_id=str(book.id), account_id=str(bank.id), partners=[{"person_id": str(kid.id)}])
    _yes(ama, deal)
    _put(ama, deal, "4321")
    c = client(kid_account, family_group)
    for path in ("", f"{deal.id}/", f"{deal.id}/moves/"):
        assert "4321" not in c.get(f"/api/v1/deals/{path}").content.decode(), path


def test_the_activity_log_says_what_happened_but_not_how_much(family_group):
    kofi = member("kofi", family_group)
    book, bank = family_book(family_group, kofi)
    deal = new_deal(kofi, family_group, entity_id=str(book.id), account_id=str(bank.id))
    _put(kofi, deal, "4321")
    assert not any("4321" in s for s in AuditRecord.objects.filter(object_id=str(deal.id)).values_list("summary", flat=True))


def _private(owner, family_group, **kw):
    book, bank = personal_book(owner, family_group)
    return new_deal(owner, family_group, ownership="private", name="Quiet Land Deal", entity_id=str(book.id), account_id=str(bank.id), **kw)


def test_a_caretaker_keeps_the_money_going_but_never_closes_or_changes_it(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    book = fin.create_financial_entity(account=kofi, family_group=family_group, name="Deal book", entity_type="business", place_owner=kofi.person)
    bank = fin.add_account(actor=kofi, entity=book, name="Till", currency="GHS", opening_balance="1000")  # the deal's own book: in their care too
    deal = new_deal(kofi, family_group, ownership="private", name="Quiet Land Deal", entity_id=str(book.id), account_id=str(bank.id))
    Handover.objects.create(family_group=family_group, target_type="deal", target_id=deal.id, from_person=kofi.person, to_person=ama.person,
                            status=Handover.Status.CARETAKER, cause="illness", starts_at=timezone.now())
    acts = access.acts_of(ama, deal)
    assert "record" in acts and "run" not in acts and "owner" not in acts
    can = presenters.can_of(deal, acts, ama, frozen=True)
    assert "add_money" in can and not {"edit", "propose_close", "cancel", "to_business", "copy", "add_partner"} & set(can)
    with pytest.raises(PermissionDeniedError):
        closing.propose(actor=ama, family_group=family_group, deal_id=deal.id)


def test_an_approved_private_access_request_opens_that_deal_to_the_console_to_look_only(family_group):
    kofi, steward = member("kofi", family_group), member("steward", family_group)
    c = console(steward)
    deal = _private(kofi, family_group)
    with pytest.raises(PermissionDeniedError):
        services.get(c, family_group, deal.id)
    with mock.patch("apps.platform.authz.private_access.opened_for", return_value=True):
        _, acts = services.get(c, family_group, deal.id)
        assert acts == {"basic", "see", "amounts"}
        with pytest.raises(PermissionDeniedError):
            _put(c, deal)


def test_the_console_records_money_but_never_undoes_a_closing(family_group):
    kofi, steward = member("kofi", family_group), member("steward", family_group)
    c = console(steward)
    book, bank = family_book(family_group, kofi)
    deal = new_deal(kofi, family_group, entity_id=str(book.id), account_id=str(bank.id), partners=[{"name": "Outside"}])
    p = deal.partners.get(ours=False)
    _put(kofi, deal, partner_id=str(p.id))
    moves.record(actor=kofi, family_group=family_group, deal_id=deal.id, d={"kind": "money_back", "amount": "1500"})
    closing.propose(actor=kofi, family_group=family_group, deal_id=deal.id)
    deal.refresh_from_db()
    if not closing.settled(deal):
        closing.settle(deal, kofi)
        deal.refresh_from_db()
    assert "undo" not in presenters.can_of(deal, access.acts_of(c, deal), c, frozen=False)
    with pytest.raises(PermissionDeniedError):
        moves.undo(actor=c, family_group=family_group, deal_id=deal.id)


def test_a_partner_who_can_no_longer_answer_does_not_block_the_closing(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    book, bank = family_book(family_group, kofi)
    deal = new_deal(kofi, family_group, entity_id=str(book.id), account_id=str(bank.id), partners=[{"person_id": str(ama.person_id)}])
    _yes(ama, deal)
    _put(kofi, deal)
    ama.is_active = False
    ama.save()
    closing.propose(actor=kofi, family_group=family_group, deal_id=deal.id)
    deal.refresh_from_db()
    assert closing._asked_to_confirm(deal) == []


def test_a_private_deal_needs_proof_for_a_partner_who_can_no_longer_answer(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    deal = _private(kofi, family_group, partners=[{"person_id": str(ama.person_id)}])
    _yes(ama, deal)
    _put(kofi, deal)
    ama.is_active = False
    ama.save()
    closing.propose(actor=kofi, family_group=family_group, deal_id=deal.id)
    p = deal.partners.get(ours=False)
    with pytest.raises(ValidationPlatformError, match="Attach the document"):
        closing.confirm(actor=kofi, family_group=family_group, deal_id=deal.id, d={"partner_id": str(p.id)})


def test_someone_who_does_not_use_the_app_is_added_by_name(family_group):
    from apps.departments.families.models import FamilyMembership
    from apps.platform.identity.models import Person

    kofi = member("kofi", family_group)
    nana = Person.objects.create(legal_name="Nana Mensah", date_of_birth=datetime.date(1940, 1, 1))
    FamilyMembership.objects.create(family_group=family_group, person=nana, status="active")
    with pytest.raises(ValidationPlatformError, match="by name"):
        new_deal(kofi, family_group, partners=[{"person_id": str(nana.id)}])


def test_a_family_deal_can_be_given_to_someone_else_to_run(family_group):
    kofi, ama, steward = (member(n, family_group) for n in ("kofi", "ama", "steward"))
    c = console(steward)
    deal = new_deal(kofi, family_group)
    url = f"/api/v1/deals/{deal.id}/"
    assert client(ama, family_group).patch(url, {"run_by_person_id": str(ama.person_id)}, format="json").status_code == 403
    r = client(c, family_group).patch(url, {"run_by_person_id": str(ama.person_id)}, format="json")
    assert r.status_code == 200 and "change_runner" in r.json()["can"]
    deal.refresh_from_db()
    assert deal.run_by == ama
    assert Notification.objects.filter(recipient=ama, source_object_id=str(deal.id)).exists()
    # The console names who runs it; it still changes nothing else.
    assert client(c, family_group).patch(url, {"name": "Other", "run_by_person_id": str(kofi.person_id)}, format="json").status_code == 403


def test_nothing_about_a_deal_changes_while_it_is_being_closed(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    book, bank = family_book(family_group, kofi)
    deal = new_deal(kofi, family_group, entity_id=str(book.id), account_id=str(bank.id), partners=[{"person_id": str(ama.person_id)}])
    _yes(ama, deal)
    _put(kofi, deal)
    closing.propose(actor=kofi, family_group=family_group, deal_id=deal.id)
    for d in ({"name": "Other"}, {"our_percent": "10"}):
        with pytest.raises(ValidationPlatformError, match="being closed"):
            services.update_deal(actor=kofi, deal=deal, d=d)


def test_a_keeper_who_may_not_know_a_private_deal_reads_no_name(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    deal = _private(kofi, family_group)
    with mock.patch.object(moves, "_may_post_now", return_value=False), mock.patch.object(moves, "_confirmers", return_value=[ama]):
        _put(kofi, deal)
    assert not any("Quiet" in f"{n.title} {n.body}" for n in Notification.objects.filter(recipient=ama))
    with mock.patch.object(keepers, "may_move", side_effect=lambda a, fa: a == ama), mock.patch.object(keepers, "holds", return_value=True):
        rows = client(ama, family_group).get("/api/v1/deals/waiting/").json()
    assert rows and rows[0]["deal_name"] == "A private deal" and rows[0]["amount"] == "1000.00"


def test_the_closing_says_who_approved_it_by_name(family_group):
    kofi, ama = member("kofi", family_group), member("ama", family_group)
    book, bank = family_book(family_group, kofi)
    deal = new_deal(kofi, family_group, entity_id=str(book.id), account_id=str(bank.id))
    _put(kofi, deal)
    closing.propose(actor=kofi, family_group=family_group, deal_id=deal.id)
    from apps.departments.places.models import PlaceRequest
    from apps.platform.approvals.services import record_decision

    record_decision(request=PlaceRequest.objects.get(target_id=deal.id, kind="close_deal").approval, actor=ama, decision="approve")
    deal.refresh_from_db()
    said = presenters.detail(deal, access.acts_of(kofi, deal), kofi)["closing"]["approved_by"]
    assert said and str(ama.id) not in said and "Ama" in said


@pytest.mark.parametrize("holder", ["us", "partner"])
def test_a_deal_with_money_in_it_can_be_finished_by_its_new_owner(family_group, holder):
    from apps.departments.deals import money, place
    from apps.departments.deals.models import Deal

    from .helpers import assert_books_balance, role_balance

    kofi, ama = member("kofi", family_group), member("ama", family_group)
    deal = _private(kofi, family_group, holder=holder, partners=[{"name": "Outside"}])
    p = deal.partners.get(ours=False)
    old_book = deal.entity
    _put(kofi, deal, "12000")
    if holder == "us":
        _put(kofi, deal, "6000", partner_id=str(p.id))
    before = role_balance(old_book, "deals_in_progress")
    place.set_owner(Deal.objects.get(pk=deal.pk), ama.person, kofi)
    deal = Deal.objects.get(pk=deal.pk)
    can = presenters.can_of(deal, access.acts_of(ama, deal), ama, frozen=False)
    assert "choose_book" in can and not {"add_money", "propose_close", "undo"} & set(can)
    with pytest.raises(ValidationPlatformError, match="Choose the book"):
        _put(ama, deal, "10")
    book, bank = personal_book(ama, family_group)
    services.update_deal(actor=ama, deal=deal, d={"entity_id": str(book.id), "account_id": str(bank.id)})
    capital = 18000 if holder == "us" else 12000
    assert role_balance(book, "deals_in_progress") == capital
    with pytest.raises(ValidationPlatformError, match="last owner"):
        moves.undo(actor=ama, family_group=family_group, deal_id=deal.id)
    moves.record(actor=ama, family_group=family_group, deal_id=deal.id, d={"kind": "money_back", "amount": "24000"})
    closing.propose(actor=ama, family_group=family_group, deal_id=deal.id)
    deal = Deal.objects.get(pk=deal.pk)
    if holder == "us":  # by the money each put in: 6,000 profit, a third of it theirs
        with mock.patch.object(closing, "_outside_proof", side_effect=lambda a, d, pid, doc: d.partners.filter(id=pid).update(confirmed_at=timezone.now())):
            closing.confirm(actor=ama, family_group=family_group, deal_id=deal.id, d={"partner_id": str(p.id)})
        deal = Deal.objects.get(pk=deal.pk)
        assert closing.payouts(deal)[p.id] == 8000
        moves.record(actor=ama, family_group=family_group, deal_id=deal.id, d={"kind": "share_paid", "amount": "8000", "partner_id": str(p.id)})
        deal = Deal.objects.get(pk=deal.pk)
    else:
        deal.partners.update(confirmed_at=timezone.now())
        closing.advance(deal, ama)
        deal = Deal.objects.get(pk=deal.pk)
    assert deal.status == "closed" and money.position(deal).in_progress == -(24000 - capital)
    assert role_balance(book, "deals_in_progress") == 0 and role_balance(book, "held_for_partners") == 0
    assert role_balance(old_book, "deals_in_progress") == before  # the last owner's book is untouched
    assert_books_balance(book)
