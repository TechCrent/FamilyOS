from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = ("Run one evaluation suite (family, phone_actions or use_apps) with a provider and model, as one family "
            "member, and save three scores per case (never the questions or answers). Costs money with a real "
            "provider. Phone cards are confirmed only to check the phone would get a step; nothing reaches a phone.")

    def add_arguments(self, parser):
        parser.add_argument("suite", choices=["family", "phone_actions", "use_apps"])
        parser.add_argument("--as", dest="username", required=True, help="Whose view of the family to ask with.")
        parser.add_argument("--provider", default="anthropic")
        parser.add_argument("--model", default="")
        parser.add_argument("--split", default="", choices=["", "dev", "holdout"])
        parser.add_argument("--only", default="", help="Case ids, e.g. PA01,UA03.")

    def handle(self, *, suite, username, provider, model, split, only, **_):
        from apps.departments.families.models import FamilyMembership
        from apps.platform.assistant import evals, services
        from apps.platform.assistant.models import AIProvider
        from apps.platform.assistant.providers import build
        from apps.platform.identity.models import UserAccount

        account = UserAccount.objects.filter(username=username).first()
        membership = account and FamilyMembership.objects.filter(
            person=account.person, status=FamilyMembership.MembershipStatus.ACTIVE).select_related("family_group").first()
        if not membership:
            raise CommandError("No active family member has that username.")
        services._ensure_providers()
        row = AIProvider.objects.filter(code=provider).first()
        if row is None or not row.trusted or not row.enabled:
            raise CommandError("Unknown provider, or not trusted with family data, or turned off.")
        chosen = build(row, model)
        ready, why = chosen.ready()
        if not ready:
            raise CommandError(f"{row.name} can't be used yet: it {why}.")
        run = evals.run_suite(suite, account=account, family_group=membership.family_group, provider=chosen,
                              only={i.strip() for i in only.split(",") if i.strip()} or None, split=split)
        for t in run.results:
            s = t["scores"]
            self.stdout.write(f"{t['instruction_variant']:8} {t['split']:7} R:{s['reasoning']:4} E:{s['execution']:4} "
                              f"O:{s['outcome']:4} {t['failure_category'] or '-':16} ${t['cost_usd']} {t['latency_ms']}ms")
        self.stdout.write(f"\n{run.passed} of {run.asked} had no failing score, {run.seconds}s, ${run.cost_usd}.")
