"""The four workflows we write (Batch 8.4). Families don't build their own (8.8).

Each step opens an area's own screen (`area`), where the person does the real thing with that area's
own rules. `after` lists steps that must be done first; steps with no unfinished `after` can be done side
by side. `gate` marks a step that waits on an approval: the person links the money request they made,
and the step is done only when it's approved. A refusal stops the workflow. `optional` marks a step that may
turn out not to be needed: a person says so, and the workflow carries on without it.
"""

TEMPLATES = {
    "welcome_household": {
        "title": "Welcome a new household",
        "description": "Set up a household, bring its people in and give it a way to share costs.",
        "department": "D17",
        "steps": [
            {"key": "household", "title": "Create the household", "area": "households"},
            {"key": "members", "title": "Add the people who live there", "area": "households", "after": ["household"]},
            {"key": "chores", "title": "Agree who does which chores", "area": "households", "after": ["members"]},
            {"key": "contacts", "title": "Add the household's important contacts", "area": "contacts", "after": ["household"]},
        ],
    },
    "family_event": {
        "title": "Plan a family event",
        "description": "Put the date in the calendar, share the work and, if needed, ask a fund for the money.",
        "department": "D08",
        "steps": [
            {"key": "event", "title": "Put the event in the calendar", "area": "calendar"},
            {"key": "tasks", "title": "Share out the preparation as tasks", "area": "tasks", "after": ["event"]},
            {"key": "money", "title": "Ask a fund for the money", "area": "finance", "after": ["event"], "gate": "PaymentRequest",
             "optional": True},
            {"key": "announce", "title": "Tell the family in a chat", "area": "messages", "after": ["event"]},
        ],
    },
    "education_funding": {
        "title": "Education funding request",
        "description": "Record what the learner needs, keep the papers and ask the education fund.",
        "department": "D16",
        "steps": [
            {"key": "record", "title": "Record the school and fees", "area": "education"},
            {"key": "papers", "title": "Add the fee invoice or admission letter", "area": "documents", "after": ["record"]},
            {"key": "money", "title": "Ask the fund for the fees", "area": "finance", "after": ["papers"], "gate": "PaymentRequest"},
            {"key": "receipt", "title": "Keep the receipt once it's paid", "area": "documents", "after": ["money"]},
        ],
    },
    "property_maintenance": {
        "title": "Property maintenance",
        "description": "Report the problem, get a quote, have the money approved and record the work.",
        "department": "D05",
        "steps": [
            {"key": "report", "title": "Report the problem on the property", "area": "properties"},
            {"key": "quote", "title": "Add the quote", "area": "documents", "after": ["report"]},
            {"key": "money", "title": "Ask a fund to pay for it", "area": "finance", "after": ["quote"], "gate": "PaymentRequest"},
            {"key": "done", "title": "Record the work as done", "area": "properties", "after": ["money"]},
        ],
    },
}
