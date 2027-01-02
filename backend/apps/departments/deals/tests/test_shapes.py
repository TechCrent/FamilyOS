"""Nobody is stuck: one adult, two adults with one holding the console, a guardian with a child, and a large family can all open
and close a deal. One person never counts twice."""

import datetime

import pytest

from apps.departments.deals import closing, moves, services
from apps.departments.deals.models import Deal
from apps.departments.families.models import FamilyMembership
from apps.departments.places.models import PlaceRequest
from apps.platform.approvals.services import record_decision
from apps.platform.identity.models import Person, UserAccount

from .helpers import assert_books_balance, cash, console, family_book, member, new_deal


def _run(fg, runner, book, bank, partners, back="24000", **kw):
    deal = new_deal(runner, fg, entity_id=str(book.id), account_id=str(bank.id), profit_split="equal", loss_split="equal", partners=partners, **kw)
    return deal


def _money(fg, runner, deal, partner):
    moves.record(actor=runner, family_group=fg, deal_id=deal.id, d={"kind": "put_in", "amount": "12000"})
    moves.record(actor=runner, family_group=fg, deal_id=deal.id, d={"kind": "put_in", "amount": "6000", "partner_id": str(partner.id)})
    moves.record(actor=runner, family_group=fg, deal_id=deal.id, d={"kind": "money_back", "amount": "24000"})


def _finish_payouts(fg, runner, deal):
    deal.refresh_from_db()
    for pid, owed in closing.payouts(deal).items():
        moves.record(actor=runner, family_group=fg, deal_id=deal.id, d={"kind": "share_paid", "amount": str(owed), "partner_id": str(pid)})
    deal.refresh_from_db()
    assert deal.status == "closed"


def test_one_adult_and_a_partner_from_outside(family_group):
    ama = member("ama", family_group)
    book, bank = family_book(family_group, ama)
    deal = _run(family_group, ama, book, bank, [{"name": "Mr Boateng"}])
    p = deal.partners.get(ours=False)
    _money(family_group, ama, deal, p)
    closing.propose(actor=ama, family_group=family_group, deal_id=deal.id)
    deal.refresh_from_db()
    assert deal.status == "closing" and not PlaceRequest.objects.filter(target_id=deal.id).exists()
    _finish_payouts(family_group, ama, deal)
    assert cash(bank) == 103000
    assert_books_balance(book)


def test_two_adults_one_holds_the_console_nobody_approves_their_own(family_group):
    ama, kofi = member("ama", family_group), member("kofi", family_group)
    console(ama)  # ama holds the console: she and it are one person
    book, bank = family_book(family_group, ama)
    deal = _run(family_group, ama, book, bank, [{"person_id": str(kofi.person_id)}])
    services.answer_naming(actor=kofi, deal_id=deal.id, family_group=family_group, yes=True)
    _money(family_group, ama, deal, deal.partners.get(person=kofi.person))
    closing.propose(actor=ama, family_group=family_group, deal_id=deal.id)
    closing.confirm(actor=kofi, family_group=family_group, deal_id=deal.id, d={})
    deal.refresh_from_db()
    assert not PlaceRequest.objects.filter(target_id=deal.id, status="waiting").exists()
    assert closing.settled(deal)  # nobody else could answer, so the partner's yes was all there was
    _finish_payouts(family_group, ama, deal)
    assert_books_balance(book)


def test_two_adults_the_other_one_approves_and_the_console_is_not_asked_twice(family_group):
    ama, kofi, esi = (member(n, family_group) for n in ("ama", "kofi", "esi"))
    c = console(esi)  # esi holds the console
    book, bank = family_book(family_group, ama)
    deal = _run(family_group, ama, book, bank, [{"person_id": str(kofi.person_id)}])
    services.answer_naming(actor=kofi, deal_id=deal.id, family_group=family_group, yes=True)
    _money(family_group, ama, deal, deal.partners.get(person=kofi.person))
    closing.propose(actor=ama, family_group=family_group, deal_id=deal.id)
    closing.confirm(actor=kofi, family_group=family_group, deal_id=deal.id, d={})
    req = PlaceRequest.objects.get(target_id=deal.id, kind="close_deal")
    from apps.departments.places import requests as pr
    assert len({a.id for a in pr._assignees(req.approval)}) <= 2
    assert len(pr._one_per_person(pr._assignees(req.approval))) == 1
    with pytest.raises(Exception):
        record_decision(request=req.approval, actor=ama, decision="approve")  # the asker never answers
    record_decision(request=req.approval, actor=esi, decision="approve")
    deal.refresh_from_db()
    assert closing.settled(deal)


