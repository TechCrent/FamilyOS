"""System report templates (spec §5.1). Codes only: creating a report copies
them onto a private definition, and running that definition recomputes each
source for whoever owns it.

Every code here is already registered in sources.py. No template reaches
into another department's tables.
"""

from __future__ import annotations

TEMPLATES: tuple[dict, ...] = (
    {
        "code": "tasks_by_status",
        "title": "Tasks by status",
        "description": "Tasks you can see, grouped by where they are in their lifecycle.",
        "source_codes": ["d09.tasks.by_status"],
    },
    {
        "code": "overdue_tasks",
        "title": "Overdue tasks",
        "description": "Open tasks you can see whose due date has passed.",
        "source_codes": ["d09.tasks.overdue"],
    },
    {
        "code": "events_next_8_weeks",
        "title": "Events in the next 8 weeks",
        "description": "How busy the coming weeks are, across every calendar you can see.",
        "source_codes": ["d08.events.next_8_weeks"],
    },
    {
        "code": "documents_by_category",
        "title": "Documents by category",
        "description": "Documents you can see, by category.",
        "source_codes": ["d11.documents.by_category"],
    },
    {
        "code": "offices_occupancy",
        "title": "Governance offices filled",
        "description": "Seats in the governance offices you can see: filled or vacant.",
        "source_codes": ["d14.offices.occupancy"],
    },
    {
        "code": "education_status",
        "title": "Current education status",
        "description": "What family members who share it with you are doing now. Groups smaller than 3 are hidden, and so is the total.",
        "source_codes": ["d16.education.current_status"],
    },
    {
        "code": "household_occupants",
        "title": "Household occupants by type",
        "description": "Current occupants of the households you belong to or manage.",
        "source_codes": ["d17.households.occupants"],
    },
    {
        "code": "applications_by_status",
        "title": "Applications by catalogue status",
        "description": "Applications in the family directory you can see, by catalogue status.",
        "source_codes": ["d18.applications.by_status"],
    },
    {
        "code": "operational",
        "title": "Operational snapshot",
        "description": "Tasks, overdue work, and the coming weeks, each counted only from what you can see.",
        "source_codes": ["d09.tasks.by_status", "d09.tasks.overdue", "d08.events.next_8_weeks"],
    },
)

BY_CODE = {item["code"]: item for item in TEMPLATES}
