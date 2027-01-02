"""Open a page: every other page of the app, read as the person asking ("the only limiter should
be the account using its permissions"; ADR 0005, C61).

How it stays safe:
- reading runs the app's own read address (GET only, from the fixed list below) inside the server, with the asking
  person's own signed-in session. The same checks decide as when they open that page themselves: a family member
  can't reach the console's pages, and nobody reaches a record they couldn't open;
- `send` makes a change the same way, only for a card the person has just confirmed, and only to the addresses in
  changes.py;
- the list never holds the vault, welfare and emergencies, restricted relationship records, exports, downloads or
  anything that changes something. What other pages mention of those is taken out by `_scrub`, and every row still
  goes through the never-read list (rules.py);
- codes, keys, links and other sign-in material are never passed on, whatever a page returns.
"""

from __future__ import annotations

import copy
import json
import logging
import re
from dataclasses import dataclass, replace

from django.http import HttpRequest, QueryDict
from django.urls import Resolver404, resolve

from ..rules import _EXCLUDED_LOWER, EXCLUDED_CLASSIFICATIONS, HEALTH_CATEGORIES, _never_read, _uuid
from . import MAX_ROWS, Row, _entry, nothing, respond

log = logging.getLogger(__name__)

PAGES_READ = 4  # of 50 rows each, when looking for words in a long list
ROW_CHARS, MAX_ROW_CHARS = 700, 3000
PAGE_CHARS = 18_000  # shared by the rows shown, so a page of a few long records isn't cut short


@dataclass(frozen=True)
class Page:
    title: str  # what the answer says was checked
    path: str = ""  # the list, or the page itself
    one: str = ""  # one record: {id} is its id
    type: str = ""  # our record type, when the rows are records with a visibility rule of their own
    of: str = ""  # what `id` names, when the rows are something else


