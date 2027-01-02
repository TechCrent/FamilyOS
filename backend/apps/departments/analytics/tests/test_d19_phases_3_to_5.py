"""D19 Phases 3–5: every figure follows the viewer's access, small groups are
hidden, estimates are labelled, a shared report gives each viewer their own figures; plus what-if plans,
data-quality checks, the monthly summary and keeper alerts."""

import datetime

import pytest
from django.utils import timezone

from apps.departments.analytics import planning
from apps.departments.analytics import reports as rep
from apps.departments.analytics import services as an
from apps.departments.analytics.sources import REGISTRY
from apps.departments.finance import services as fin
from apps.departments.finance.models import FamilyFinanceApprover, FinancialAccessGrant
from apps.departments.finance.tests.test_finance_children import _child
from apps.departments.finance.tests.test_finance_phase2 import fund, people, personal  # noqa: F401
from apps.departments.properties.tests.test_property_stage2 import ppl  # noqa: F401  (fixture)
from apps.departments.documents.tests.test_documents import private_media  # noqa: F401  (fixture; autouse there)
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.notifications.models import Notification

G = FinancialAccessGrant.AccessLevel


def _spend(people, entity, bank, amount="250"):
    entity.accounts.filter(keeper=None).update(keeper=people["ama"])
    category = entity.ledger_accounts.filter(kind="expense").first()
    return fin.record_transaction(actor=people["ama"], entity=entity, kind="expense", amount=amount,
                                  date=timezone.localdate(), description="Roof repair", account_id=bank.id,
                                  category_id=category.id)


@pytest.mark.django_db
def test_a_books_reports_follow_its_own_access(family_group, people, fund, personal):
    entity, bank = fund
    _spend(people, entity, bank)
    mine = an.run(account=people["ama"], family_group=family_group, code="d07.book.in_out", book=str(entity.id))
    assert mine["status"] == "ok" and any(v for _, v in [(r["label"], r["value"]) for r in mine["rows"]])
    with pytest.raises(PermissionDeniedError):  # Nana has no access to the fund
        an.run(account=people["nana"], family_group=family_group, code="d07.book.in_out", book=str(entity.id))
    own, _ = personal
    with pytest.raises(PermissionDeniedError):  # nobody else sees Ama's own money
        an.run(account=people["esi"], family_group=family_group, code="d07.book.balance", book=str(own.id))
    with pytest.raises(ValidationPlatformError):  # a book's reports aren't saved-report material
        rep.create_definition(account=people["ama"], family_group=family_group, title="X",
                              source_codes=["d07.book.in_out"])


@pytest.mark.django_db
def test_under_18s_get_no_amounts_from_a_books_reports(family_group, people, fund):
    entity, _ = fund
    kid = _child(family_group)
    fin.grant_access(account=people["ama"], entity=entity, grantee=kid, level=G.VIEW)
    with pytest.raises(PermissionDeniedError, match="under-18s"):
        an.run(account=kid, family_group=family_group, code="d07.book.loans", book=str(entity.id))


@pytest.mark.django_db
def test_family_wide_totals_only_for_family_approvers(family_group, people, fund):
    with pytest.raises(PermissionDeniedError):
        an.run(account=people["kofi"], family_group=family_group, code="d07.family.in_out")
    FamilyFinanceApprover.objects.create(family_group=family_group, account=people["esi"])
    assert an.run(account=people["esi"], family_group=family_group, code="d07.family.in_out")["status"] == "ok"
    # In a saved report, a source the viewer may not see is simply left out, not a failure.
    d = rep.create_definition(account=people["kofi"], family_group=family_group, title="Mine",
                              source_codes=["d07.family.in_out", "d09.tasks.by_status"])
    run = rep.run_report(account=people["kofi"], family_group=family_group, definition_id=d.id)
    statuses = {r["source"]: r["status"] for r in run["results"]}
    assert statuses == {"d07.family.in_out": "not_allowed", "d09.tasks.by_status": "ok"}


@pytest.mark.django_db
def test_small_groups_are_hidden_for_welfare_and_education(family_group, people):
    for code in ("d15.welfare.cases", "d16.education.current_status"):
        assert REGISTRY[code].min_group_size >= 3 and REGISTRY[code].sensitive
    rows, total, hidden = an.suppress([("Open", 2), ("Closed", 5)], 3)
    assert [r["label"] for r in rows if r.get("value") is not None and not r.get("suppressed")] == ["Closed"] and hidden == 1


