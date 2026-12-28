"""Property, business, finance, documents and the service directory."""

import datetime

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.departments.businesses.models import Business, BusinessMember
from apps.departments.businesses.services import add_member, add_reported_interest, propose_business, review_registration as review_business
from apps.departments.directory.models import ApplicationListing, DirectoryCategory, ServiceProvider
from apps.departments.directory.services import create_listing, set_application_status, set_provider_status
from apps.departments.documents.models import Document, DocumentCategory
from apps.departments.documents.services import share_document, upload_document
from apps.departments.finance.investments import create_investment, record
from apps.departments.finance.models import Budget, FinancialAccessGrant, FinancialEntity, Investment, LedgerAccount, Transaction
from apps.departments.finance.services import add_account, create_budget, create_financial_entity, grant_access, record_transaction
from apps.departments.properties.models import Property
from apps.departments.properties.services import (
    add_schedule,
    create_tenancy,
    propose_property,
    record_interest,
    review_registration as review_property,
)


def seed_holdings(world) -> None:
    family, ada, kwame = world.family, world.ada, world.kwame
    people = world.people

    house = Property.objects.filter(family_group=family, name="Accra family house (Dev)").first()
    if house is None:
        house = propose_property(
            account=ada, family_group=family, name="Accra family house (Dev)",
            property_type=Property.PropertyType.RESIDENTIAL, ownership=Property.Ownership.COLLECTIVE,
            city="Accra", country="Ghana", description="Synthetic family house.",
        )
    if house.review_status != "approved":
        house = review_property(account=kwame, prop=house, decision="approve")
    plot = Property.objects.filter(family_group=family, name="Kumasi family plot (Dev)").first()
    if plot is None:
        plot = propose_property(
            account=ada, family_group=family, name="Kumasi family plot (Dev)",
            property_type=Property.PropertyType.LAND, ownership=Property.Ownership.COLLECTIVE,
            city="Kumasi", country="Ghana", description="Synthetic family plot.",
        )
    if plot.review_status != "approved":
        plot = review_property(account=kwame, prop=plot, decision="approve")
    world.house = house
    world.plot = plot
    if not house.interests.filter(holder_person=people["kwabena"]).exists():
        record_interest(
            account=ada, prop=house, interest_type="family_collective", holder_person=people["kwabena"],
            share_percentage=100, notes="Synthetic collective interest. Not a title deed.",
        )
    if not house.tenancies.filter(tenant_name="Mensah family (Dev)").exists():
        create_tenancy(
            account=ada, prop=house, tenant_name="Mensah family (Dev)", rent_amount="1500.00",
            frequency="monthly", starts_on=datetime.date(2024, 1, 1), currency="GHS",
        )
    if not house.schedules.filter(name="Roof check (Dev)").exists():
        add_schedule(
            account=ada, prop=house, name="Roof check (Dev)", category="roofing", every_months=12,
            next_due=timezone.localdate() + datetime.timedelta(days=90),
        )

    business = Business.objects.filter(family_group=family, name="Family Trading (Dev)").first()
    if business is None:
        business = propose_business(
            account=ada, family_group=family, name="Family Trading (Dev)",
            description="Synthetic family business.", industry="retail", country="Ghana",
            structure=Business.Structure.PRIVATE,
        )
    if business.review_status != "approved":
        business = review_business(account=kwame, business=business, decision="approve")
    if not BusinessMember.objects.filter(business=business, account=kwame, ended_at__isnull=True).exists():
        add_member(account=ada, business=business, member=kwame, role=BusinessMember.Role.ADMIN)
    if not business.ownership_interests.filter(holder_person=ada.person).exists():
        add_reported_interest(
            account=ada, business=business, holder_person=ada.person, share_percentage=40,
            notes="Synthetic reported share. Not verified ownership.", kind="shareholder",
        )
    world.business = business

    personal = FinancialEntity.objects.filter(family_group=family, name="Ada personal (Dev)").first()
    if personal is None:
        personal = create_financial_entity(
            account=ada, family_group=family, name="Ada personal (Dev)",
            entity_type=FinancialEntity.EntityType.PERSON, description="Synthetic personal ledger.",
        )
    fund = FinancialEntity.objects.filter(family_group=family, name="Appiah family fund (Dev)").first()
    if fund is None:
        fund = create_financial_entity(
            account=ada, family_group=family, name="Appiah family fund (Dev)",
            entity_type=FinancialEntity.EntityType.FAMILY_FUND, description="Synthetic family fund.",
            purpose="Family gatherings and upkeep. Synthetic.",
        )
    if not FinancialAccessGrant.objects.filter(entity=fund, account=kwame, is_archived=False).exists():
        grant_access(account=ada, entity=fund, grantee=kwame, level=FinancialAccessGrant.AccessLevel.VIEW,
                     reason="Synthetic view of the family fund.")
    _ledger(ada, personal, "Everyday account (Dev)", "Savings (Dev)")
    _ledger(ada, fund, "Fund account (Dev)", "Fund reserve (Dev)")
    _investments(ada, kwame, fund)

    genealogy = _document(ada, family, "Family genealogy note (Dev)", "family-genealogy", "A synthetic genealogy note.\n")
    _document(ada, family, "Accra house paper (Dev)", "property-land", "A synthetic property note. Not a deed.\n")
    _document(ada, family, "Council minute (Dev)", "meetings-minutes", "A synthetic meeting minute.\n")
    if genealogy is not None and not genealogy.shares.filter(account=kwame).exists():
        share_document(account=ada, document=genealogy, recipient=kwame)

    app_category = DirectoryCategory.objects.filter(family_group=None, kind="application", code="productivity").first()
    service_category = DirectoryCategory.objects.filter(family_group=None, kind="service", code="healthcare").first()
    listing = ApplicationListing.objects.filter(family_group=family, name="Family notes (Dev)").first()
    if listing is None:
        listing = create_listing(
            account=ada, family_group=family, model=ApplicationListing,
            data={
                "name": "Family notes (Dev)",
                "description": "Synthetic application listing.",
                "scope": "family",
                "category_id": app_category.id if app_category else None,
                "platforms": ["web"],
                "publisher": "Family (Dev)",
            },
        )
    if listing.status == ApplicationListing.Status.PROPOSED:
        set_application_status(account=kwame, listing=listing, status="approved", reason="Synthetic catalogue approval.")
    provider = ServiceProvider.objects.filter(family_group=family, name="Korle Clinic (Dev)").first()
    if provider is None:
        provider = create_listing(
            account=ada, family_group=family, model=ServiceProvider,
            data={
                "name": "Korle Clinic (Dev)",
                "description": "Synthetic clinic. Not a real provider.",
                "scope": "family",
                "provider_type": "healthcare",
                "category_id": service_category.id if service_category else None,
                "website": "https://clinic.example",
            },
        )
    if provider.status == ServiceProvider.Status.PROPOSED:
        set_provider_status(account=ada, provider=provider, status="active")


