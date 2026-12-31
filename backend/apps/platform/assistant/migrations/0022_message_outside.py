from django.db import migrations, models


def mark_earlier(apps, schema_editor):
    """What earlier answers were drawn from wasn't kept, so they all count as holding words from outside. They go after
    30 days."""
    apps.get_model("assistant", "AssistantMessage").objects.filter(role="answer").update(outside=True)


class Migration(migrations.Migration):

    dependencies = [
        ("assistant", "0021_card_inputs"),
    ]

    operations = [
        migrations.AddField(
            model_name="assistantmessage",
            name="outside",
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(mark_earlier, migrations.RunPython.noop),
    ]
