from django.db import migrations
from django.utils import timezone


def already_using_it(apps, schema_editor):
    """Anyone who has signed in before isn't shown the first sign-in screen; their settings have it."""
    used = apps.get_model("authn", "AuthSession").objects.values("account_id")
    apps.get_model("identity", "UserAccount").objects.filter(id__in=used, details_confirmed_at__isnull=True).update(
        details_confirmed_at=timezone.now())


class Migration(migrations.Migration):

    dependencies = [("authn", "0011_link_secret"), ("identity", "0008_username_change_and_details")]

    operations = [migrations.RunPython(already_using_it, migrations.RunPython.noop)]