@pytest.mark.django_db
def test_estimates_are_labelled_with_their_assumptions(family_group, people, fund):
    entity, _ = fund
    result = an.run(account=people["ama"], family_group=family_group, code="d07.book.forecast", book=str(entity.id))
    assert result["provenance"]["kind"] == "estimate" and result["provenance"]["assumptions"]
    assert all("(estimate)" in r["label"] for r in result["rows"])
    assert an.run(account=people["ama"], family_group=family_group, code="d09.tasks.by_status")["provenance"]["kind"] == "actual"


@pytest.mark.django_db
def test_what_if_plans_are_private_and_estimates(family_group, people, fund):
    entity, _ = fund
    plan = planning.save_scenario(account=people["ama"], family_group=family_group, book_id=entity.id,
                                  data={"title": "New roof", "months": 6, "monthly_out_change": "100",
                                        "one_offs": [{"month": 2, "amount": "-2000", "label": "Roof"}]})
    assert len(plan["rows"]) == 6 and plan["provenance"]["kind"] == "estimate"
    assert plan["rows"][1]["value"] < plan["rows"][0]["value"]  # the one-off lands in month 2
    with pytest.raises(PermissionDeniedError):
        planning.project(account=people["esi"], family_group=family_group, scenario_id=plan["id"])
    with pytest.raises(PermissionDeniedError):  # no access to the book, no plan on it
        planning.save_scenario(account=people["nana"], family_group=family_group, book_id=entity.id,
                               data={"title": "Mine"})
    with pytest.raises(ValidationPlatformError):
        planning.save_scenario(account=people["ama"], family_group=family_group, book_id=entity.id,
                               data={"title": "Bad", "months": 3, "one_offs": [{"month": 9, "amount": "1"}]})


@pytest.mark.django_db
def test_a_shared_report_gives_each_viewer_their_own_figures(family_group, people):
    from apps.departments.tasks import services as tasks

    ama, kofi = people["ama"], people["kofi"]
    tasks.create_task(account=ama, family_group=family_group, title="Ama's own errand")
    d = rep.create_definition(account=ama, family_group=family_group, title="My tasks", source_codes=["d09.tasks.by_status"])
    shared = planning.share(account=ama, family_group=family_group, definition_id=d.id, username="kofi")
    mine = rep.run_report(account=ama, family_group=family_group, definition_id=d.id)
    theirs = rep.run_report(account=kofi, family_group=family_group, definition_id=shared["copy_id"])
    total = lambda run: sum(r["value"] or 0 for r in run["results"][0]["rows"])  # noqa: E731
    assert total(mine) == 1 and total(theirs) == 0
    assert Notification.objects.filter(recipient=kofi, title__contains="shared a report").exists()


@pytest.mark.django_db
def test_the_monthly_summary_goes_out_once_a_month(family_group, people):
    ama = people["ama"]
    d = rep.create_definition(account=ama, family_group=family_group, title="Tasks", source_codes=["d09.tasks.by_status"])
    planning.subscribe(account=ama, family_group=family_group, definition_id=d.id, on=True)
    first = timezone.localdate().replace(day=1) + datetime.timedelta(days=32)
    first = first.replace(day=1)
    assert planning.send_monthly_summaries(today=first + datetime.timedelta(days=1)) == 1  # a missed 1st catches up
    assert planning.send_monthly_summaries(today=first) == 0  # once a month
    assert planning.send_monthly_summaries(today=first + datetime.timedelta(days=2)) == 0
    assert Notification.objects.filter(recipient=ama, title__startswith="Your monthly summary").count() == 1


@pytest.mark.django_db
def test_keepers_hear_about_payments_over_a_set_amount(family_group, people, fund):
    entity, bank = fund
    bank.keeper = people["esi"]
    bank.save(update_fields=["keeper"])
    with pytest.raises(PermissionDeniedError):
        fin.set_large_payment_alert(actor=people["nana"], entity=entity, threshold="100")
    fin.set_large_payment_alert(actor=people["ama"], entity=entity, threshold="300")
    _spend(people, entity, bank, "250")
    assert not Notification.objects.filter(recipient=people["esi"], title__startswith="Large payment").exists()
    big = _spend(people, entity, bank, "500")
    assert not Notification.objects.filter(title__startswith="Large payment").exists()  # it waits for esi, who keeps the account
    fin.confirm_waiting(actor=people["esi"], tx=big)
    assert Notification.objects.filter(recipient=people["esi"], title__startswith="Large payment").count() == 1


