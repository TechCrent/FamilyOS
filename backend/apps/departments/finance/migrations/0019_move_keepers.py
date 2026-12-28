"""Each account gets its own keeper. A fund's keeper becomes the keeper
of all its accounts and one of its managers; its second keeper keeps view access. Both are told, in the app only. Nothing
in the ledger is touched."""

from django.db import migrations
from django.utils import timezone

WHY_MANAGER = "Was the fund's keeper before each account had its own"
WHY_VIEWER = "Was the fund's second keeper before each account had its own"


def move_keepers(apps, schema_editor):
    Entity = apps.get_model("finance", "FinancialEntity")
    Account = apps.get_model("finance", "FinancialAccount")
    Grant = apps.get_model("finance", "FinancialAccessGrant")
    Notification = apps.get_model("notifications", "Notification")

    def give(entity, account_id, level, why):
        grant, made = Grant.objects.get_or_create(entity=entity, account_id=account_id, access_level=level, defaults={"reason": why})
        if not made and (grant.is_archived or grant.expires_at):
            # Ended or due to end, but being the keeper gave the same access with no end.
            grant.is_archived, grant.archived_at, grant.archive_reason, grant.expires_at, grant.reason = False, None, "", None, why
            grant.save()

    def tell(entity, account, title, body):
        if account.is_active:
            Notification.objects.create(family_group_id=entity.family_group_id, recipient_id=account.pk, department="D07", title=title[:255], body=body,
                                        locked_preview="Finance update", status="delivered", delivered_at=timezone.now(), channels=["in_app"],
                                        source_object_type="FinancialEntity", source_object_id=str(entity.pk))

    for e in Entity.objects.exclude(entity_type="person").exclude(keeper=None, second_keeper=None).select_related("keeper", "second_keeper"):
        if e.keeper_id:
            Account.objects.filter(entity=e).update(keeper_id=e.keeper_id)
            give(e, e.keeper_id, "manage", WHY_MANAGER)
            tell(e, e.keeper, f"You now keep each account in {e.name}", "Each account has its own keeper now. You can hand one over to whoever holds that money.")
        if e.second_keeper_id:
            tell(e, e.second_keeper, f"{e.name} has no second keeper now", "Each account has one keeper. You can still see the fund.")
        if e.second_keeper_id and not Grant.objects.filter(entity=e, account_id=e.second_keeper_id, is_archived=False, expires_at=None,
                                                           access_level__in=["view", "manage", "approve"]).exists():
            give(e, e.second_keeper_id, "view", WHY_VIEWER)


class Migration(migrations.Migration):

    dependencies = [
        ("finance", "0018_account_keepers"),
        ("notifications", "0013_notice_kinds"),
    ]

    operations = [migrations.RunPython(move_keepers, migrations.RunPython.noop)]
