"""The one-time removal of past FamilyAI questions from the log."""
import importlib

import pytest
from django.apps import apps

from apps.platform.audit.models import AuditRecord
from apps.platform.audit.services import record_audit

migration = importlib.import_module("apps.platform.audit.migrations.0005_remove_assistant_words")


class _Old:
    """The model as a migration sees it: the plain manager, without the append-only guard."""

    @staticmethod
    def get_model(*names):
        from django.db.models import QuerySet

        model = apps.get_model(*names)
        return type("Historical", (), {"objects": QuerySet(model)})


@pytest.mark.django_db
def test_only_the_words_go_and_the_entries_stay(family_group):
    def entry(path, route, after, **more):
        return record_audit(department="D01", action=f"post:{route}", summary="Did: x", family_group=family_group, after=after,
                            metadata={"recorded_by": "action-recorder", "path": path, "route": route, **more})

    asked = entry("/api/v1/assistant/ask/", "assistant-ask", {"question": "a private question"})
    setting = entry("/api/v1/assistant/settings/", "assistant-settings", {"enabled": True})
    task = entry("/api/v1/tasks/", "task-list", {"title": "Buy cement"})
    migration.remove_words(_Old, None)
    for row in (asked, setting, task):
        row.refresh_from_db()
    assert asked.after is None and "words_removed" in asked.metadata and asked.metadata["route"] == "assistant-ask"
    assert "private question" not in str(AuditRecord.objects.values())
    assert setting.after == {"enabled": True} and task.after == {"title": "Buy cement"}
    assert "words_removed" not in setting.metadata and "words_removed" not in task.metadata
