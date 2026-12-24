"""Stop: no more lookups, nothing kept, what was already spent still counted."""

from decimal import Decimal

import httpx2
import pytest

from apps.departments.documents.tests.test_documents import _member
from apps.platform.assistant import pending, progress
from apps.platform.assistant import services as ai
from apps.platform.assistant.models import AssistantConversation, AssistantUsage, PendingAction
from apps.platform.assistant.providers.catalog import SERVICES
from apps.platform.assistant.providers.compatible import CompatibleProvider
from apps.platform.assistant.providers.test import TestProvider

from .test_more_providers import GOOD, Fake, _tool

ASKED = "question-0001"


@pytest.fixture
def ama(settings, family_group):
    settings.ASSISTANT_PROVIDER = "test"
    TestProvider.script, TestProvider.scripts, TestProvider.during = [], [], None
    account = _member("ama", family_group)
    s = ai.family_setting(family_group)
    s.enabled = True
    s.save()
    ai.set_personal(account=account, family_group=family_group, enabled=True)
    pending.set_actions(account=account, family_group=family_group, enabled=True)
    yield account
    TestProvider.script, TestProvider.during = [], None
    progress.cache.clear()


@pytest.mark.django_db
def test_a_stopped_question_keeps_nothing_but_its_cost(ama, family_group):
    TestProvider.script = [("set_timer", {"minutes": 3})]
    TestProvider.during = lambda: progress.stop(ama, ASKED)
    assert ai.ask(account=ama, family_group=family_group, question="timer please, three", phone=True,
                  progress_id=ASKED) == {"stopped": True}
    assert not AssistantConversation.objects.exists() and not PendingAction.objects.exists()
    assert AssistantUsage.objects.get(family_group=family_group).cost_usd == Decimal("0.0100")
    TestProvider.during = None
    assert ai.ask(account=ama, family_group=family_group, question="timer please, three", phone=True,
                  progress_id="question-0002")["messages"]


@pytest.mark.django_db
def test_only_the_person_who_asked_can_stop_it(ama, family_group):
    progress.stop(_member("kofi", family_group), ASKED)
    assert not progress.stopped(ama, ASKED)


@pytest.mark.django_db
def test_stopping_ends_the_lookups_at_the_provider(ama, family_group):
    from types import SimpleNamespace

    from pydantic_ai.models import override_allow_model_requests

    from apps.platform.assistant.providers import Limits

    looked = []

    def look(ctx) -> str:
        """Look."""
        looked.append(1)
        progress.stop(ama, ASKED)
        return "found"

    def working(_):
        if progress.stopped(ama, ASKED):
            raise progress.Stopped

    fake = Fake(_tool("look", {}), _tool("look", {}, "t2"), _tool("final_answer", GOOD, "t3"))
    p = CompatibleProvider(SERVICES["mistral"], api_key="k", model="m", price_in="1", price_out="2",
                           transport=httpx2.MockTransport(fake))
    with override_allow_model_requests(True):
        a = p.answer(instructions="x", question="y", sources=[], history=[], tools=[look],
                     limits=Limits(max_units_out=100, max_cost_usd=Decimal("1")),
                     deps=SimpleNamespace(progress=working, refs=[]))
    assert len(looked) == 1 and len(fake.requests) == 2
    assert a.units_in == 2000  # both calls made are still counted