# Pages anyone may ask for; what comes back is what their own account may see.
PAGES: dict[str, Page] = {
    "family_people": Page("Family", "families/members/", "families/people/{id}/", "Person"),
    "family_overview": Page("Family", "families/overview/"),
    "family_branches": Page("Family", "families/branches/"),
    "family_relationships": Page("Family", "families/relationships/"),
    "family_tree": Page("Family", "families/tree/", "families/lineage/{id}/"),
    "family_timeline": Page("Family", "families/timeline/"),
    "family_archive": Page("Family", "families/archive/", "families/archive/{id}/"),
    "family_stories": Page("Family", "families/accounts/"),
    "contacts": Page("Contacts", "contacts/", "contacts/{id}/", "ContactRecord"),
    "relationships": Page("Relationships", "social/relationships/", "social/relationships/{id}/", "SocialRelationship"),
    "responsibilities": Page("Relationships", "social/responsibilities/"),
    "properties": Page("Properties", "properties/", "properties/{id}/", "Property"),
    "contractors": Page("Properties", "properties/contractors/"),
    "businesses": Page("Businesses", "businesses/", "businesses/{id}/", "Business"),
    "deals": Page("Deals", "deals/", "deals/{id}/", "Deal"),
    "business_contracts": Page("Businesses", one="businesses/{id}/contracts/"),
    "business_parties": Page("Businesses", one="businesses/{id}/parties/"),
    "business_projects": Page("Businesses", one="businesses/{id}/projects/"),
    "funds": Page("Money", "finance/entities/", "finance/entities/{id}/", "FinancialEntity"),
    "fund_summary": Page("Money", one="finance/entities/{id}/summary/"),
    "fund_transactions": Page("Money", one="finance/entities/{id}/transactions/"),
    "fund_budgets": Page("Money", one="finance/entities/{id}/budgets/"),
    "fund_contribution_plans": Page("Money", one="finance/entities/{id}/plans/"),
    "fund_payments": Page("Money", one="finance/entities/{id}/payments/"),
    "fund_claims": Page("Money", one="finance/entities/{id}/claims/"),
    "fund_requests": Page("Money", one="finance/entities/{id}/requests/"),
    "fund_loans": Page("Money", one="finance/entities/{id}/loans/"),
    "fund_access": Page("Money", one="finance/entities/{id}/grants/"),
    "money_summary": Page("Money", "finance/summary/"),
    "my_money": Page("Money", "finance/me/"),
    "investments": Page("Money", "finance/investments/", "finance/investments/{id}/", "Investment"),
    "payment_approvers": Page("Money", "finance/approvers/"),
    "documents": Page("Documents", "documents/", "documents/{id}/", "Document"),
    "document_shares": Page("Documents", one="documents/{id}/shares/", of="Document"),
    "calendars": Page("Calendar", "calendar/calendars/", "calendar/calendars/{id}/", "Calendar"),
    "invitations": Page("Calendar", "calendar/invitations/mine/"),
    "task": Page("Tasks", "tasks/", "tasks/{id}/", "Task"),
    "projects": Page("Tasks", "tasks/projects/", "tasks/projects/{id}/"),
    "workload": Page("Tasks", "tasks/workload/"),
    "conversations": Page("Messages", "messages/conversations/", "messages/conversations/{id}/messages/", "Conversation"),
    "approval_requests": Page("Approvals", "approvals/requests/", "approvals/requests/{id}/", "ApprovalRequest"),
    "decisions": Page("Governance", "governance/proposals/"),
    "meetings": Page("Governance", "governance/meetings/"),
    "elections": Page("Governance", "governance/elections/"),
    "governance_bodies": Page("Governance", "governance/bodies/", "governance/bodies/{id}/", "GovernanceBody"),
    "offices": Page("Governance", "governance/offices/", "governance/offices/{id}/", "Office"),
    "family_rules": Page("Governance", "governance/instruments/", "governance/instruments/{id}/", "GovernanceInstrument"),
    "succession_plans": Page("Governance", "governance/succession-plans/"),
    "education": Page("Education", "education/people/", "education/profiles/{id}/"),
    "family_learning": Page("Education", "education/family/"),
    "households": Page("Households", "households/", "households/{id}/", "Household"),
    "household_running": Page("Households", one="households/{id}/operations/"),
    "services": Page("Services", "directory/applications/", "directory/applications/{id}/", "DirectoryApplication"),
    "service_providers": Page("Services", "directory/providers/", "directory/providers/{id}/", "DirectoryProvider"),
    "subscriptions": Page("Services", "directory/subscriptions/"),
    "service_requests": Page("Services", "directory/requests/"),
    "notifications": Page("Notifications", "notifications/"),
    "recent_activity": Page("Activity", "activity/feed/"),
    "workflows": Page("Workflows", "workflows/runs/", "workflows/runs/{id}/"),
    "reports": Page("Reports", "analytics/reports/", "analytics/reports/{id}/"),
    "records_to_tidy": Page("Reports", "analytics/quality/"),
    "my_devices": Page("Security", "auth/devices/"),
}

# The console's own pages. Offered only to the console; the server refuses them to anyone else in any case.
CONSOLE_PAGES: dict[str, Page] = {
    "circle": Page("Family Circle", "circle/"),
    "circle_people": Page("Family Circle", "circle/people/", "circle/people/{id}/"),
    "circle_member_types": Page("Family Circle", "circle/types/"),
    "circle_shared": Page("Family Circle", "circle/shared/"),
    "circle_businesses": Page("Family Circle", "circle/businesses/"),
    "circle_funds": Page("Family Circle", "circle/funds/"),
    "devices": Page("Security", "auth/console/devices/"),
    "sessions": Page("Security", "auth/console/sessions/"),
    "sign_in_protection": Page("Security", "auth/console/protection/"),
    "sign_in_alerts": Page("Security", "auth/console/sign-in-alerts/"),
    "office_trace": Page("Console", "auth/console/audit/"),
    "roles": Page("Roles", "authz/roles/"),
    "private_access": Page("Private access", "authz/private-access/", "authz/private-access/{id}/"),
    "money_permissions": Page("Money", "finance/permissions/"),
    "activity_log": Page("Activity", "audit/"),
    "disputed_changes": Page("Activity", "audit/disputes/"),
    "reported_messages": Page("Messages", "messages/reports/"),
    "ai_usage": Page("Assistant", "assistant/usage/"),
    "system_health": Page("Operations", "ops/status/"),
    "system_incidents": Page("Operations", "ops/incidents/"),
    "system_jobs": Page("Operations", "ops/jobs/"),
    "system_backups": Page("Operations", "ops/backups/"),
    "system_releases": Page("Operations", "ops/releases/"),
    "system_changes": Page("Operations", "ops/changes/"),
}

