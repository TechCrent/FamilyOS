"""The development family spans five generations and each tab has a row Ada can see."""

import datetime

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.platform.common.devdata.seed import seed_all


def _wipe():
    """Run the wipe inside the test's transaction. Postgres won't TRUNCATE a table whose deferred checks from this
    same transaction are still pending ("pending trigger events", CI), so settle them first. A real wipe
    runs on its own and never meets this."""
    from django.db import connection

    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
    call_command("wipe_database", "--yes")


@pytest.mark.django_db
def test_wipe_refuses_without_debug(settings):
    settings.DEBUG = False
    with pytest.raises(CommandError, match="DJANGO_DEBUG"):
        call_command("wipe_database", "--yes")


@pytest.mark.django_db
def test_staff_password_is_restored_unchanged():
    import datetime

    from apps.platform.common.devdata.staff_accounts import restore_admin_account, snapshot_admin_account
    from apps.platform.identity.models import Person, UserAccount

    admin_person = Person.objects.create(legal_name="Admin Keeper", date_of_birth=datetime.date(1980, 1, 1))
    admin = UserAccount.objects.create_user(
        username="admin", password="FixedPassword!1", person=admin_person,
        is_staff=True, is_console_holder=True,
    )
    other_person = Person.objects.create(legal_name="Ada Appiah (Dev)", date_of_birth=datetime.date(1990, 4, 12))
    other = UserAccount.objects.create_user(
        username="ada", password="OtherPassword!1", person=other_person, is_staff=True,
    )
    digest = admin.password
    saved = snapshot_admin_account()
    other.delete()
    other_person.delete()
    admin.delete()
    admin_person.delete()

    restore_admin_account(saved)
    restored = UserAccount.objects.get(username="admin")
    assert restored.password == digest
    assert restored.check_password("FixedPassword!1")
    assert restored.is_console_holder is True
    assert not UserAccount.objects.filter(username="ada").exists()


@pytest.mark.django_db
def test_wipe_keeps_the_admins_approved_devices_only(settings, tmp_path):
    """After a wipe the owner's own approved browser must still sign in to the console."""
    from apps.platform.authn.models import RegisteredDevice
    from apps.platform.identity.models import Person, UserAccount

    settings.DEBUG = True
    settings.MEDIA_ROOT = tmp_path
    person = Person.objects.create(legal_name="Admin Keeper", date_of_birth=datetime.date(1980, 1, 1))
    admin = UserAccount.objects.create_user(username="admin", password="FixedPassword!1", person=person,
                                            is_staff=True, is_console_holder=True)
    kept = RegisteredDevice.objects.create(account=admin, device_label="Owner PC", device_fingerprint_hash="h-owner",
                                           platform="web", status=RegisteredDevice.Status.PENDING)
    kept.mark_authorised(method="first_device")
    RegisteredDevice.objects.create(account=admin, device_label="Unknown PC", device_fingerprint_hash="h-pending",
                                    status=RegisteredDevice.Status.PENDING)

    _wipe()

    devices = RegisteredDevice.objects.filter(account__username="admin")
    assert [(d.device_fingerprint_hash, d.status) for d in devices] == [("h-owner", RegisteredDevice.Status.AUTHORISED)]
    assert devices[0].device_label == "Owner PC" and devices[0].authorised_at is not None


@pytest.mark.django_db
def test_wipe_leaves_the_family_empty_but_there_for_the_console(settings, tmp_path):
    """No people or records survive, but the family itself does, or the console could never add anyone."""
    from apps.departments.families.models import FamilyGroup, FamilyMembership
    from apps.platform.identity.models import Person

    settings.DEBUG = True
    settings.MEDIA_ROOT = tmp_path
    seed_all()

    _wipe()

    families = list(FamilyGroup.objects.all())
    assert [(f.name, f.description) for f in families] == [("Sample Family", "")]
    assert FamilyMembership.objects.count() == 0
    assert list(Person.objects.values_list("preferred_name", flat=True)) == ["Admin"]


