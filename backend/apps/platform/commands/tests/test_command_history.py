import pytest

from apps.platform.commands.models import CommandDefinition, CommandHistoryEntry
from apps.platform.commands.services import discover_commands


@pytest.mark.django_db
def test_discover_records_single_searched_history(
    account, membership, family_group, role_assignment
):
    CommandDefinition.objects.create(
        code="d02.open_members",
        title="Open members",
        department="D02",
        required_permissions=["d02.members.view"],
    )
    CommandDefinition.objects.create(
        code="d02.open_branches",
        title="Open branches",
        department="D02",
        required_permissions=["d02.members.view"],
    )

    found = discover_commands(
        account=account,
        family_group=family_group,
        query="Open",
    )
    assert len(found) == 2

    entries = CommandHistoryEntry.objects.filter(account=account)
    assert entries.count() == 1
    entry = entries.get()
    assert entry.phase == CommandHistoryEntry.Phase.SEARCHED
    assert entry.query == "Open"
    assert entry.command_id is None
    assert entry.context["result_count"] == 2