# Never passed on, whatever page it's on: sign-in material, file links, and health details.
_SECRET = re.compile(r"(token|secret|password|passcode|ticket|fingerprint|signature|challenge|hash|public_key|proof|"
                     r"(^|_)(otp|pin|url|urls|photo|download|preview|payload)(_|$)|"
                     r"(invite|setup|sign_?in|recovery|backup|one_time|link|handoff)_?codes?|"
                     r"health|medical|allerg|blood|diagnos|medicat)", re.I)
# A moment to the second and beyond, shortened to the minute.
_TIME = re.compile(r"\b(\d{4}-\d\d-\d\d)[T ](\d\d:\d\d):\d\d(?:\.\d+)?(?:Z|\+00:00)?")
_TYPE_KEYS = ("object_type", "source_object_type", "record_type", "source_type", "target_type", "linked_type",
              "resource_type", "subject_type")
# Welfare and the vault, as departments are named on activity, approvals, notifications and figures.
_CLOSED_DEPARTMENTS = frozenset({"d12", "d15", "welfare", "vault"})
# Debts between two people are only theirs: a notice about one names the other person and the amount, so it isn't passed on.
_CLOSED_TYPES = frozenset({"persondebt", "costsplit", "debtrepayment", "debtchange", "debtevent"})


def _closed(d: dict) -> bool:
    """Something from the never-read list, mentioned on another page."""
    if any(str(d.get(k) or "").lower().replace("_", "") in _EXCLUDED_LOWER | _CLOSED_TYPES for k in _TYPE_KEYS):
        return True
    department = d.get("department")
    if isinstance(department, dict):
        department = department.get("code")
    if str(department or "").lower() in _CLOSED_DEPARTMENTS:
        return True
    if str(d.get("classification") or "") in EXCLUDED_CLASSIFICATIONS:
        return True
    if "sensitivity" in d and str(d["sensitivity"] or "normal") != "normal":
        return True
    category = d.get("category")
    code = category.get("code") if isinstance(category, dict) else d.get("category_code") or category
    return str(code or "") in HEALTH_CATEGORIES


def _mentions(value) -> list[tuple[str, str]]:
    """Every record the page names by type and id ("source_object_type" with "source_object_id")."""
    if isinstance(value, dict):
        own = [(str(value[k]), str(value.get(k[:-4] + "id") or "")) for k in _TYPE_KEYS if value.get(k)]
        return own + [m for v in value.values() for m in _mentions(v)]
    return [m for v in value for m in _mentions(v)] if isinstance(value, (list, tuple)) else []


def _clean(data):
    """The page's data without anything closed or secret in it, nor any row about a record on the never-read list."""
    named = {m for m in _mentions(data) if _uuid(m[1])}
    kept = {(e.object_type, e.object_id) for e in _never_read([_entry(Row(type=a, id=b, title="", text="")) for a, b in named])}
    return _scrub(data, named - kept)


def _scrub(value, blocked=frozenset()):
    def shut(d):
        return _closed(d) or any((str(d.get(k)), str(d.get(k[:-4] + "id") or "")) in blocked for k in _TYPE_KEYS if d.get(k))

    if isinstance(value, dict):
        return {str(k): _scrub(v, blocked) for k, v in value.items()
                if not _SECRET.search(str(k)) and not (isinstance(v, dict) and shut(v))}
    if isinstance(value, (list, tuple)):
        return [_scrub(v, blocked) for v in value if not (isinstance(v, dict) and shut(v))]
    return value


def _session_for(session, account):
    """The session the page sees. FamilyAI is linked to the person's family app, so it reads what that app may."""
    if session.surface == "familyai":
        session = copy.copy(session)
        session.surface = "family"
    return session


def _own_session(deps):
    """The asking session, or the same reach without one (a step of a started plan has none): it only decides which
    app's pages these are. The person's own permissions decide everything else."""
    if deps.session is not None:
        return _session_for(deps.session, deps.account)
    return _standing_session(deps.account, deps.family_group)


def _standing_session(account, family_group):
    from types import SimpleNamespace

    from apps.surfaces.console import is_console_office

    return SimpleNamespace(id=None, surface="console" if is_console_office(account) else "family", is_locked=False,
                           family_group_id=family_group.id, family_group=family_group, account=account,
                           account_id=account.pk, device=None, device_id=None, parent_id=None)


