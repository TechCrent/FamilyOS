"""Phone notices are on by default, also for accounts made before this update.

Only for people who never chose: the untouched settings of those accounts still carry the old "sms" key, which goes as soon
as someone changes a channel. Whoever switched phone notices off keeps them off."""

from django.db import migrations


def turn_on(apps, schema_editor):
    Preference = apps.get_model("notifications", "NotificationPreference")
    for prefs in Preference.objects.iterator():
        chosen = prefs.channels_enabled or {}
        if ("sms" in chosen or "push" not in chosen) and not chosen.get("push"):
            Preference.objects.filter(pk=prefs.pk).update(channels_enabled={"in_app": True, **chosen, "push": True})


class Migration(migrations.Migration):
    dependencies = [("notifications", "0014_browser_notices")]
    operations = [migrations.RunPython(turn_on, migrations.RunPython.noop)]
