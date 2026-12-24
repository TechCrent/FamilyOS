from django.db import migrations, models
from django.db.models import F


def keep_todays_view(apps, schema_editor):
    """In groups that don't share earlier messages, everyone's view already starts when they joined."""
    Member = apps.get_model("messaging", "ConversationMember")
    Member.objects.filter(conversation__history_visible_to_new_members=False).update(sees_history_from=F("joined_at"))


class Migration(migrations.Migration):

    dependencies = [
        ("messaging", "0004_chat_list_and_forwarding"),
    ]

    operations = [
        migrations.AddField(
            model_name="conversationmember",
            name="sees_history_from",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunPython(keep_todays_view, migrations.RunPython.noop),
    ]
