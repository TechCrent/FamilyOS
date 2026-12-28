import contextlib
import os
import time
from decimal import Decimal
from types import SimpleNamespace

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

# A rough size of one question with its tool results, to say what a run may cost before it starts.
TOKENS_IN, TOKENS_OUT = 7000, 800


@contextlib.contextmanager
def _same_connection():
    """A real question's lookups run on another thread, inside an event loop, and Django gives each of those its own
    database connection. That one can't see the made-up family, which is never saved, and every answer would be "nothing
    found". For this command only, everything shares the connection the family is on."""
    from django.db import connections
    from pydantic_ai._utils import disable_threads

    conn, own = connections["default"], connections._connections
    conn.inc_thread_sharing()
    connections._connections = SimpleNamespace(default=conn)
    conn.close = lambda: None  # the check for an emergency pause closes "its" connection when it is done
    before = os.environ.get("DJANGO_ALLOW_ASYNC_UNSAFE")
    os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "1"
    try:
        with disable_threads():
            yield
    finally:
        connections._connections = own
        del conn.close
        conn.dec_thread_sharing()
        if before is None:
            del os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"]
        else:
            os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = before


class _Done(Exception):
    """Rolls back everything the run made: the made-up family never stays in the database."""


class Command(BaseCommand):
    help = ("Score the 60-question bank on a made-up family. Without --live no AI is used: it checks that the tools "
            "return the complete, right facts (free). With --live the questions go to a real provider, which costs "
            "money: the estimate is printed first, and the run stops at --budget. Everything made is rolled back.")

    def add_arguments(self, parser):
        parser.add_argument("--only", default="", help="Question numbers, e.g. 1,5,12.")
        parser.add_argument("--live", action="store_true", help="Ask a real provider (costs money).")
        parser.add_argument("--provider", default="anthropic")
        parser.add_argument("--model", default="")
        parser.add_argument("--budget", type=Decimal, default=None, help="USD: stop asking once this much is spent.")
        parser.add_argument("--yes", action="store_true", help="Go ahead after the estimate without asking.")

    def handle(self, *, only, live, provider, model, budget, yes, **_):
        from apps.platform.assistant import question_bank as bank

        try:
            numbers = {int(n) for n in only.split(",") if n.strip()}
        except ValueError:
            raise CommandError("--only takes question numbers, e.g. 1,5,12.")
        chosen = [c for c in bank.CASES if not numbers or c.id in numbers]
        chosen_provider = self._provider(provider, model, chosen, budget, yes) if live else None
        try:
            with transaction.atomic():
                self._run(chosen, chosen_provider, budget)
                raise _Done
        except _Done:
            pass

    def _provider(self, code, model, chosen, budget, yes):
        from apps.platform.assistant import services
        from apps.platform.assistant.models import AIProvider
        from apps.platform.assistant.providers import build

        if budget is None or budget <= 0:
            raise CommandError("--live needs --budget in USD, e.g. --budget 0.50.")
        services._ensure_providers()
        row = AIProvider.objects.filter(code=code).first()
        if row is None:
            raise CommandError("Unknown provider.")
        if not row.trusted or not row.enabled:  # the questions are about (made-up) family records
            raise CommandError(f"{row.name} isn't trusted or is turned off. Change it in the console first.")
        built = build(row, model)
        ready, why = built.ready()
        if not ready:
            raise CommandError(f"{row.name} can't be used yet: it {why}.")
        price_in, price_out = row.price_in_per_million, row.price_out_per_million
        guess = (len(chosen) * (TOKENS_IN * (price_in or 0) + TOKENS_OUT * (price_out or 0)) / 1_000_000) if (
            price_in is not None and price_out is not None) else None
        said = f"about ${guess:.2f}" if guess is not None else "unknown (no price set for this provider)"
        self.stdout.write(f"{len(chosen)} questions to {row.name} {model or ''}: estimated cost {said}; "
                          f"it will stop at ${budget}.")
        if not yes:
            if input("Go ahead? (y/N) ").strip().lower() != "y":
                raise CommandError("Stopped before asking anything.")
        return built

    def _run(self, chosen, provider, budget):
        from apps.platform.assistant import question_bank as bank
        from apps.platform.assistant import services
        from apps.platform.assistant.models import AssistantUsage
        from apps.departments.families.models import FamilyGroup

        family = FamilyGroup.objects.create(slug="question-bank", name="Question bank family")
        world = bank.build_world(family)
        if not provider:
            results = bank.run_tools(world, {c.id for c in chosen})
            self.stdout.write(bank.summary(results))
            return
        from apps.platform.assistant.providers import trying

        services.family_setting(family)
        from apps.platform.assistant.models import FamilyAssistantSetting

        FamilyAssistantSetting.objects.filter(family_group=family).update(monthly_cap_usd=budget * 2 + 1)

        def spent() -> Decimal:
            row = AssistantUsage.objects.filter(family_group=family, month=services._month()).first()
            return row.cost_usd if row else Decimal("0")

        passed = 0
        with trying(provider), _same_connection():
            for case in chosen:
                if spent() >= budget:
                    self.stdout.write(f"\nStopped at the ${budget} limit after {spent()} spent.")
                    break
                began, why, message = time.monotonic(), "", None
                try:
                    message = services.ask(account=world.accounts[case.who], family_group=family,
                                           question=case.text)["messages"][-1]
                    ok, why = bank.answer_passed(case, message, world)
                except Exception as exc:  # one failure is a result, not the end of the run
                    ok, why = False, f"{type(exc).__name__}: {exc}"
                passed += ok
                self.stdout.write(f"{case.id}. {case.text}  [{'ok ' if ok else 'LOOK'} {time.monotonic() - began:.1f}s] {why}")
                if message:
                    for p in message["parts"]:
                        self.stdout.write(f"   - {p['kind']}: {p['text'][:240]}")
        self.stdout.write(f"\n{passed} passed of {len(chosen)}; ${spent()} spent. Read the answers: only a person "
                          "can say if the words are right.")
