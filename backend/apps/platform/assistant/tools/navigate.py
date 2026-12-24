"""Take me to: an app area, or one record's own screen if this person can open it. Navigation only: the person
then does anything themselves on the normal screen."""

from __future__ import annotations

from xml.sax.saxutils import escape

from . import nothing

AREA = "Navigation"
# Record types the apps can open on their own screen.
RECORD_SCREENS = {"Task": "tasks", "Event": "calendar", "Document": "documents", "Property": "properties",
                  "Household": "households", "ApprovalRequest": "approvals", "Conversation": "messages"}


def take_me_to(ctx, area: str, record_ref: str = "") -> str:
    """Offer a button that opens an area of the app, or one record the tools already returned.

    Args:
        area: One of the app's areas, e.g. "approvals", "calendar", "finance".
        record_ref: Optional: the ref of a record from an earlier tool result (like "T3") to open that record's
            own screen.
    """
    from apps.platform.authz.record_visibility import can_view_record

    from ..services import AREAS

    deps = ctx.deps
    area = (area or "").strip().lower()
    if area not in AREAS:
        return nothing(ctx, tool="take_me_to", area=AREA, message=f"Unknown area. Use one of: {', '.join(sorted(AREAS))}.")
    link = {"label": f"Open {AREAS[area]}", "area": area}
    if record_ref:
        src = next((s for s in deps.refs if s.ref == record_ref.strip().upper()), None)
        if src is None or not src.id or src.type not in RECORD_SCREENS:
            return nothing(ctx, tool="take_me_to", area=AREA, message="That record can't be opened from here.")
        if not can_view_record(account=deps.account, family_group=deps.family_group, object_type=src.type,
                               object_id=src.id):
            return nothing(ctx, tool="take_me_to", area=AREA, message="That record can't be opened from here.")
        link = {"label": f"Open {src.title[:60]}", "area": RECORD_SCREENS[src.type],
                "record": {"type": src.type, "id": src.id}}
    if all(x != link for x in deps.links):
        deps.links.append(link)
    deps.tool_calls += 1
    return f"<data tool=\"take_me_to\"><done>A button \"{escape(link['label'])}\" will be shown under the answer.</done></data>"
