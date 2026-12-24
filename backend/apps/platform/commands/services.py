"""Command discovery. Discoverability does not grant execution authority."""

from __future__ import annotations

from django.db.models import Q

from apps.platform.authz.services import user_permission_codes

from .models import CommandDefinition, CommandHistoryEntry


def command_visible_to(*, command: CommandDefinition, account, family_group, codes=None) -> bool:
    """True if the account holds every permission the command requires here."""
    from apps.platform.authz.services import has_active_membership

    if not has_active_membership(person=account.person, family_group=family_group):
        return False
    required = command.required_permissions or []
    if not required:
        return True
    if codes is None:
        codes = user_permission_codes(account=account, family_group=family_group)
    return all(code in codes for code in required)


def discover_commands(
    *,
    account,
    family_group,
    query: str = "",
    department: str | None = None,
) -> list[CommandDefinition]:
    """Return permission-filtered commands.

    Records a single personal history entry for the discovery search.
    Does not create one history row per matching command (that flooded history
    and is not a substitute for audit). Preview/selection records separately.
    """
    codes = user_permission_codes(account=account, family_group=family_group)
    qs = CommandDefinition.objects.filter(is_enabled=True, is_archived=False)
    if department:
        qs = qs.filter(department=department)
    if query:
        qs = qs.filter(Q(title__icontains=query) | Q(code__icontains=query))

    discovered = [
        command
        for command in qs
        if command_visible_to(
            command=command, account=account, family_group=family_group, codes=codes
        )
    ]

    CommandHistoryEntry.objects.create(
        account=account,
        command=None,
        phase=CommandHistoryEntry.Phase.SEARCHED,
        query=query,
        context={
            "family_group_id": str(family_group.id),
            "department": department or "",
            "result_count": len(discovered),
            "command_codes": [c.code for c in discovered[:50]],
        },
    )
    return discovered


def preview_command(command: CommandDefinition) -> dict:
    return {
        "code": command.code,
        "title": command.title,
        "description": command.description,
        "department": command.department,
        "required_permissions": command.required_permissions,
        "prerequisites": command.prerequisites,
        "risk_classification": command.risk_classification,
        "requires_confirmation": command.requires_confirmation,
        "requires_approval": command.requires_approval,
        "operation_interface": command.operation_interface,
        "note": "Discovery and preview do not grant execution authority.",
    }


def assist_only(
    *,
    account,
    family_group,
    question: str = "",
) -> dict:
    """Natural-language assistance stub, assist-only, never executes.

    May interpret, explain, recommend discoverable commands.
    Must not prepare, create, modify, submit, approve or invoke operations.
    """
    question = (question or "").strip()
    recommended = discover_commands(
        account=account,
        family_group=family_group,
        query=question,
    )[:10]
    CommandHistoryEntry.objects.create(
        account=account,
        command=None,
        phase=CommandHistoryEntry.Phase.SEARCHED,
        query=question,
        context={
            "assist_only": True,
            "family_group_id": str(family_group.id),
            "recommended_count": len(recommended),
        },
        detail="Assist-only recommendation; no execution performed.",
    )
    return {
        "mode": "assist_only",
        "question": question,
        "answer": (
            "I can explain and recommend authorised commands visible to you. "
            "I cannot prepare or execute operations. Use the Command Centre "
            "visual controls or command palette to act."
        ),
        "recommended_commands": [preview_command(cmd) for cmd in recommended],
        "boundaries": {
            "may": [
                "interpret questions",
                "explain information",
                "recommend commands",
                "explain prerequisites",
            ],
            "must_not": [
                "prepare operations",
                "execute operations",
                "approve or submit",
                "bypass permissions",
            ],
        },
        "execution_performed": False,
    }