def read(deps, path: str, query: str = ""):
    """A page's data for looking a record up by name, or None as for `_get`."""
    if getattr(deps, "signed_out", False):
        return None
    return _get(deps, path, query)


def send(deps, method: str, path: str, body: dict, *, area: str) -> dict:
    """Make a confirmed change through the page's own address. Returns the card's result; a refusal is raised in the
    page's own words, so everything it began is undone and the card says why."""
    from apps.platform.audit.recorder import DEFAULT_DEPARTMENT, DEPARTMENT_OF, _record
    from apps.platform.common.exceptions import ValidationPlatformError

    if deps.session is None or getattr(deps.session, "is_locked", False):
        raise ValidationPlatformError("Sign in again to do this.")
    request, response = _call(deps, method, path, body=body)
    data = getattr(response, "data", None)
    if response is None or not 200 <= response.status_code < 300:
        said = data.get("error") if isinstance(data, dict) else None
        raise ValidationPlatformError((said or {}).get("message") or "It couldn't be done.")
    segment = path.split("/", 1)[0]
    kind, record_id, _ = _record(request, segment, path, response, data)
    result = {"announce": {"method": method, "segment": segment, "route": request.resolver_match.url_name or "",
                           "object_type": kind, "object_id": record_id, "department": DEPARTMENT_OF.get(segment, DEFAULT_DEPARTMENT)}}
    if isinstance(data, dict) and data.get("waiting_for"):  # money recorded in an account someone else keeps
        result["waiting_for"] = str(data["waiting_for"])
    if kind in _OPENS and record_id:
        name = _title(data, "it") if isinstance(data, dict) and str(data.get("id")) == record_id else "it"
        return {**result, "type": kind, "id": record_id, "label": name}
    return {**result, "area": _AREA_OF[area], "label": area} if area in _AREA_OF else {**result, "label": ""}


# The records a finished card can open, and the area it opens otherwise (the apps' own names for them).
_OPENS = frozenset({"Task", "Event", "Document", "Property", "Business", "FinancialEntity", "Household", "Person", "ContactRecord", "Deal"})
_AREA_OF = {"family": "family", "contacts": "contacts", "calendar": "calendar", "tasks": "tasks", "messages": "messages",
            "households": "households", "property": "properties", "business": "businesses", "money": "finance",
            "documents": "documents", "education": "education"}


def _get(deps, path: str, query: str = ""):
    """The page's data as this person gets it, or None when the app refuses them or it isn't there."""
    _, response = _call(deps, "GET", path, query)
    if response is None or response.status_code != 200 or not hasattr(response, "data"):
        return None
    return response.data


def _call(deps, method: str, path: str, query: str = "", body: dict | None = None):
    path, _, asked = path.partition("?")
    query = query or asked
    request = HttpRequest()
    request.method = method
    request.path = request.path_info = f"/api/v1/{path}"
    request.GET = QueryDict(query)
    request.META = {"REQUEST_METHOD": method, "SERVER_NAME": "localhost", "SERVER_PORT": "80", "QUERY_STRING": query,
                    "HTTP_X_FAMILY_GROUP_ID": str(deps.family_group.id), "REMOTE_ADDR": "127.0.0.1"}
    if body is not None:
        raw = json.dumps(body).encode()
        request._body, request._read_started = raw, True
        request.META |= {"CONTENT_TYPE": "application/json", "CONTENT_LENGTH": str(len(raw))}
        request.content_type = "application/json"
    session = _own_session(deps)
    # Already proven signed in for the question itself; the page's own permission classes still run in full.
    request._force_auth_user, request._force_auth_token = deps.account, session
    request.user, request.auth_session, request.session_idle_locked = deps.account, session, bool(session.is_locked)
    try:
        match = resolve(request.path)
    except Resolver404:
        return request, None
    request.resolver_match = match
    try:
        response = match.func(request, *match.args, **match.kwargs)
    except Exception:  # a broken page is a page they can't read; the question still gets an answer
        log.exception("The assistant couldn't open a page: %s", match.view_name or match.route)
        return request, None
    return request, response


def _plain(value) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    return _TIME.sub(r"\1 \2", " ".join(str(value).split()))


