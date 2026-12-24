from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = ("Ask the 19-question set with a provider and model, as one family member, and save how it did (not the "
            "answers) for the console's Assistant page. Costs money: about $0.30 on Opus prices. Moves no job.")

    def add_arguments(self, parser):
        parser.add_argument("--as", dest="username", required=True, help="Whose view of the family to ask with.")
        parser.add_argument("--provider", default="anthropic")
        parser.add_argument("--model", default="")
        parser.add_argument("--only", default="", help="Question numbers, e.g. 1,5,12.")

    def handle(self, *, username, provider, model, only, **_):
        from apps.departments.families.models import FamilyMembership
        from apps.platform.assistant import question_set, services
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
        if row is None:
            raise CommandError("Unknown provider.")
        if not row.trusted or not row.enabled:  # the questions are about the family's records
            raise CommandError(f"{row.name} isn't trusted with family data, or is turned off. Change it in the console first.")
        chosen = build(row, model)
        ready, why = chosen.ready()
        if not ready:
            raise CommandError(f"{row.name} can't be used yet: it {why}.")
        try:
            numbers = {int(n) for n in only.split(",") if n.strip()}
        except ValueError:
            raise CommandError("--only takes question numbers, e.g. 1,5,12.")

        def show(q, r, message, error):
            mark = "ok " if r["passed"] else "LOOK"
            self.stdout.write(f"\n{r['number']}. {q.text}  [{mark} {r['seconds']}s ${r['cost_usd']}]")
            if error:
                self.stdout.write(f"   {error}")
            elif message:
                self.stdout.write(f"   checked: {', '.join(message.get('checked') or []) or 'nothing'}")
                for p in message["parts"]:
                    self.stdout.write(f"   - {p['kind']}: {p['text'][:300]}")

        done = question_set.run(account=account, family_group=membership.family_group, provider=chosen,
                                numbers=numbers, on_answer=show)
        self.stdout.write(f"\n{done.passed} of {done.asked} passed the automatic check, {done.seconds}s, "
                          f"${done.cost_usd}. Read the answers above: only a person can say if the words are right.")
