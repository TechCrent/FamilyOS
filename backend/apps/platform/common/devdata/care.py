"""Households, welfare and education."""

import datetime

from django.utils import timezone

from apps.platform.authz.authority import approve_delegation, grant_delegation
from apps.platform.authz.models import DelegatedAuthority
from apps.departments.education.models import EducationProfile, Enrolment, Institution
from apps.departments.education.services import create_enrolment, create_institution, create_programme, update_profile
from apps.departments.households.models import Household, HouseholdMember
from apps.departments.households.operations import add_item, add_shopping
from apps.departments.households.services import Ctx, add_member, create_household, link_property, view_of
from apps.departments.welfare.models import WelfareCase, WelfareCategory
from apps.departments.welfare.response import save_contact
from apps.departments.welfare.services import add_note, create_case


def _household(ada, family, name, category, location, description):
    household = Household.objects.filter(family_group=family, name=name).first()
    if household is None:
        household = create_household(
            account=ada, family_group=family,
            data={"name": name, "category": category, "location": location, "description": description},
        )
    return household, view_of(Ctx(ada, family), household)


def _resident(ada, household, view, person, occupancy):
    if household.members.filter(person=person).exists():
        return
    add_member(account=ada, household=household, view=view, person=person, occupancy=occupancy,
               status=HouseholdMember.Status.ACTIVE)


def seed_care(world) -> None:
    family, ada, kwame = world.family, world.ada, world.kwame
    people = world.people

    accra, accra_view = _household(
        ada, family, "Accra household (Dev)", Household.Category.FAMILY_RESIDENCE, "Accra",
        "Synthetic Accra household.",
    )
    kumasi, kumasi_view = _household(
        ada, family, "Kumasi household (Dev)", Household.Category.BRANCH_RESIDENCE, "Kumasi",
        "Synthetic Kumasi household.",
    )
    _resident(ada, accra, accra_view, ada.person, HouseholdMember.Occupancy.PERMANENT)
    _resident(ada, accra, accra_view, kwame.person, HouseholdMember.Occupancy.RELATIVE)
    _resident(ada, accra, accra_view, people["abena_jnr"], HouseholdMember.Occupancy.CHILD)
    _resident(ada, kumasi, kumasi_view, people["akua"], HouseholdMember.Occupancy.PERMANENT)
    _resident(ada, kumasi, kumasi_view, people["kwame_asante"], HouseholdMember.Occupancy.RELATIVE)
    if not accra.inventory.filter(name="Rice (Dev)").exists():
        add_item(account=ada, household=accra, view=accra_view, name="Rice (Dev)", quantity=4, unit="kg", location="Pantry")
    if not accra.shopping.filter(name="Milk (Dev)").exists():
        add_shopping(account=ada, household=accra, view=accra_view, name="Milk (Dev)", quantity=2, unit="carton")
    if not kumasi.inventory.filter(name="Garden tools (Dev)").exists():
        add_item(account=ada, household=kumasi, view=kumasi_view, name="Garden tools (Dev)", quantity=1, unit="set")
    if world.house is not None and not accra.properties.filter(property=world.house).exists():
        link_property(account=ada, household=accra, view=accra_view, property_id=world.house.id,
                      basis="family_owned", is_primary=True, starts_on=datetime.date(2012, 9, 1))

    category = WelfareCategory.objects.filter(family_group=None, code="temporary-hardship").first()
    if category and not WelfareCase.objects.filter(family_group=family, summary="Synthetic temporary hardship (Dev)").exists():
        case = create_case(
            account=ada, family_group=family, category_id=category.id,
            summary="Synthetic temporary hardship (Dev)",
            details="Synthetic case for local development. No real situation is described.",
            beneficiary_person=ada.person, urgency=WelfareCase.Urgency.ROUTINE,
        )
        add_note(account=ada, case=case, text="Synthetic note. This case is not a real request for help.")
    if not ada.person.emergency_contacts.filter(name="Kwame Appiah (Dev)").exists():
        save_contact(account=ada, data={
            "name": "Kwame Appiah (Dev)", "relationship": "Brother", "phone": "+233200000099",
            "purpose": "primary", "username": "kwame",
        })

    _education(ada, kwame, family, people)


def _education(ada, kwame, family, people):
    cousin = people["abena_jnr"]
    delegation = DelegatedAuthority.objects.filter(
        family_group=family, represented=cousin, representative=ada.person,
        status__in=[DelegatedAuthority.Status.PENDING, DelegatedAuthority.Status.APPROVED],
    ).first()
    if delegation is None:
        delegation = grant_delegation(
            family_group=family, represented=cousin, representative=ada.person,
            basis=DelegatedAuthority.Basis.PARENTAL_AUTHORITY,
            scopes=[{"department": "D16", "resource_type": "EducationRecord", "permitted_actions": ["edit", "view"]}],
            granted_by=ada, reason="Synthetic parental authority so Ada can open a minor cousin's education record.",
        )
    if delegation.status == DelegatedAuthority.Status.PENDING:
        approve_delegation(delegation=delegation, actor=kwame)

    update_profile(account=ada, person=ada.person, family_group=family, changes={
        "current_status": EducationProfile.CurrentStatus.NOT_IN_EDUCATION,
        "learning_interests": "Family history (Dev)",
        "family_visible_sections": ["current_study", "history"],
    })
    update_profile(account=ada, person=cousin, family_group=family, changes={
        "current_status": EducationProfile.CurrentStatus.SCHOOL,
        "family_visible_sections": ["current_study"],
    })
    university = Institution.objects.filter(family_group=family, name="Dev University (Dev)").first()
    if university is None:
        university = create_institution(account=ada, family_group=family, data={
            "name": "Dev University (Dev)", "kind": Institution.Kind.UNIVERSITY, "country": "Ghana", "city": "Accra",
        })
    school = Institution.objects.filter(family_group=family, name="Dev Secondary School (Dev)").first()
    if school is None:
        school = create_institution(account=ada, family_group=family, data={
            "name": "Dev Secondary School (Dev)", "kind": Institution.Kind.SECONDARY, "country": "Ghana", "city": "Accra",
        })
    degree = university.programmes.filter(name="BSc Computing (Dev)").first()
    if degree is None:
        degree = create_programme(account=ada, institution=university, data={
            "name": "BSc Computing (Dev)", "qualification_type": "bachelors", "structure": "other",
        })
    if not Enrolment.objects.filter(person=ada.person, programme_name="BSc Computing (Dev)").exists():
        create_enrolment(
            account=ada, family_group=family, person=ada.person, institution=university, programme=degree,
            status=Enrolment.Status.ENROLLED, data={"starts_on": datetime.date(2008, 9, 1)},
        )
    if not Enrolment.objects.filter(person=cousin, programme_name="Junior secondary (Dev)").exists():
        create_enrolment(
            account=ada, family_group=family, person=cousin, institution=school, programme=None,
            status=Enrolment.Status.ENROLLED,
            data={"programme_name": "Junior secondary (Dev)", "starts_on": timezone.localdate().replace(month=9, day=1)},
        )