def _narrow(d: dict, words: list[str]) -> dict:
    """The record with its inner lists (a person's devices, say) cut to the items that have the words, if any do."""
    out = {}
    for k, v in d.items():
        if isinstance(v, list) and v and isinstance(v[0], dict):
            v = [x for x in v if isinstance(x, dict) and any(w in _line(x).lower() for w in words)] or v
        out[k] = v
    return out


def _line(d: dict, *, depth: int = 0) -> str:
    """A record as "label: value" pairs. Ids are left out, except the record's own, which opens it."""
    bits = []
    for k, v in d.items():
        if v in (None, "", [], {}):
            continue
        if isinstance(v, dict):
            inner = _line({x: y for x, y in v.items() if x != "id"}, depth=depth + 1) if depth < 2 else ""
            if inner:
                bits.append(f"{k}: ({inner})")
        elif isinstance(v, list):
            shown = [_line({x: y for x, y in i.items() if x != "id"}, depth=depth + 1) if isinstance(i, dict) else _plain(i)
                     for i in v[:12]] if depth < 2 else []
            shown = [s for s in shown if s and not _uuid(s)]
            if shown:
                bits.append(f"{k}: [{'; '.join(shown)}{f'; and {len(v) - 12} more' if len(v) > 12 else ''}]")
        elif k in ("id", "account_id", "person_id") or not _uuid(v):
            bits.append(f"{k}: {_plain(v)}")
    return ", ".join(bits)


def _title(d: dict, fallback: str) -> str:
    for k in ("name", "title", "display_name", "label", "legal_name", "reference", "summary", "username", "subject"):
        if isinstance(d.get(k), str) and d[k].strip():
            return d[k].strip()[:120]
    return fallback


def _id(d: dict) -> str:
    return next((str(d[k]) for k in ("id", "account_id", "person_id") if _uuid(d.get(k) or "")), "")


def _records(data) -> tuple[list[dict], dict]:
    """(the rows of a list page, everything else on the page)."""
    if isinstance(data, list):
        return [x if isinstance(x, dict) else {"value": x} for x in data], {}
    if isinstance(data, dict) and isinstance(data.get("results"), list):
        return _records(data["results"])[0], {}
    return [], data if isinstance(data, dict) else {"value": data}


def _matches(d: dict, words: list[str]) -> int:
    hay = _line(d).lower()
    return sum(1 for w in words if w in hay)


def _rows(page: Page, data, *, words: list[str], one: bool, keep_ids: bool) -> tuple[list[Row], int]:
    records, rest = _records(data)
    rows: list[Row] = []
    def row(d, title, part=""):
        # The Birthdays calendar is worked out, not stored, so it has no record to check: the page is checked instead.
        stored = d.get("kind") != "birthdays"
        rid = _id(d) if keep_ids and page.type and stored and not part and not (one and records) else ""
        text = _line(_narrow(d, words) if words else d)
        if text:
            rows.append(Row(type=page.type if rid else "Page", id=rid, title=title, text=f"{part}{text}"))

    if rest:
        # One record or a page of sections: its own details first, then each item of each section.
        lists = {k: v for k, v in rest.items() if isinstance(v, list) and v and isinstance(v[0], dict)}
        row({k: v for k, v in rest.items() if k not in lists}, _title(rest, page.title))
        own = len(rows)
        for name, items in lists.items():
            for item in items:
                row(item, _title(item, page.title), part=f"{name.replace('_', ' ')}: ")
        if words:
            rows[own:] = [r for r in rows[own:] if any(w in r.text.lower() for w in words)]
            if len(rows) == own and lists:
                rows.append(Row(type="Page", id="", title=page.title, text="Nothing listed on this page matches those words."))
        return rows, 0
    if words:
        scored = [(s, d) for d in records if (s := _matches(d, words))]
        best = max((s for s, _ in scored), default=0)
        records = [d for s, d in scored if s == best]
    for d in records:
        row(d, _title(d, page.title))
    return rows, len(records)


