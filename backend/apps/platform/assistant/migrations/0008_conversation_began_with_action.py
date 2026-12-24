from django.db import migrations, models


def mark_existing(apps, schema_editor):
    """Past conversations: an action if its first answer came with a card or a plan."""
    Conversation = apps.get_model("assistant", "AssistantConversation")
    Message = apps.get_model("assistant", "AssistantMessage")
    Action = apps.get_model("assistant", "PendingAction")
    Task = apps.get_model("assistant", "AssistantTask")
    for c in Conversation.objects.all().iterator():
        first = Message.objects.filter(conversation=c, role="answer").order_by("created_at").first()
        if first and (Action.objects.filter(message=first).exists() or Task.objects.filter(message=first).exists()):
            c.began_with_action = True
            c.save(update_fields=["began_with_action"])


class Migration(migrations.Migration):
    dependencies = [("assistant", "0007_proactive")]

    operations = [
        migrations.AddField(
            model_name="assistantconversation",
            name="began_with_action",
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(mark_existing, migrations.RunPython.noop),
    ]
