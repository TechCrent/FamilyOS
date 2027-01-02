"""Deleting for every kind: who answers, restore rights, going ahead alone, and the clean-up after 30 days."""

import datetime

import pytest
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

from .. import asking, daily, lifecycle, people
from .. import requests as pr_
from ..models import PlaceRequest
from .helpers import Thing, console, member

S = PlaceRequest.Status


@pytest.fixture
def ppl(family_group):
    return {n: member(n, family_group) for n in ("steward", "kofi", "ama", "esi")}


def _ask_delete(actor, family_group, thing, approver=None, reason="Not used any more"):
    return asking.ask(actor=actor, family_group=family_group, kind="delete", target_type="fake", target_id=thing.id, reason=reason,
                      approver_id=approver.id if approver else None)


@pytest.mark.django_db
def test_a_family_delete_needs_the_console_and_one_adult_then_can_be_restored(family_group, ppl):
    c = console(ppl["steward"])
    thing = Thing(family_group, ppl["kofi"].person)
    opts = asking.options(actor=ppl["kofi"], family_group=family_group, kind="delete", target_type="fake", target_id=thing.id)
    assert opts["allowed"] and opts["console"] is True and opts["alone"] is None
    assert {a["name"] for a in opts["adults"]} == {"Ama", "Esi"}  # not the person who holds the console: they can't give both answers
    with pytest.raises(ValidationPlatformError, match="Choose the adult"):
        _ask_delete(ppl["kofi"], family_group, thing)
    with pytest.raises(ValidationPlatformError, match="Choose an adult"):
        asking.ask(actor=ppl["kofi"], family_group=family_group, kind="delete", target_type="fake", target_id=thing.id, reason="old", approver_id=c.id)
    with pytest.raises(ValidationPlatformError, match="can't answer this"):
        asking.ask(actor=ppl["kofi"], family_group=family_group, kind="delete", target_type="fake", target_id=thing.id, reason="old",
                   approver_id=ppl["steward"].id)
    pr = _ask_delete(ppl["kofi"], family_group, thing, ppl["ama"])
    assert {a.id for a in pr_._assignees(pr.approval)} == {ppl["ama"].id, c.id}
    pr_.decide(request=pr, actor=ppl["ama"], decision="approve")
    assert not thing.hidden
    pr_.decide(request=pr, actor=c, decision="approve")
    pr.refresh_from_db()
    assert thing.hidden and pr.status == S.DONE and pr.restorable_until > timezone.now() + datetime.timedelta(days=29)
    # Restore rights: whoever asked, and the console; nobody else.
    assert lifecycle.deleted_rows(ppl["esi"], family_group) == []
    with pytest.raises(PermissionDeniedError):
        lifecycle.restore(actor=ppl["esi"], family_group=family_group, request_id=pr.id)
    assert len(lifecycle.deleted_rows(ppl["kofi"], family_group)) == 1 and len(lifecycle.deleted_rows(c, family_group)) == 1
    lifecycle.restore(actor=c, family_group=family_group, request_id=pr.id)
    pr.refresh_from_db()
    assert not thing.hidden and pr.status == S.RESTORED and pr.restored_by_id == c.id
    with pytest.raises(ValidationPlatformError, match="any more"):
        lifecycle.restore(actor=ppl["kofi"], family_group=family_group, request_id=pr.id)
    assert Notification.objects.filter(recipient=ppl["kofi"], title__contains="Brought back").count() == 1


@pytest.mark.django_db
def test_asked_by_the_console_one_other_adult_answers_and_the_holder_cannot_be_that_adult(family_group, ppl):
    c = console(ppl["steward"])
    thing = Thing(family_group, ppl["kofi"].person)
    opts = asking.options(actor=c, family_group=family_group, kind="delete", target_type="fake", target_id=thing.id)
    assert opts["console"] is False and {a["name"] for a in opts["adults"]} == {"Kofi", "Ama", "Esi"}
    holder_opts = asking.options(actor=ppl["steward"], family_group=family_group, kind="delete", target_type="fake", target_id=thing.id)
    assert holder_opts["console"] is False
    pr = _ask_delete(c, family_group, thing, ppl["ama"])
    assert [a.id for a in pr_._assignees(pr.approval)] == [ppl["ama"].id]
    pr_.decide(request=pr, actor=ppl["ama"], decision="approve")
    assert thing.hidden