def _ledger(ada, entity, current_name, savings_name):
    current = entity.accounts.filter(name=current_name).first()
    if current is None:
        keeper = None if entity.is_personal else ada
        current = add_account(actor=ada, entity=entity, name=current_name, institution_name="Dev Bank", keeper=keeper)
        savings = add_account(actor=ada, entity=entity, name=savings_name, institution_name="Dev Bank", keeper=keeper)
        income = LedgerAccount.objects.get(entity=entity, code="4400")
        expense = LedgerAccount.objects.get(entity=entity, code="5000")
        record_transaction(
            actor=ada, entity=entity, kind=Transaction.Kind.INCOME, amount="2500.00",
            date=datetime.date(2026, 1, 15), description="January gift (Dev)", account_id=current.id, category_id=income.id,
        )
        record_transaction(
            actor=ada, entity=entity, kind=Transaction.Kind.EXPENSE, amount="180.00",
            date=datetime.date(2026, 4, 3), description="April groceries (Dev)", account_id=current.id, category_id=expense.id,
        )
        record_transaction(
            actor=ada, entity=entity, kind=Transaction.Kind.TRANSFER, amount="400.00",
            date=datetime.date(2026, 8, 1), description="August transfer to savings (Dev)",
            account_id=current.id, to_account_id=savings.id,
        )
        if not Budget.objects.filter(entity=entity, name="2026 household budget (Dev)").exists():
            create_budget(
                actor=ada, entity=entity, name="2026 household budget (Dev)",
                starts_on=datetime.date(2026, 1, 1), ends_on=datetime.date(2026, 12, 31),
                lines=[{"category_id": expense.id, "amount": "2400.00"}],
                notes="Synthetic budget.",
            )


def _investments(ada, kwame, entity):
    """A treasury bill part-way through its term, shared by two people, and a bond that pays interest twice a year."""
    if Investment.objects.filter(entity=entity).exists():
        return
    account = entity.accounts.filter(name__startswith="Fund account").first()
    today = timezone.localdate()
    create_investment(actor=ada, entity=entity, data={
        "name": "182-day treasury bill (Dev)", "kind": "tbill", "platform": "Dev Bank", "amount": "600.00", "paid_from_id": str(account.id),
        "invested_on": str(today - datetime.timedelta(days=61)), "return_kind": "percent_year", "return_value": "7.5", "term_days": 182,
        "rollover_kind": "principal", "rollover_for": "times", "rollover_times": 2,
        "investors": [{"person_id": str(ada.person_id), "share": "60"}, {"person_id": str(kwame.person_id), "share": "40"}]})
    bond = create_investment(actor=ada, entity=entity, data={
        "name": "Three-year bond (Dev)", "kind": "bond", "platform": "Dev Bank", "face_value": "1000.00", "amount": "960.00", "paid_from_id": str(account.id),
        "invested_on": str(today - datetime.timedelta(days=200)), "return_kind": "percent_year", "return_value": "9", "payout_frequency": "half_yearly",
        "maturity_on": str(today + datetime.timedelta(days=895)), "investors": [{"person_id": str(ada.person_id)}]})
    record(actor=ada, inv=bond, kind="payout", data={"amount": "45.00", "account_id": str(account.id),
                                                    "date": str(bond.first_payout_on)})


def _document(ada, family, title, category_code, text):
    existing = Document.objects.filter(family_group=family, title=title).first()
    if existing:
        return existing
    category = DocumentCategory.objects.filter(family_group=None, code=category_code).first()
    upload = SimpleUploadedFile(f"{category_code}.txt", text.encode(), content_type="text/plain")
    return upload_document(
        account=ada, family_group=family, upload=upload, title=title,
        owner_type=Document.OwnerType.FAMILY, description="Synthetic document.",
        category_id=category.id if category else None, classification=Document.Classification.FAMILY_SHARED,
    )
