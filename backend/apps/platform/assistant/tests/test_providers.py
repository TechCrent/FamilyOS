"""FamilyAI stage 1.7: AI providers and job routes. Keys stay in the settings file; only trusted providers may do a
job (every job handles family data); usage is kept per provider beside the family total."""

import datetime
from decimal import Decimal

import pytest

from apps.departments.documents.tests.test_documents import _member
from apps.platform.assistant import services as ai
from apps.platform.assistant.models import AIProvider, AIRoute, AssistantProviderUsage, AssistantUsage
from apps.platform.assistant.providers import Answer, get_provider
from apps.platform.assistant.providers.anthropic import AnthropicProvider
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError


@pytest.fixture
def admin(family_group):
    from apps.platform.identity.models import ConsoleOffice, Person, UserAccount

    steward = _member("ama", family_group)
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1980, 1, 1))
    account = UserAccount.objects.create_user(username="admin", password="x-Long-Passw0rd!", person=person,
                                              is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=account, steward=steward.person)
    return account


@pytest.mark.django_db
def test_the_screen_lists_providers_with_key_status_never_the_key(settings, family_group, admin):
    settings.ASSISTANT_PROVIDER = "anthropic"
    settings.ASSISTANT_API_KEY = "sk-ant-not-a-real-key"
    page = ai.console_settings(account=admin, family_group=family_group)
    anthropic = next(p for p in page["providers"] if p["code"] == "anthropic")
    assert anthropic["key"] == "key present" and anthropic["trusted"] is True
    assert "sk-ant" not in str(page)
    assert [j["job"] for j in page["jobs"]] == ["chat", "planning", "summaries", "voice", "memory", "phone"]
    assert [j["used_now"] for j in page["jobs"]] == [True, True, True, False, True, False]
    settings.ASSISTANT_API_KEY = ""
    page = ai.console_settings(account=admin, family_group=family_group)
    assert next(p for p in page["providers"] if p["code"] == "anthropic")["key"] == "no key"


@pytest.mark.django_db
def test_without_a_route_the_settings_file_decides_as_before(settings):
    settings.ASSISTANT_PROVIDER = "anthropic"
    settings.ASSISTANT_API_KEY = "k"
    settings.ASSISTANT_MODEL = ""
    p = get_provider()
    assert isinstance(p, AnthropicProvider) and p.model == "claude-opus-5-5"


@pytest.mark.django_db
def test_a_route_chooses_the_model_and_prices(settings, family_group, admin):
    settings.ASSISTANT_PROVIDER = "anthropic"
    settings.ASSISTANT_API_KEY = "k"
    ai.update_provider(account=admin, family_group=family_group, code="anthropic", price_in="0.10", price_out="0.50")
    ai.update_route(account=admin, family_group=family_group, job="chat", provider="anthropic", model="claude-haiku-5-5")
    p = get_provider("chat")
    assert p.model == "claude-haiku-5-5" and p.price_in == Decimal("0.10") and p.price_out == Decimal("0.50")
    assert get_provider("planning").model == "claude-opus-5-5"  # no route yet: as before


@pytest.mark.django_db
def test_only_trusted_providers_may_do_a_job(settings, family_group, admin):
    settings.ASSISTANT_PROVIDER = "anthropic"
    settings.ASSISTANT_API_KEY = "k"
    ai.console_settings(account=admin, family_group=family_group)
    AIProvider.objects.create(code="other", name="Other AI", trusted=False)
    with pytest.raises(ValidationPlatformError, match="isn't trusted"):
        ai.update_route(account=admin, family_group=family_group, job="chat", provider="other")
    with pytest.raises(ValidationPlatformError, match="fallback must also be trusted"):
        ai.update_route(account=admin, family_group=family_group, job="chat", provider="anthropic", fallback="other")
    with pytest.raises(ValidationPlatformError, match="different provider"):
        ai.update_route(account=admin, family_group=family_group, job="chat", provider="anthropic", fallback="anthropic")
    with pytest.raises(ValidationPlatformError, match="Unknown job"):
        ai.update_route(account=admin, family_group=family_group, job="spy", provider="anthropic")
    with pytest.raises(ValidationPlatformError, match="isn't a model name"):
        ai.update_route(account=admin, family_group=family_group, job="chat", provider="anthropic", model="a b; drop")
    ai.update_route(account=admin, family_group=family_group, job="chat", provider="anthropic")
    with pytest.raises(ValidationPlatformError, match="used by a job"):
        ai.update_provider(account=admin, family_group=family_group, code="anthropic", trusted=False)


@pytest.mark.django_db
def test_a_routed_provider_that_is_off_or_untrusted_answers_nothing(settings, family_group, admin):
    settings.ASSISTANT_PROVIDER = "anthropic"
    settings.ASSISTANT_API_KEY = "k"
    ai.update_route(account=admin, family_group=family_group, job="chat", provider="anthropic")
    ai.update_provider(account=admin, family_group=family_group, code="anthropic", enabled=False)
    assert get_provider().ready() == (False, "the chosen AI provider is turned off")
    AIProvider.objects.filter(code="anthropic").update(enabled=True, trusted=False)  # e.g. changed outside the screen
    assert get_provider().ready() == (False, "the chosen AI provider isn't trusted with family data")


@pytest.mark.django_db
def test_only_the_console_changes_providers_and_routes(settings, family_group, admin):
    ama = _member("kofi", family_group)
    with pytest.raises(PermissionDeniedError):
        ai.update_provider(account=ama, family_group=family_group, code="anthropic", trusted=True)
    with pytest.raises(PermissionDeniedError):
        ai.update_route(account=ama, family_group=family_group, job="chat", provider="anthropic")
    with pytest.raises(ValidationPlatformError, match="between"):
        ai.update_provider(account=admin, family_group=family_group, code="anthropic", price_in="-1")


@pytest.mark.django_db
def test_usage_is_kept_per_provider_beside_the_family_total(settings, family_group, monkeypatch):
    from apps.platform.assistant.providers.test import TestProvider

    settings.ASSISTANT_PROVIDER = "test"
    TestProvider.script = []
    ama = _member("ama", family_group)
    s = ai.family_setting(family_group)
    s.enabled = True
    s.save()
    ai.set_personal(account=ama, family_group=family_group, enabled=True)

    def costly(self, **kw):
        return Answer(parts=[{"kind": "guess", "text": "Hello.", "sources": []}], units_in=1000, units_out=100,
                      cost_usd=Decimal("0.0060"))

    monkeypatch.setattr(TestProvider, "answer", costly)
    ai.ask(account=ama, family_group=family_group, question="hello")
    ai.ask(account=ama, family_group=family_group, question="hello again")
    total = AssistantUsage.objects.get(family_group=family_group)
    each = AssistantProviderUsage.objects.get(family_group=family_group, provider="test")
    assert total.questions == each.questions == 2
    assert total.cost_usd == each.cost_usd == Decimal("0.0120")
    assert each.units_in == 2000 and each.units_out == 200


@pytest.mark.django_db
def test_changing_providers_over_the_api_needs_the_owners_step_up(settings, family_group, admin):
    from rest_framework.test import APIClient

    c = APIClient()
    c.force_authenticate(admin)
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    r = c.put("/api/v1/assistant/jobs/chat/", {"provider": "anthropic"}, format="json")
    assert r.status_code in (401, 403)
    assert not AIRoute.objects.exists()