@pytest.mark.django_db
def test_wipe_refuses_without_yes(settings):
    settings.DEBUG = True
    with pytest.raises(CommandError, match="--yes"):
        call_command("wipe_database")


@pytest.mark.django_db
def test_seed_fills_five_generations_and_each_tab(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    world = seed_all()
    family, ada, kwame = world.family, world.ada, world.kwame

    from apps.departments.families.models import FamilyMembership
    from apps.departments.families.services import directory, generations, visible_life_events
    from apps.platform.identity.models import Person

    gens = generations(family)
    assert {1, 2, 3, 4, 5} <= set(gens.values())
    assert gens[world.people["ada"].id] == 5
    assert not FamilyMembership.objects.filter(person__legal_name="Elsie Quartey (Dev)").exists()
    assert not Person.objects.filter(legal_name="Elsie Quartey (Dev)").exists()
    assert directory(ada, family, {})
    assert visible_life_events(ada, family).exists()

    from apps.departments.social.services import visible_relationships
    from apps.departments.contacts.services import visible_contact_records

    assert visible_relationships(account=ada, family_group=family)
    assert visible_contact_records(account=ada, family_group=family)

    from apps.departments.properties.services import visible_properties
    from apps.departments.businesses.services import visible_businesses
    from apps.departments.finance.services import visible_entities
    from apps.departments.documents.services import visible_documents
    from apps.departments.directory.models import ApplicationListing, ServiceProvider
    from apps.departments.directory.services import Ctx as DirectoryCtx
    from apps.departments.directory.services import can_see

    assert visible_properties(account=ada, family_group=family)
    assert visible_businesses(account=ada, family_group=family)
    assert visible_entities(account=ada, family_group=family)
    assert visible_documents(account=ada, family_group=family)
    directory = DirectoryCtx(ada, family)
    assert any(can_see(directory, row) for row in ApplicationListing.objects.filter(family_group=family))
    assert any(can_see(directory, row) for row in ServiceProvider.objects.filter(family_group=family))

    from apps.departments.households.services import my_households
    from apps.departments.welfare.services import visible_cases
    from apps.departments.education.services import view_of, visible_enrolments

    assert my_households(account=ada, family_group=family)
    assert visible_cases(account=ada, family_group=family)
    education = view_of(account=ada, person=ada.person, family_group=family)
    assert visible_enrolments(view=education, person=ada.person, family_group=family)
    cousin = view_of(account=ada, person=world.people["abena_jnr"], family_group=family)
    assert visible_enrolments(view=cousin, person=world.people["abena_jnr"], family_group=family)

    from apps.departments.tasks.services import visible_tasks
    from apps.departments.calendars.services import list_events
    from apps.departments.messaging.services import my_conversations
    from apps.platform.approvals.services import open_queue_for
    from apps.platform.notifications.models import Notification

    assert visible_tasks(account=ada, family_group=family)
    start = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=60)
    assert list_events(account=ada, family_group=family, start=start, end=start + datetime.timedelta(days=120))
    assert my_conversations(account=ada, family_group=family)
    assert open_queue_for(account=ada, family_group=family).exists()
    assert Notification.objects.filter(recipient=ada).exists()

    from apps.departments.governance.models import GovernanceBody
    from apps.departments.governance.services import Ctx as GovCtx
    from apps.departments.governance.services import can_see_body

    gov = GovCtx(ada, family)
    assert any(can_see_body(gov, body) for body in GovernanceBody.objects.filter(family_group=family))

    from apps.platform.authn.models import AuthSession, RegisteredDevice
    from apps.departments.vault.models import Secret

    assert RegisteredDevice.objects.filter(account=ada, status=RegisteredDevice.Status.AUTHORISED).exists()
    assert AuthSession.objects.filter(account=ada, is_active=False).exists()
    assert not AuthSession.objects.filter(account=ada, is_active=True).exists()
    assert not Secret.objects.filter(vault__owner=ada).exists()

    from apps.platform.activity.services import authorised_feed
    from apps.platform.search.services import search
    from apps.departments.analytics.models import ReportDefinition

    feed = list(authorised_feed(account=ada, family_group=family))
    assert len({event.department for event in feed}) >= 2
    assert search(account=ada, family_group=family, query="Ada")
    assert ReportDefinition.objects.filter(owner=ada, family_group=family).exists()

    from apps.departments.ops.models import InfrastructureComponent
    from apps.departments.ops.services import is_technical_operator
    from apps.platform.identity.models import ConsoleOffice

    from apps.departments.families.models import FamilyMembership

    # ADR 0003: the console account is never a family member; it manages the
    # family through the console office, held by ada as steward.
    from apps.platform.authz.services import has_active_membership

    assert not FamilyMembership.objects.filter(person=world.console.person).exists()
    assert has_active_membership(person=world.console.person, family_group=family)
    assert ConsoleOffice.objects.get(holder=world.console).steward_id == ada.person_id
    assert world.console.username == "admin"
    assert world.console.check_password("AdminAcc-001")
    assert is_technical_operator(world.console)
    assert not is_technical_operator(ada)
    assert not is_technical_operator(kwame)
    assert not ConsoleOffice.objects.exclude(holder__username="admin").exists()
    assert InfrastructureComponent.objects.filter(key="dev-postgres").exists()
    assert kwame.username == "kwame"


