"""D16 Stage 2: results and calculations within one grading system, sections
and privacy, verification, qualifications, applications, opportunities,
mentorship consent, programmes and assistance."""

import datetime

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.authz.models import DelegatedAuthority, DelegatedAuthorityScope, Permission, Role, RoleAssignment
from apps.departments.education.models import EducationProfile
from apps.departments.education.models_stage2 import Course, Qualification
from apps.departments.families.models import FamilyMembership
from apps.platform.identity.models import Person, UserAccount

PW = "CorrectHorseBattery1!"


@pytest.fixture
def fam(db, family_group):
    """ada (student), kofi (member, parent), esi (verifier), ben (programmes + assistance), boss (everything)."""
    codes = ["d16.records.verify", "d16.programmes.manage", "d16.assistance.coordinate", "d16.institutions.manage"]
    perms = {c: Permission.objects.get_or_create(code=c, defaults={"name": c, "department": "D16"})[0] for c in codes}
    out = {}
    for name, mine in (("ada", []), ("kofi", []), ("esi", ["d16.records.verify"]),
                       ("ben", ["d16.programmes.manage", "d16.assistance.coordinate"]), ("boss", codes)):
        p = Person.objects.create(legal_name=f"{name.title()} Darko", preferred_name=name.title(), date_of_birth=datetime.date(1995, 1, 1))
        acc = UserAccount.objects.create_user(username=name, password=PW, person=p)
        FamilyMembership.objects.create(family_group=family_group, person=p, status="active")
        if mine:
            role = Role.objects.create(family_group=family_group, code=f"r-{name}", name=name, department="D16")
            role.permissions.add(*[perms[c] for c in mine])
            RoleAssignment.objects.create(account=acc, family_group=family_group, role=role)
        out[name] = acc
    return out


def cl(account, fg):
    c = APIClient()
    c.force_authenticate(account)
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(fg.id)
    return c


def act(c, action, **data):
    return c.post(f"/api/v1/education/actions/{action}/", data, format="json")


def rec(c, person, rtype, **data):
    r = act(c, "record", person_id=str(person.person_id if hasattr(person, "person_id") else person.id), kind=rtype, data=data)
    assert r.status_code == 200, r.json()
    return r.json()


def records(c, person):
    return c.get(f"/api/v1/education/records/{person.person_id}/")


@pytest.mark.django_db
def test_results_grades_and_gpa_stay_within_their_grading_system(fam, family_group):
    ada = cl(fam["ada"], family_group)
    ug = act(ada, "grading-system", name="UG 4.0", kind="points", bands=[
        {"label": "A", "min": 80, "max": 100, "points": 4}, {"label": "B", "min": 70, "max": 79.99, "points": 3},
        {"label": "C", "min": 60, "max": 69.99, "points": 2}, {"label": "F", "min": 0, "max": 59.99, "points": 0, "pass": False}]).json()
    pct = act(ada, "grading-system", name="WAEC %", kind="percentage", bands=[{"label": "Pass", "min": 50, "max": 100}]).json()
    c1 = rec(ada, fam["ada"], "course", title="Calculus", period="2025 S1", credits=3, grading_system_id=ug["id"], status="in_progress")
    act(ada, "result", course_id=c1["id"], kind="assignment", title="Quiz", score=18, max_score=20, weight=40)
    out = act(ada, "result", course_id=c1["id"], kind="exam", title="Final", score=70, max_score=100, weight=60).json()
    assert out["final_mark"] == "78.00" and out["final_grade"] == "B"
    act(ada, "record-update", kind="course", id=c1["id"], data={"status": "completed"})
    c2 = rec(ada, fam["ada"], "course", title="Physics", period="2025 S1", credits=2, grading_system_id=ug["id"], status="in_progress")
    act(ada, "result", course_id=c2["id"], kind="exam", title="Final", score=85, max_score=100)
    act(ada, "record-update", kind="course", id=c2["id"], data={"status": "completed"})
    c3 = rec(ada, fam["ada"], "course", title="English", period="2020", grading_system_id=pct["id"], status="in_progress")
    act(ada, "result", course_id=c3["id"], kind="exam", title="WASSCE", score=65, max_score=100)
    act(ada, "record-update", kind="course", id=c3["id"], data={"status": "completed"})
    calcs = {c["grading_system"]: c for c in records(ada, fam["ada"]).json()["calculations"]}
    assert set(calcs) == {"UG 4.0", "WAEC %"}  # never combined
    assert calcs["UG 4.0"]["cumulative_gpa"] == "3.40" and calcs["UG 4.0"]["credits_earned"] == "5.00"
    assert calcs["UG 4.0"]["includes_unverified"] and calcs["WAEC %"]["cumulative_gpa"] is None
    # A course can't be completed without a result.
    c4 = rec(ada, fam["ada"], "course", title="Empty", grading_system_id=ug["id"])
    assert act(ada, "record-update", kind="course", id=c4["id"], data={"status": "completed"}).status_code == 400
    # Revising a grading system makes a new version; old courses keep theirs.
    v2 = act(ada, "grading-system", replaces=ug["id"], kind="points", bands=[{"label": "A", "min": 75, "max": 100, "points": 4}]).json()
    assert v2["version"] == 2 and str(Course.objects.get(id=c1["id"]).grading_system_id) == ug["id"]