@pytest.mark.django_db
def test_with_no_separate_adult_the_console_alone_answers(family_group):
    steward, kofi = member("steward", family_group), member("kofi", family_group)
    c = console(steward)
    thing = Thing(family_group, kofi.person)
    opts = asking.options(actor=kofi, family_group=family_group, kind="delete", target_type="fake", target_id=thing.id)
    assert opts["console"] is True and opts["adults"] == [] and "console decides" in opts["words"]
    pr = _ask_delete(kofi, family_group, thing)
    assert [a.id for a in pr_._assignees(pr.approval)] == [c.id]
    pr_.decide(request=pr, actor=c, decision="approve")
    assert thing.hidden


@pytest.mark.django_db
def test_one_adult_only_it_goes_ahead_after_seven_days_and_can_be_called_off(family_group):
    steward = member("steward", family_group)
    console(steward)  # held by the only adult
    thing, other = Thing(family_group, steward.person), Thing(family_group, steward.person, name="Other")
    opts = asking.options(actor=steward, family_group=family_group, kind="delete", target_type="fake", target_id=thing.id)
    assert opts["alone"] == "after_7_days" and "7 days" in opts["words"]
    pr, calledoff = _ask_delete(steward, family_group, thing), _ask_delete(steward, family_group, other)
    assert pr.approval is None and pr.goes_ahead_at is not None and "unless you call it off" in pr_.status_label(pr)
    pr_.withdraw(request=calledoff, actor=steward)
    assert lifecycle.go_ahead() == 0 and not thing.hidden  # not yet
    PlaceRequest.objects.filter(pk__in=[pr.pk, calledoff.pk]).update(goes_ahead_at=timezone.now() - datetime.timedelta(minutes=1))
    assert lifecycle.go_ahead() == 1
    pr.refresh_from_db()
    assert thing.hidden and not other.hidden and pr.status == S.DONE and pr.restorable_until is not None


@pytest.mark.django_db
def test_alone_but_another_adult_arrived_it_is_closed_to_be_asked_properly(family_group):
    steward = member("steward", family_group)
    console(steward)
    thing = Thing(family_group, steward.person)
    pr = _ask_delete(steward, family_group, thing)
    member("ama", family_group)
    PlaceRequest.objects.filter(pk=pr.pk).update(goes_ahead_at=timezone.now() - datetime.timedelta(minutes=1))
    lifecycle.go_ahead()
    pr.refresh_from_db()
    assert pr.status == S.LAPSED and not thing.hidden


@pytest.mark.django_db
def test_a_private_delete_is_done_at_once_by_its_owner_and_only_they_can_restore_it(family_group, ppl):
    c = console(ppl["steward"])
    thing = Thing(family_group, ppl["kofi"].person, private=True)
    for stranger in (ppl["ama"], c):
        with pytest.raises(PermissionDeniedError, match="Not found"):
            asking.options(actor=stranger, family_group=family_group, kind="delete", target_type="fake", target_id=thing.id)
        with pytest.raises(PermissionDeniedError, match="Not found"):
            _ask_delete(stranger, family_group, thing)
    opts = asking.options(actor=ppl["kofi"], family_group=family_group, kind="delete", target_type="fake", target_id=thing.id)
    assert opts["alone"] == "now"
    pr = _ask_delete(ppl["kofi"], family_group, thing, reason="")
    assert thing.hidden and pr.status == S.DONE and pr.private and pr.approval is None
    # Never shown to the console, nobody else restores it, nothing is told.
    assert lifecycle.deleted_rows(c, family_group) == [] and lifecycle.deleted_rows(ppl["ama"], family_group) == []
    assert len(lifecycle.deleted_rows(ppl["kofi"], family_group)) == 1
    for stranger in (c, ppl["ama"], ppl["steward"]):
        with pytest.raises(PermissionDeniedError):
            lifecycle.restore(actor=stranger, family_group=family_group, request_id=pr.id)
    assert pr_.brief(pr, c) is None and pr_.brief(pr, ppl["ama"]) is None and pr_.brief(pr, ppl["kofi"]) is not None
    assert Notification.objects.filter(title__contains="Thing").count() == 0
    lifecycle.restore(actor=ppl["kofi"], family_group=family_group, request_id=pr.id)
    assert not thing.hidden


