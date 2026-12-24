"""Create the one console holder. The password is printed once."""

import datetime

from django.core.management.base import BaseCommand, CommandError

from apps.platform.authn.services import easy_password
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount


class Command(BaseCommand):
    help = "Create the one console holder and print their password once."

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("--legal-name", required=True)
        parser.add_argument("--date-of-birth", required=True, help="YYYY-MM-DD")
        parser.add_argument(
            "--steward",
            default="",
            help="Username of the family account of the person who holds the office.",
        )

    def handle(self, *args, **options):
        if UserAccount.objects.filter(is_console_holder=True).exists() or ConsoleOffice.objects.exists():
            raise CommandError("A console holder already exists.")
        try:
            born = datetime.date.fromisoformat(options["date_of_birth"])
        except ValueError as exc:
            raise CommandError("Date of birth must be YYYY-MM-DD.") from exc
        steward = None
        if options.get("steward"):
            steward_account = UserAccount.objects.filter(username__iexact=options["steward"]).first()
            if steward_account is None:
                raise CommandError(f"No account named {options['steward']}.")
            steward = steward_account.person
        password = easy_password()
        person = Person.objects.create(legal_name=options["legal_name"], date_of_birth=born)
        account = UserAccount.objects.create_user(
            username=options["username"],
            password=password,
            person=person,
            is_staff=True,
            is_console_holder=True,
        )
        ConsoleOffice.objects.create(holder=account, steward=steward)
        self.stdout.write(
            self.style.SUCCESS(
                f"Console holder {account.username} created. Password (shown once): {password}"
            )
        )