@pytest.mark.django_db
def test_records_private_by_section_and_family_leaders_get_nothing(fam, family_group):
    ada, kofi, boss = (cl(fam[n], family_group) for n in ("ada", "kofi", "boss"))
    rec(ada, fam["ada"], "skill", name="Python", category="software", level="advanced")
    rec(ada, fam["ada"], "achievement", kind="award", title="Best student", portfolios=["family"])
    rec(ada, fam["ada"], "achievement", kind="competition", title="Private prize")
    assert records(kofi, fam["ada"]).status_code == 403
    assert records(boss, fam["ada"]).status_code == 403
    prof, _ = EducationProfile.objects.get_or_create(person=fam["ada"].person)
    prof.family_visible_sections = ["achievements"]
    prof.save()
    seen = records(kofi, fam["ada"]).json()
    assert "skill" not in seen and [a["title"] for a in seen["achievement"]] == ["Best student"]
    assert "history" not in seen["achievement"][0]
    assert act(kofi, "record", person_id=str(fam["ada"].person_id), kind="skill", data={"name": "x", "category": "other", "level": "basic"}).status_code == 403


@pytest.mark.django_db
def test_verification_is_independent_and_reset_by_key_changes(fam, family_group, monkeypatch):
    ada, esi, boss = (cl(fam[n], family_group) for n in ("ada", "esi", "boss"))
    q = rec(ada, fam["ada"], "qualification", kind="professional_certification", title="ACCA Part 1", awarding_body="ACCA", status="in_progress")
    assert q["verification"] == "self_reported" and "not proof" in q["note"]
    assert act(ada, "record-update", kind="qualification", id=q["id"], data={"status": "completed"}).status_code == 400  # needs date
    act(ada, "record-update", kind="qualification", id=q["id"], data={"status": "completed", "completed_on": "2025-06-01"})
    monkeypatch.setattr("apps.departments.education.stage2.can_view_record", lambda **k: True)
    assert act(ada, "record-document", kind="qualification", id=q["id"], document_id="11111111-1111-4111-8111-111111111111").json()["verification"] == "documented"
    assert act(ada, "record-verify", kind="qualification", id=q["id"], note="Checked the ACCA register").status_code == 403
    assert act(boss, "record-verify", kind="qualification", id=q["id"], note="Checked the ACCA register").status_code == 403  # can't see it
    assert act(esi, "record-verify", kind="qualification", id=q["id"], note="Checked").status_code == 403  # can't see it either
    prof, _ = EducationProfile.objects.get_or_create(person=fam["ada"].person)
    prof.family_visible_sections = ["qualifications"]
    prof.save()
    assert act(esi, "record-verify", kind="qualification", id=q["id"], note="short").status_code == 400
    assert act(esi, "record-verify", kind="qualification", id=q["id"], note="Checked the ACCA public register").json()["verification"] == "verified"
    out = act(ada, "record-update", kind="qualification", id=q["id"], data={"credential_id": "X-99"}).json()
    assert out["verification"] == "documented"


@pytest.mark.django_db
def test_qualification_renewals_and_application_deadlines(fam, family_group):
    from apps.departments.education.stage2 import education_daily

    ada = cl(fam["ada"], family_group)
    today = timezone.localdate()
    rec(ada, fam["ada"], "qualification", kind="industry_credential", title="First aid", status="completed",
        completed_on=str(today - datetime.timedelta(days=700)), expires_on=str(today + datetime.timedelta(days=30)))
    old = rec(ada, fam["ada"], "qualification", kind="industry_credential", title="Old licence", status="awarded",
              completed_on="2020-01-01", expires_on=str(today - datetime.timedelta(days=1)))
    app = rec(ada, fam["ada"], "application", institution_name="Sample University", programme_name="MSc Data Science", status="preparing",
              deadline=str(today + datetime.timedelta(days=3)))
    counts = education_daily()
    assert counts == {"renewals": 1, "deadlines": 1, "expired": 1}
    assert Qualification.objects.get(id=old["id"]).status == "expired"
    assert {n.title for n in fam["ada"].notifications.all()} >= {"A qualification needs renewing soon", "An application deadline is close"}
    # Checklist: once every item is done, it's ready to submit.
    act(ada, "checklist", id=app["id"], item="Transcript")
    act(ada, "checklist", id=app["id"], item="Two references")
    act(ada, "checklist", id=app["id"], index=0, done=True)
    act(ada, "checklist", id=app["id"], index=1, done=True)
    assert records(ada, fam["ada"]).json()["application"][0]["status"] == "ready_to_submit"


