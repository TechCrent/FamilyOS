"""Load the permission catalogue, so every code can be put in a role from the console."""

from django.db import migrations


def load(apps, schema_editor):
    from apps.platform.authz.catalogue import CATALOGUE, SENSITIVE_CODES

    Permission = apps.get_model("authz", "Permission")
    for code, name, department in CATALOGUE:
        # Existing rows keep their names; a sensitive flag is only ever added, never cleared.
        perm, _ = Permission.objects.get_or_create(code=code, defaults={"name": name, "department": department,
                                                                        "is_sensitive": code in SENSITIVE_CODES})
        if code in SENSITIVE_CODES and not perm.is_sensitive:
            perm.is_sensitive = True
            perm.save(update_fields=["is_sensitive"])


class Migration(migrations.Migration):
    dependencies = [("authz", "0007_private_access_shared_all")]
    operations = [migrations.RunPython(load, migrations.RunPython.noop)]
