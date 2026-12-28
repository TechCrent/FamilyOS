"""Pending approvals: the approvals service's own `inbox`, as the person sees it in the Approvals screen."""

from __future__ import annotations

from typing import Literal

from . import Row, respond

AREA = "Approvals"


def pending_approvals(ctx, view: Literal["waiting", "sent"] = "waiting", offset: int = 0) -> str:
    """Approval requests as this person sees them in Approvals.

    Args:
        view: "waiting" (requests waiting for this person's decision or involvement) or "sent" (requests this
            person asked for).
        offset: Where the list continues, when an earlier answer said it was cut.
    """
    from apps.platform.approvals.depth import inbox

    deps = ctx.deps
    found = inbox(account=deps.account, family_group=deps.family_group, view=view)
    roles = {"asked": "you asked", "decide": "waiting for your decision", "standing_in": "you're standing in",
             "watching": "you're watching", "involved": "you're involved"}
    rows = []
    for r in found:
        text = f"{r['title']} | {r['status_label']} | department {r['department']} | {roles.get(r['role'], r['role'])}"
        if r.get("for"):
            text += f" (for {r['for']})"
        if r.get("deadline_at"):
            text += f" | deadline {r['deadline_at']:%d %b %Y}"
        if r.get("is_emergency"):
            text += " | emergency"
        rows.append(Row(type="ApprovalRequest", id=r["id"], title=r["title"], text=text))
    return respond(ctx, tool="pending_approvals", area=AREA, rows=rows, offset=offset,
                   empty="Nothing is waiting for this person." if view == "waiting" else "This person hasn't asked for any approvals.")