@pytest.mark.django_db
def test_opportunities_are_checked_by_someone_else(fam, family_group):
    ada, esi = cl(fam["ada"], family_group), cl(fam["esi"], family_group)
    o = act(ada, "opportunity", name="GETFund Scholarship", kind="scholarship", sponsor="GETFund", deadline="2026-12-31").json()
    assert o["verification"] == "unverified"
    assert act(esi, "opportunity-check", id=o["id"], note="Checked on getfund.gov.gh").json()["verification"] == "verified"
    fa = rec(ada, fam["ada"], "funding_application", opportunity_id=o["id"], status="preparing")
    out = act(ada, "record-update", kind="funding_application", id=fa["id"], data={"status": "awarded", "finance_reference": "D07-JRN-0042"}).json()
    assert out["status"] == "awarded" and out["finance_reference"] == "D07-JRN-0042"


@pytest.mark.django_db
def test_mentorship_needs_consent_and_stays_private(fam, family_group):
    ada, kofi, boss = (cl(fam[n], family_group) for n in ("ada", "kofi", "boss"))
    m = act(ada, "mentorship", mentor_username="kofi", purpose="Prepare for the CFA exams", frequency="monthly").json()
    assert m["status"] == "proposed" and m["awaiting"] == ["mentor"]
    assert act(boss, "mentorship-respond", id=m["id"], response="accept").status_code == 403
    assert act(kofi, "mentorship-respond", id=m["id"], response="accept").json()["status"] == "active"
    act(ada, "mentorship-note", id=m["id"], text="Struggling with ethics")
    act(kofi, "mentorship-note", id=m["id"], text="My own reminder", private=True)
    ada_view = [x for x in ada.get("/api/v1/education/family/").json()["mentorships"] if x["id"] == m["id"]][0]
    assert [n["text"] for n in ada_view["notes"]] == ["Struggling with ethics"]
    assert boss.get("/api/v1/education/family/").json()["mentorships"] == []


@pytest.mark.django_db
def test_a_declined_mentoring_waits_for_nobody(fam, family_group):
    """It used to read "waiting for mentor" after the mentor declined."""
    ada, kofi = cl(fam["ada"], family_group), cl(fam["kofi"], family_group)
    m = act(ada, "mentorship", mentor_username="kofi", purpose="Learn bookkeeping", frequency="monthly").json()
    out = act(kofi, "mentorship-respond", id=m["id"], response="decline", note="No time this year").json()
    assert out["status"] == "declined" and out["awaiting"] == []


@pytest.mark.django_db
def test_minor_mentee_needs_guardian_consent_and_guardian_sees_no_notes(fam, family_group):
    child = Person.objects.create(legal_name="Kwesi Darko", date_of_birth=timezone.localdate().replace(year=timezone.localdate().year - 12))
    child_acc = UserAccount.objects.create_user(username="kwesi", password=PW, person=child)
    FamilyMembership.objects.create(family_group=family_group, person=child, status="active")
    d = DelegatedAuthority.objects.create(family_group=family_group, represented=child, representative=fam["kofi"].person,
                                          basis="parental_authority", status="approved", granted_by=fam["kofi"])
    DelegatedAuthorityScope.objects.create(delegation=d, department="D16", resource_type="EducationRecord", permitted_actions=["view", "edit"])
    esi, kwesi, kofi = cl(fam["esi"], family_group), cl(child_acc, family_group), cl(fam["kofi"], family_group)
    m = act(esi, "mentorship", mentee_id=str(child.id), mentor_username="esi", purpose="Help with maths").json()
    assert set(m["awaiting"]) == {"mentee", "guardian"}
    act(kwesi, "mentorship-respond", id=m["id"], response="accept")
    assert act(kofi, "mentorship-respond", id=m["id"], response="accept").json()["status"] == "active"
    act(kwesi, "mentorship-note", id=m["id"], text="I find fractions hard")
    guardian_view = [x for x in kofi.get("/api/v1/education/family/").json()["mentorships"] if x["id"] == m["id"]]
    assert guardian_view == [] or "notes" not in guardian_view[0]
    rec_view = kofi.get(f"/api/v1/education/records/{child.id}/").json()["mentorships"][0]
    assert "notes" not in rec_view