def _child_with_guardian(fg, guardian, name="kid"):
    from apps.departments.finance.models import ChildMoneyGuardian

    kid_p = Person.objects.create(legal_name=name.title(), date_of_birth=datetime.date.today() - datetime.timedelta(days=365 * 9))
    FamilyMembership.objects.create(family_group=fg, person=kid_p, status="active")
    from apps.platform.authz.models import DelegatedAuthority

    ChildMoneyGuardian.objects.create(family_group=fg, child=kid_p, account=guardian, named_by=guardian, reason="parent")
    DelegatedAuthority.objects.create(family_group=fg, represented=kid_p, representative=guardian.person, granted_by=guardian,
                                      basis=DelegatedAuthority.Basis.PARENTAL_AUTHORITY, status=DelegatedAuthority.Status.APPROVED)
    return kid_p


def test_a_guardian_with_a_child_partner_can_open_and_close_it(family_group):
    ama = member("ama", family_group)
    kid = _child_with_guardian(family_group, ama)
    book, bank = family_book(family_group, ama)
    deal = _run(family_group, ama, book, bank, [{"person_id": str(kid.id)}])
    p = deal.partners.get(person=kid)
    with pytest.raises(Exception):  # no money for a partner who hasn't been said yes for
        moves.record(actor=ama, family_group=family_group, deal_id=deal.id, d={"kind": "put_in", "amount": "6000", "partner_id": str(p.id)})
    services.answer_naming(actor=ama, deal_id=deal.id, family_group=family_group, yes=True)  # the guardian answers for the child
    _money(family_group, ama, deal, p)
    closing.propose(actor=ama, family_group=family_group, deal_id=deal.id)
    closing.confirm(actor=ama, family_group=family_group, deal_id=deal.id, d={})  # the guardian confirms for the child
    deal.refresh_from_db()
    assert closing.settled(deal)  # the only adult is guardian and proposer: nobody else to ask
    _finish_payouts(family_group, ama, deal)
    assert_books_balance(book)


def test_a_large_family_asks_an_adult_who_is_not_in_the_deal(family_group):
    ama, kofi, esi, yaw, nana = (member(n, family_group) for n in ("ama", "kofi", "esi", "yaw", "nana"))
    book, bank = family_book(family_group, ama)
    deal = _run(family_group, ama, book, bank, [{"person_id": str(kofi.person_id)}])
    services.answer_naming(actor=kofi, deal_id=deal.id, family_group=family_group, yes=True)
    _money(family_group, ama, deal, deal.partners.get(person=kofi.person))
    closing.propose(actor=ama, family_group=family_group, deal_id=deal.id)
    # before the partner confirms, nobody is asked to approve
    assert not PlaceRequest.objects.filter(target_id=deal.id).exists()
    closing.confirm(actor=kofi, family_group=family_group, deal_id=deal.id, d={})
    req = PlaceRequest.objects.get(target_id=deal.id, kind="close_deal")
    from apps.departments.places import requests as pr
    asked = {a.id for a in pr._assignees(req.approval)}
    assert asked == {esi.id, yaw.id, nana.id}
    with pytest.raises(Exception):
        record_decision(request=req.approval, actor=kofi, decision="approve")  # a partner can't approve
    record_decision(request=req.approval, actor=yaw, decision="approve")
    assert closing.settled(Deal.objects.get(pk=deal.pk))


def test_a_dispute_keeps_it_open_and_both_see_why(family_group):
    ama, kofi, esi = (member(n, family_group) for n in ("ama", "kofi", "esi"))
    book, bank = family_book(family_group, ama)
    deal = _run(family_group, ama, book, bank, [{"person_id": str(kofi.person_id)}])
    services.answer_naming(actor=kofi, deal_id=deal.id, family_group=family_group, yes=True)
    _money(family_group, ama, deal, deal.partners.get(person=kofi.person))
    closing.propose(actor=ama, family_group=family_group, deal_id=deal.id)
    closing.dispute(actor=kofi, family_group=family_group, deal_id=deal.id, reason="The cost of transport is missing")
    deal.refresh_from_db()
    assert deal.status == "open"
    from apps.departments.deals import presenters
    for who in (ama, kofi):
        d = presenters.detail(deal, services.access.acts_of(who, deal), who)
        assert d["disputes"][0]["note"] == "The cost of transport is missing"