@pytest.mark.django_db
def test_data_quality_checks_are_for_each_areas_managers(family_group, people, fund):
    entity, bank = fund
    from apps.departments.finance.models import Transaction

    category = entity.ledger_accounts.filter(kind="income").first()
    Transaction.objects.create(entity=entity, kind="income", status="expected", amount="50", currency=bank.currency,
                               date=timezone.localdate() - datetime.timedelta(days=10), description="Late dues",
                               account=bank, category=category, created_by=people["ama"])
    checks = {c["check"]: c["count"] for c in planning.data_quality(account=people["ama"], family_group=family_group)}
    assert checks["Expected money past its date, not marked as arrived"] == 1
    assert checks["Fund accounts with no keeper"] == 1
    assert planning.data_quality(account=people["nana"], family_group=family_group) == []



@pytest.mark.django_db
def test_a_bad_book_id_is_not_found_not_a_crash(family_group, people):
    with pytest.raises(PermissionDeniedError):
        an.run(account=people["ama"], family_group=family_group, code="d07.book.in_out", book="not-a-book")
    assert planning.list_scenarios(account=people["ama"], family_group=family_group, book_id="nope") == []


@pytest.mark.django_db
def test_sharing_twice_makes_one_copy(family_group, people):
    d = rep.create_definition(account=people["ama"], family_group=family_group, title="T", source_codes=["d09.tasks.by_status"])
    a = planning.share(account=people["ama"], family_group=family_group, definition_id=d.id, username="kofi")
    b = planning.share(account=people["ama"], family_group=family_group, definition_id=d.id, username="kofi")
    assert a["copy_id"] == b["copy_id"]


@pytest.mark.django_db
def test_rows_that_mean_nothing_added_up_show_no_total(family_group, people, fund):
    entity, _ = fund
    balance = an.run(account=people["ama"], family_group=family_group, code="d07.book.balance", book=str(entity.id))
    assert balance["total"] is None
    assert an.run(account=people["ama"], family_group=family_group, code="d09.tasks.by_status")["total"] is not None


@pytest.mark.django_db
def test_the_monthly_summary_rechecks_access_when_it_sends(family_group, people):
    """D19 review G2: someone who has left the family since subscribing gets nothing."""
    from apps.departments.families.models import FamilyMembership

    kofi = people["kofi"]
    d = rep.create_definition(account=kofi, family_group=family_group, title="Tasks", source_codes=["d09.tasks.by_status"])
    planning.subscribe(account=kofi, family_group=family_group, definition_id=d.id, on=True)
    FamilyMembership.objects.filter(person=kofi.person, family_group=family_group).update(
        status=FamilyMembership.MembershipStatus.INACTIVE)

    first = (timezone.localdate().replace(day=1) + datetime.timedelta(days=32)).replace(day=1)
    assert planning.send_monthly_summaries(today=first) == 0
    assert not Notification.objects.filter(recipient=kofi, title__startswith="Your monthly summary").exists()
    assert not rep.ReportRun.objects.filter(owner=kofi).exists()


@pytest.mark.django_db
def test_running_and_exporting_a_report_are_logged_without_the_figures(family_group, people):
    """D19 review G3."""
    from apps.departments.tasks import services as tasks
    from apps.platform.audit.models import AuditRecord

    ama = people["ama"]
    tasks.create_task(account=ama, family_group=family_group, title="Secret errand title")
    d = rep.create_definition(account=ama, family_group=family_group, title="My tasks", source_codes=["d09.tasks.by_status"])
    run = rep.run_report(account=ama, family_group=family_group, definition_id=d.id)
    rep.export_csv(account=ama, family_group=family_group, run_id=run["id"])
    entries = AuditRecord.objects.filter(department="D19", actor=ama, object_id=str(run["id"]))
    assert set(entries.values_list("action", flat=True)) == {"analytics.report_run", "analytics.report_exported"}
    text = " ".join(str(v) for e in entries for v in e.__dict__.values())
    assert "My tasks" not in text and "Secret errand" not in text and "d09.tasks" not in text