def _open(ctx, pages: dict[str, Page], tool: str, page: str, id: str, words: str) -> str:
    deps = ctx.deps
    key = (page or "").strip().lower()
    found = pages.get(key)
    if found is None:
        return nothing(ctx, tool=tool, area="Pages", message=f"No such page. The pages are: {', '.join(pages)}.")
    id, refused = (id or "").strip(), "Nothing there that this person can see."
    terms = [w for w in re.findall(r"[^\W_]+", (words or "").lower()) if len(w) > 1]
    if not found.path and not id:
        return nothing(ctx, tool=tool, area=found.title,
                       message=f"{key} needs the id of one record. Open its list first (funds, businesses, households or "
                               "documents) and use the id shown there.")
    if id and not (found.one and _uuid(id)):
        return nothing(ctx, tool=tool, area=found.title, message=refused)
    if id:
        if (kind := found.of or found.type) and not _never_read([_entry(Row(type=kind, id=id, title="", text=""))]):
            return nothing(ctx, tool=tool, area=found.title, message=refused)
        data = _get(deps, found.one.format(id=id), "page_size=50")
        if data is None or (isinstance(data, dict) and _closed(data)):
            return nothing(ctx, tool=tool, area=found.title, message=refused)
        rows, _ = _rows(found, _clean(data), words=terms, one=True, keep_ids=True)
        note = ""
    else:
        data = _get(deps, found.path, "page_size=50&page=1")
        if data is None:
            return nothing(ctx, tool=tool, area=found.title, message=refused)
        total = data.get("count") if isinstance(data, dict) and isinstance(data.get("results"), list) else None
        if total is not None:
            results = list(data["results"])
            for n in range(2, min(PAGES_READ, int(data.get("pages") or 1)) + 1):
                more = _get(deps, found.path, f"page_size=50&page={n}")
                results += (more or {}).get("results") or []
            data = results
        rows, count = _rows(found, _clean(data), words=terms, one=False, keep_ids=True)
        note = f"{count} match those words." if terms and count else f"{total if total is not None else count} in all." if count else ""
        if found.one and count:
            note += " Open one with its id for its details."
    chars = max(ROW_CHARS, min(MAX_ROW_CHARS, PAGE_CHARS // max(1, min(len(rows), MAX_ROWS))))
    rows = _recheckable([replace(r, text=r.text if len(r.text) <= chars else r.text[:chars] + " (cut short)") for r in rows], key, id)
    return respond(ctx, tool=tool, area=found.title, rows=rows, note=note.strip(), paged=False,
                   empty="Nothing here matches those words." if terms else "This page is empty for this person.")


def _recheckable(rows: list[Row], key: str, id: str) -> list[Row]:
    """An answer is hidden later if the person loses what it came from. Rows without a visibility rule of
    their own point at the page instead, which is opened again to check (visibility.py)."""
    return [r if r.id else Row(type="AssistantPage", id=f"{key}/{id}", title=r.title, text=r.text) for r in rows]


def still_opens(*, account, family_group, page_id: str) -> bool:
    """Whether the person can open this page now."""
    from types import SimpleNamespace

    key, _, id = page_id.partition("/")
    page = PAGES.get(key) or CONSOLE_PAGES.get(key)
    if page is None or (id and not _uuid(id)) or not (page.one if id else page.path):
        return False
    deps = SimpleNamespace(account=account, family_group=family_group, session=_standing_session(account, family_group))
    return _get(deps, page.one.format(id=id) if id else page.path, "page_size=1") is not None


def open_page(ctx, page: str, id: str = "", words: str = "") -> str:
    """Open any other page of the app, as this person sees it. Use it whenever no other tool covers the question.

    Args:
        page: The page's name: {pages}.
        id: Optional: the id of one record from that page's list, for its details. Pages starting with fund_, and
            business_contracts, business_parties, business_projects, document_shares and household_running, always
            need the id of the fund, business, document or household.
        words: Optional: words to look for, such as a person's name or a status like pending.
    """
    return _open(ctx, PAGES, "open_page", page, id, words)


def open_office_page(ctx, page: str, id: str = "", words: str = "") -> str:
    """Open one of the family office's own pages: Family Circle (the wider circle of people connected to the
    family), everyone's devices, sessions and sign-in protection, roles, the activity log, and the system's health.

    Args:
        page: The page's name: {pages}.
        id: Optional: the id of one record from that page's list, for its details.
        words: Optional: words to look for, such as a person's name or a status like pending.
    """
    return _open(ctx, CONSOLE_PAGES, "open_office_page", page, id, words)


open_page.__doc__ = open_page.__doc__.replace("{pages}", ", ".join(PAGES))
open_office_page.__doc__ = open_office_page.__doc__.replace("{pages}", ", ".join(CONSOLE_PAGES))