@pytest.mark.django_db
def test_a_private_deletion_is_sealed_in_the_audit_log_and_the_approvals_lists(family_group, ppl):
    from apps.platform.audit.models import AuditRecord
    from apps.platform.audit.sealing import readable

    c = console(ppl["steward"])
    thing = Thing(family_group, ppl["kofi"].person, private=True)
    pr = _ask_delete(ppl["kofi"], family_group, thing, reason="")
    rows = list(AuditRecord.objects.filter(object_type="PlaceRequest", object_id=str(pr.id)))
    assert rows
    for stranger in (c, ppl["ama"]):
        assert readable(rows, account=stranger, family_group=family_group) == []
    assert readable(rows, account=ppl["kofi"], family_group=family_group) == rows
    # A family one is open to the console.
    family_thing = Thing(family_group, ppl["kofi"].person, name="Shared")
    fpr = _ask_delete(ppl["kofi"], family_group, family_thing, ppl["ama"])
    frows = list(AuditRecord.objects.filter(object_type="PlaceRequest", object_id=str(fpr.id)))
    assert readable(frows, account=c, family_group=family_group) == frows


@pytest.mark.django_db
def test_what_blocks_a_delete_is_said_plainly_and_nothing_is_asked(family_group, ppl):
    console(ppl["steward"])
    thing = Thing(family_group, ppl["kofi"].person, blocks=["Rent is unpaid.", "A repair is open."])
    opts = asking.options(actor=ppl["kofi"], family_group=family_group, kind="delete", target_type="fake", target_id=thing.id)
    assert opts["allowed"] is False and opts["blockers"] == ["Rent is unpaid.", "A repair is open."] and "Rent is unpaid." in opts["why_not"]
    with pytest.raises(ValidationPlatformError, match="It can't go yet. Rent is unpaid."):
        _ask_delete(ppl["kofi"], family_group, thing, ppl["ama"])
    pr = _ask_delete(ppl["kofi"], family_group, Thing(family_group, ppl["kofi"].person, name="Fine"), ppl["ama"])
    assert pr.status == S.WAITING


@pytest.mark.django_db
def test_the_people_who_may_ask_are_limited(family_group, ppl):
    console(ppl["steward"])
    thing = Thing(family_group, ppl["kofi"].person)
    with pytest.raises(PermissionDeniedError, match="don't run"):
        _ask_delete(ppl["ama"], family_group, thing, ppl["esi"])
    child = member("kid", family_group, born=2015)
    with pytest.raises(PermissionDeniedError, match="under 18"):
        _ask_delete(child, family_group, thing, ppl["esi"])
    with pytest.raises(ValidationPlatformError, match="That can't be asked"):
        asking.ask(actor=ppl["kofi"], family_group=family_group, kind="register", target_type="fake", target_id=thing.id, reason="why")
    with pytest.raises(ValidationPlatformError, match="can't be asked for here"):
        asking.ask(actor=ppl["kofi"], family_group=family_group, kind="delete", target_type="mystery", target_id=thing.id, reason="why")


@pytest.mark.django_db
def test_clean_up_erases_what_was_never_used_and_keeps_what_has_history(family_group, ppl):
    console(ppl["steward"])
    fresh, used = Thing(family_group, ppl["kofi"].person, name="Fresh"), Thing(family_group, ppl["kofi"].person, name="Used", history=True)
    prs = []
    for t in (fresh, used):
        pr = _ask_delete(ppl["kofi"], family_group, t, ppl["ama"])
        for who in (ppl["ama"], people.console_account()):
            pr_.decide(request=pr, actor=who, decision="approve")
        prs.append(pr)
    assert lifecycle.clean_up() == {"erased": 0, "kept": 0}  # still inside the 30 days
    PlaceRequest.objects.filter(pk__in=[p.pk for p in prs]).update(restorable_until=timezone.now() - datetime.timedelta(days=1))
    assert daily.places_daily()["erased"] == 1
    from .helpers import THINGS

    assert str(fresh.id) not in THINGS and used.hidden and str(used.id) in THINGS
    assert [PlaceRequest.objects.get(pk=p.pk).status for p in prs] == [S.ERASED, S.KEPT]
    assert lifecycle.clean_up() == {"erased": 0, "kept": 0}  # again and again is safe