@pytest.mark.django_db
def test_family_programme_attendance_and_certificates(fam, family_group):
    ben, ada, kofi = (cl(fam[n], family_group) for n in ("ben", "ada", "kofi"))
    assert act(ada, "programme", title="Money basics", kind="financial_literacy").status_code == 403
    p = act(ben, "programme", title="Money basics", kind="financial_literacy", certificate_on_completion=True).json()
    act(ben, "programme-act", id=p["id"], step="session", title="Budgeting", on="2026-12-01")
    act(ada, "programme-act", id=p["id"], step="join")
    act(kofi, "programme-act", id=p["id"], step="join")
    p = ben.get("/api/v1/education/family/").json()["programmes"][0]
    ada_part = next(x for x in p["participants"] if x["name"] == "Ada")
    act(ben, "programme-act", id=p["id"], step="attendance", participant_id=ada_part["id"], session_id=p["sessions"][0]["id"])
    act(ben, "programme-act", id=p["id"], step="complete", participant_id=ada_part["id"])
    mine = ada.get("/api/v1/education/family/").json()["programmes"][0]
    assert mine["me"]["completed"] and mine["me"]["certificate_issued_on"] and "participants" not in mine
    assert records(ada, fam["ada"]).json()["achievement"][0]["title"] == "Completed: Money basics"
    assert act(kofi, "programme-act", id=p["id"], step="complete", participant_id=ada_part["id"]).status_code == 403


@pytest.mark.django_db
def test_assistance_requests_keep_money_elsewhere(fam, family_group):
    ada, ben, kofi = (cl(fam[n], family_group) for n in ("ada", "ben", "kofi"))
    assert act(kofi, "assistance", person_id=str(fam["ada"].person_id), category="books", description="Textbooks for semester 2").status_code == 403
    aid = act(ada, "assistance", category="books", description="Textbooks for semester 2", estimated_cost="GHS 800").json()["id"]
    assert fam["ben"].notifications.filter(title="An educational support request is waiting").exists()
    assert kofi.get("/api/v1/education/family/").json()["assistance"] == []
    assert act(ben, "assistance-coordinate", id=aid, status="arranged").status_code == 400
    assert act(ben, "assistance-coordinate", id=aid, status="arranged", finance_reference="PAY-2026-0091").status_code == 200
    mine = ada.get("/api/v1/education/family/").json()["assistance"][0]
    assert mine["status"] == "arranged" and mine["finance_reference"] == "PAY-2026-0091"


@pytest.mark.django_db
def test_imported_results_are_never_verified(fam, family_group):
    ada = cl(fam["ada"], family_group)
    csv_text = "course,period,credits,assessment,score,max_score\nChemistry,2024 S2,3,Final,72,100\nBiology,2024 S2,3,Final,120,100\n,2024,1,x,1,1\n"
    prev = act(ada, "import-results", person_id=str(fam["ada"].person_id), csv=csv_text).json()
    assert prev["valid_rows"] == 1 and len(prev["errors"]) == 2 and prev["created"] == 0
    act(ada, "import-results", person_id=str(fam["ada"].person_id), csv=csv_text, apply=True)
    c = records(ada, fam["ada"]).json()["course"][0]
    assert c["source"] == "imported" and c["verification"] == "self_reported" and c["results"][0]["source"] == "imported"


@pytest.mark.django_db
def test_goal_milestones_create_tasks_and_completion_is_not_verification(fam, family_group):
    ada = cl(fam["ada"], family_group)
    g = rec(ada, fam["ada"], "goal", title="Learn French", category="language", target_level="B1")
    act(ada, "milestone", id=g["id"], title="Finish A2 course", due="2026-12-20", make_task=True)
    from apps.departments.tasks.models import Task

    assert Task.objects.filter(originating_department="D16", assignee=fam["ada"]).exists()
    act(ada, "milestone", id=g["id"], index=0, done=True)
    out = act(ada, "record-update", kind="goal", id=g["id"], data={"status": "achieved"}).json()
    assert "isn't independently verified" in out["note"] and out["verification"] == "self_reported"


@pytest.mark.django_db
def test_an_unknown_mentor_username_is_named_as_such(fam, family_group):
    """it used to say "Name the mentor."."""
    ada = cl(fam["ada"], family_group)
    r = act(ada, "mentorship", mentor_username="nobody_here", purpose="Learn bookkeeping", frequency="monthly")
    assert r.status_code == 400 and "No one has that username" in r.json()["error"]["message"]
