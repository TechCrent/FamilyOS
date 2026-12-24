"""Server-only recovery for the console account.

For when the console's password (and perhaps its authenticator phone) is lost and nobody can sign in to
administer the family. It can only be run by someone with access to the server itself. It:

- sets a new password, printed once, that must be changed at the next sign-in;
- signs the console out everywhere;
- with --reset-authenticator, removes the console's authenticator and recovery codes so a new phone can be
  set up (two-step sign-in must then be turned on again);
- records what happened in the family log and tells the steward, so it can't be done quietly.
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.platform.audit.services import record_audit
from apps.platform.authn.models import AuthenticationEvent, AuthSession, MfaRecoveryCode, TotpAuthenticator
from apps.platform.authn.services import easy_password
from apps.platform.identity.models import ConsoleOffice, UserAccount


class Command(BaseCommand):
    help = "Recover the console account from the server: new password (shown once), every session ended."

    def add_arguments(self, parser):
        parser.add_argument("--confirm", required=True, metavar="USERNAME",
                            help="Type the console account's username to confirm.")
        parser.add_argument("--reset-authenticator", action="store_true",
                            help="Also remove the authenticator, for a lost phone. Set up a new one straight after.")
        parser.add_argument("--reason", required=True, help="Why this was needed; kept in the family log.")

    def handle(self, *args, **options):
        holder = UserAccount.objects.filter(is_console_holder=True).first()
        if holder is None:
            raise CommandError("There is no console account. Use create_console_holder.")
        if (options["confirm"] or "").strip().lower() != holder.username.lower():
            raise CommandError("That isn't the console account's username. Nothing was changed.")
        reason = (options["reason"] or "").strip()
        if len(reason) < 5:
            raise CommandError("Give a reason (at least a few words).")
        password = easy_password()
        with transaction.atomic():
            holder.set_password(password)
            holder.must_change_password = True
            holder.is_active = True
            holder.save()
            ended = AuthSession.objects.filter(account=holder, is_active=True).count()
            for session in AuthSession.objects.filter(account=holder, is_active=True):
                session.revoke()
            reset_mfa = bool(options["reset_authenticator"])
            if reset_mfa:
                TotpAuthenticator.objects.filter(account=holder).delete()
                MfaRecoveryCode.objects.filter(account=holder).delete()
            AuthenticationEvent.objects.create(account=holder, event_type="console_break_glass", success=True,
                                               details={"reason": reason, "authenticator_reset": reset_mfa,
                                                        "sessions_ended": ended})
            office = ConsoleOffice.objects.select_related("steward").first()
            for family in _families(holder):
                record_audit(department="D13", action="console.break_glass", family_group=family, actor=None,
                             summary=("The console account was recovered from the server"
                                      + (" and its authenticator removed" if reset_mfa else "") + f": {reason}"),
                             object_type="UserAccount", object_id=str(holder.id),
                             metadata={"at": timezone.now().isoformat()})
            steward = getattr(getattr(office, "steward", None), "account", None) if office else None
            if steward is not None and steward.is_active:
                from apps.platform.notifications.services import create_notification

                create_notification(recipient=steward, department="D13", tag="security", priority="high",
                                    title="The console account was recovered from the server",
                                    body=f"Its password was replaced and every console session ended. Reason given: {reason}",
                                    locked_preview="Security update", source_object_type="UserAccount",
                                    source_object_id=str(holder.id))
        self.stdout.write(self.style.SUCCESS(
            f"Console account {holder.username} recovered. {ended} session(s) ended."
            + (" Authenticator removed: set up a new one straight after signing in." if reset_mfa else "")
            + f"\nNew password (shown once, change it at sign-in): {password}"))


def _families(holder):
    from apps.departments.families.models import FamilyGroup

    return list(FamilyGroup.objects.all()[:50])