@pytest.mark.django_db
def test_the_records_to_tidy_named_in_the_decision_sheet(family_group, people, fund, monkeypatch):
    """D19 review G4 (decision 19.6): books not reconciled, members with no date of birth, properties with no
    documents. Counts only."""
    from decimal import Decimal

    from apps.departments.families.models import FamilyMembership
    from apps.departments.finance.models import Reconciliation

    entity, bank = fund
    ama = people["ama"]
    checks = lambda: {c["check"]: c["count"] for c in planning.data_quality(account=ama, family_group=family_group)}  # noqa: E731
    assert checks()["Books not reconciled since last month"] >= 1
    before = checks()["Books not reconciled since last month"]
    Reconciliation.objects.create(account=bank, statement_date=timezone.localdate(), statement_balance=Decimal("0"),
                                  ledger_balance=Decimal("0"), difference=Decimal("0"), status="balanced")
    assert checks()["Books not reconciled since last month"] == before - 1
    # The people and property checks are for those areas' administrators.
    assert "Family members with no date of birth" not in checks()
    monkeypatch.setattr(planning, "_perm", lambda account, fg, code: True)
    missing = checks()["Family members with no date of birth"]
    m = FamilyMembership.objects.filter(family_group=family_group, status="active", is_archived=False,
                                        person__date_of_birth__isnull=False).select_related("person").first()
    type(m.person).objects.filter(pk=m.person_id).update(date_of_birth=None)
    assert checks()["Family members with no date of birth"] == missing + 1
    assert "Properties with no documents" in checks()
    assert all(isinstance(c["count"], int) for c in planning.data_quality(account=ama, family_group=family_group))


@pytest.mark.django_db
def test_welfare_cases_by_stage_counts_cases_and_hides_small_groups(family_group):
    """The source read (case, access) pairs as cases and always failed."""
    from apps.departments.welfare import services as wf
    from apps.departments.welfare.tests.test_response import _cat, team  # noqa: F401
    from apps.departments.welfare.tests.test_welfare import _grant, _member

    ama = _member("ama", family_group)
    officer = _member("officer", family_group)
    _grant(officer, family_group, wf.PERM_OFFICER)
    for i in range(3):
        wf.create_case(account=ama, family_group=family_group, category_id=_cat(), summary=f"Need {i}",
                       beneficiary_person=ama.person)
    result = an.run(account=officer, family_group=family_group, code="d15.welfare.cases")
    assert result["status"] == "ok"
    shown = [r for r in result["rows"] if not r["suppressed"]]
    assert sum(r["value"] for r in shown) == 3 and result["chart"] == "bars"


@pytest.mark.django_db
def test_a_discrepancy_is_not_a_reconciliation(family_group, people, fund):
    """Only a balanced reconciliation counts, and every open account in the book needs one."""
    from decimal import Decimal

    from apps.departments.finance.models import Reconciliation

    entity, bank = fund
    ama = people["ama"]
    count = lambda: {c["check"]: c["count"] for c in planning.data_quality(account=ama, family_group=family_group)}[  # noqa: E731
        "Books not reconciled since last month"]
    before = count()
    Reconciliation.objects.create(account=bank, statement_date=timezone.localdate(), statement_balance=Decimal("5"),
                                  ledger_balance=Decimal("0"), difference=Decimal("5"), status="discrepancy")
    assert count() == before


@pytest.mark.django_db
def test_a_document_linked_from_the_documents_area_counts_for_a_property(family_group, ppl, private_media):  # noqa: F811
    """Documents attach through the Documents area's own link as well as the property's."""
    from apps.departments.documents.models import DocumentLink
    from apps.departments.documents.tests.test_documents import _upload
    from apps.departments.properties.tests.test_property_stage2 import _family_house

    prop = _family_house(ppl, family_group)
    admin = ppl["admin"]
    count = lambda: {c["check"]: c["count"] for c in planning.data_quality(account=admin, family_group=family_group)}[  # noqa: E731
        "Properties with no documents"]
    before = count()
    assert before >= 1
    doc = _upload(admin, family_group, title="Deed", owner_type="family")
    DocumentLink.objects.create(document=doc, family_group=family_group, record_type="Property", record_id=str(prop.id))
    assert count() == before - 1