@pytest.mark.django_db
def test_tree_names_show_family_and_married_in_surnames(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    from apps.platform.common.devdata.cast import PARENTS, PEOPLE, SPOUSES

    world = seed_all()
    born_family = {"kojo"} | {child for parent, child in PARENTS if parent in {"kojo", "yaw", "kofi", "kwabena", "ebo", "kwesi", "kojo_uncle"}}
    married_in = {b for a, b, *_ in SPOUSES if a in born_family} - born_family
    for key, *_ in PEOPLE:
        name = world.people[key].display_name
        assert len(name.split()) >= 2, f"{key} has no surname: {name}"
        if key in born_family:
            assert "Appiah" in name, f"{key} was born an Appiah: {name}"
    assert married_in == {"efua", "akosua", "joseph", "nana", "ama_g2", "comfort", "aba", "kwadwo", "serwaa", "esi", "adwoa", "kofi_darko", "nii"}
    for key in married_in:
        assert "Family" not in world.people[key].display_name, f"{key} married in and keeps their own surname"


@pytest.mark.django_db
def test_reseed_updates_people_from_an_older_cast(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    from apps.departments.families.models import FamilyLifeEvent
    from apps.platform.identity.models import Person

    world = seed_all()
    old = world.people["kwame_asante"]
    Person.objects.filter(pk=old.pk).update(legal_name="Kwame Asante (Dev)", preferred_name="Kwame")
    Person.objects.filter(pk=world.people["ada"].pk).update(preferred_name="Ada")
    FamilyLifeEvent.objects.filter(person=old, event_type="birth").update(title="Birth of Kwame")

    world = seed_all()
    person = world.people["kwame_asante"]
    assert person.pk == old.pk
    assert person.legal_name == "Kwame Ofori (Dev)"
    assert person.display_name == "Kwame Ofori"
    assert world.people["ada"].display_name == "Ada Appiah"
    assert not Person.objects.filter(legal_name="Kwame Asante (Dev)").exists()
    assert Person.objects.filter(legal_name="Kwame Ofori (Dev)").count() == 1
    births = FamilyLifeEvent.objects.filter(person=person, event_type="birth")
    assert [b.title for b in births] == ["Birth of Kwame Ofori"]


@pytest.mark.django_db
def test_the_dev_family_has_stories_and_archive_items_once():
    from apps.departments.families.models import ArchiveItem, HistoricalAccount

    seed_all()
    before = HistoricalAccount.objects.count(), ArchiveItem.objects.count()
    seed_all()
    assert min(before) >= 3 and (HistoricalAccount.objects.count(), ArchiveItem.objects.count()) == before