@pytest.mark.django_db
def test_unknown_kinds_are_never_erased(family_group, ppl):
    pr = PlaceRequest.objects.create(
        family_group=family_group, kind="delete", target_type="mystery", target_id="00000000-0000-0000-0000-000000000001", target_name="X",
        requester=ppl["kofi"], status=S.DONE, restorable_until=timezone.now() - datetime.timedelta(days=40), closed_at=timezone.now())
    assert lifecycle.clean_up() == {"erased": 0, "kept": 1}
    pr.refresh_from_db()
    assert pr.status == S.KEPT
    with pytest.raises(ValidationPlatformError):
        from .. import registry

        registry.kind_of("mystery")


@pytest.mark.django_db
def test_to_private_is_asked_like_a_deletion_and_to_family_goes_to_the_approver(family_group, ppl):
    from .helpers import record_calls

    c = console(ppl["steward"])
    record_calls("to_private")
    record_calls("to_family")
    shared = Thing(family_group, ppl["kofi"].person, name="Shared")
    pr = asking.ask(actor=ppl["kofi"], family_group=family_group, kind="to_private", target_type="fake", target_id=shared.id, reason="Mine alone",
                    approver_id=ppl["ama"].id)
    assert {a.id for a in pr_._assignees(pr.approval)} == {ppl["ama"].id, c.id} and pr.approval.metadata["need"] == "all"
    mine = Thing(family_group, ppl["esi"].person, name="Mine", private=True)
    with pytest.raises(ValidationPlatformError, match="no one who can answer|No one"):
        asking.ask(actor=ppl["esi"], family_group=family_group, kind="to_family", target_type="fake", target_id=mine.id, reason="Share it")
    opts = asking.options(actor=ppl["esi"], family_group=family_group, kind="to_family", target_type="fake", target_id=mine.id)
    assert opts["allowed"] is False

    @pr_.approvers_for("to_family", "fake")
    def _who(request):
        return [ppl["ama"], c]

    opts = asking.options(actor=ppl["esi"], family_group=family_group, kind="to_family", target_type="fake", target_id=mine.id)
    assert opts["allowed"] and "name, type and your reason" in opts["words"]
    fam = asking.ask(actor=ppl["esi"], family_group=family_group, kind="to_family", target_type="fake", target_id=mine.id, reason="Share it")
    assert fam.private and fam.approval.metadata["private"] is True
    # The approver sees it in their notices; nobody else does, and the console's family list leaves it out unless it must answer.
    assert Notification.objects.filter(recipient=ppl["kofi"], title__contains="Mine").count() == 0


@pytest.mark.django_db
def test_a_deletion_whose_adult_left_asks_another_adult(family_group, ppl):
    from apps.departments.families.models import FamilyMembership

    c = console(ppl["steward"])
    thing = Thing(family_group, ppl["kofi"].person)
    pr = _ask_delete(ppl["kofi"], family_group, thing, ppl["ama"])
    FamilyMembership.objects.filter(person=ppl["ama"].person).update(status="inactive")
    assert pr_.reassign(pr) is True
    assert {a.id for a in pr_._assignees(pr.approval)} == {ppl["esi"].id, c.id}
    pr_.decide(request=pr, actor=c, decision="approve")
    pr_.decide(request=pr, actor=ppl["esi"], decision="approve")
    assert thing.hidden


@pytest.mark.django_db
def test_approving_something_no_kind_knows_how_to_carry_out_changes_nothing(family_group, ppl):
    from .helpers import ask_open

    pr = ask_open(ppl["kofi"], family_group, Thing(family_group, ppl["kofi"].person), [ppl["ama"]], kind="share_change")
    pr_.decide(request=pr, actor=ppl["ama"], decision="approve")
    pr.refresh_from_db()
    assert pr.status == S.LAPSED and "can't be carried out" in pr.note


@pytest.mark.django_db
def test_a_child_cannot_bring_back_what_their_guardian_deleted(family_group, ppl):
    kid = member("kid", family_group, born=datetime.date.today().year - 10)
    thing = Thing(family_group, kid.person, private=True)
    thing.hidden = True
    pr = PlaceRequest(family_group=family_group, kind="delete", target_type="fake", target_id=thing.id, private=True, requester=ppl["kofi"])
    assert not lifecycle.may_restore(kid, pr)
