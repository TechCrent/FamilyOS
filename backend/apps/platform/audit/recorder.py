"""Every action, by everyone, goes in the log.

One place every change passes through: each successful add, edit, removal, acceptance,
vote and so on reaches the server as a changing request. When the code that handled it
already wrote an audit entry, that entry describes it. Otherwise this writes one, into
the same log, so there is still only one log.

Not recorded: reads, failed requests, signed-out requests, and housekeeping calls
that change nothing anyone did (marking a notification read, previews, search).

What was sent is kept, minus secrets. Vault and sign-in bodies are never kept.
"""

from __future__ import annotations

import json
import logging
import re

from .context import close_request, current, open_request

logger = logging.getLogger(__name__)

CHANGING = {"POST", "PUT", "PATCH", "DELETE"}
PREFIX = "/api/v1/"

# The first part of the address names the department.
DEPARTMENT_OF = {
    "families": "D02", "identity": "D02", "social": "D03", "contacts": "D04", "properties": "D05",
    "businesses": "D06", "finance": "D07", "calendar": "D08", "tasks": "D09", "messages": "D10",
    "documents": "D11", "files": "D11", "vault": "D12", "auth": "D13", "authz": "D13",
    "governance": "D14", "welfare": "D15", "education": "D16", "households": "D17",
    "directory": "D18", "analytics": "D19", "ops": "D20",
}
DEFAULT_DEPARTMENT = "D01"

# Calls that change nothing anyone did.
SKIP_ROUTES = {
    # A file ticket is only how a picture is shown: looking isn't logged, and its address would say whose private photo it was.
    "auth-file-ticket",
    "auth-session", "auth-device-sync", "notification-detail", "command-discover", "command-assist",
    "command-preview", "search", "search-history", "app-build-piece",
    # Debts between people: only the two people may know one exists, and the log's actor line would tell the console.
    # Their own history (DebtEvent) is the record; skipping also keeps the console's change notice from going to the family.
    "people-debt-list", "people-debt-split", "people-debt", "people-debt-people",
}
SKIP_SEGMENTS = {"audit", "activity", "schema", "health"}
NO_BODY_SEGMENTS = {"vault"}
# The assistant: what someone asks, is told or has remembered is theirs, so the log keeps none of the words and the
# family isn't told. Only its settings, changed in the console, are logged and announced like any other change.
ASSISTANT_SETTINGS = {"assistant-settings", "assistant-person", "assistant-provider", "assistant-route"}


def private_to_asker(segment: str, route: str) -> bool:
    return segment == "assistant" and route not in ASSISTANT_SETTINGS


NO_BODY_ROUTES = {"auth-login", "auth-reauthenticate", "auth-password-change", "auth-password-reset",
                  "auth-password-reset-complete", "auth-recovery-complete", "auth-enrol-reveal"}

# The record an address is about, so the entry is sealed like the record (§6).
# (department segment or "*", address part) -> registered record type.
RECORD_OF = {
    ("*", "task_id"): "Task", ("*", "event_id"): "Event", ("*", "calendar_id"): "Calendar",
    ("*", "conversation_id"): "Conversation", ("*", "document_id"): "Document",
    ("*", "household_id"): "Household", ("*", "business_id"): "Business", ("*", "deal_id"): "Deal", ("*", "property_id"): "Property",
    ("*", "case_id"): "WelfareCase", ("*", "enrolment_id"): "Enrolment", ("*", "body_id"): "GovernanceBody",
    ("*", "instrument_id"): "Instrument", ("*", "office_id"): "Office", ("*", "relationship_id"): "SocialRelationship",
    ("*", "entity_id"): "FinancialEntity", ("*", "listing_id"): "DirectoryApplication",
    ("*", "person_id"): "Person", ("contacts", "record_id"): "ContactRecord",
    ("approvals", "request_id"): "ApprovalRequest",
}
# A new record: the address it was created at -> its type.
CREATED_AT = {
    "tasks/": "Task", "calendar/events/": "Event", "calendar/calendars/": "Calendar",
    "messages/conversations/": "Conversation", "documents/": "Document", "households/": "Household",
    "businesses/": "Business", "deals/": "Deal", "properties/": "Property", "welfare/cases/": "WelfareCase",
    "contacts/": "ContactRecord", "social/": "SocialRelationship", "finance/entities/": "FinancialEntity",
}

SECRET = re.compile(r"pass|secret|token|otp|totp|pin|cipher|key|recovery|code_hash|private", re.I)
MAX_BODY = 4000


def _redact(value, depth=0):
    if depth > 4:
        return "…"
    if isinstance(value, dict):
        return {k: ("[hidden]" if SECRET.search(str(k)) else _redact(v, depth + 1)) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact(v, depth + 1) for v in value[:50]]
    if isinstance(value, str) and len(value) > 500:
        return value[:500] + "…"
    return value


def _sent(raw: bytes):
    try:
        data = json.loads(raw.decode("utf-8")) if raw else None
    except (ValueError, UnicodeDecodeError):
        return None
    data = _redact(data)
    text = json.dumps(data, default=str)
    return data if len(text) <= MAX_BODY else {"_truncated": text[:MAX_BODY]}


def _client_ip(request):
    from apps.platform.common.net import client_ip

    return client_ip(request)


def _family(request, account):
    from apps.departments.families.models import FamilyGroup

    selected = request.headers.get("X-Family-Group-Id") or request.GET.get("family_group_id")
    if selected:
        from django.core.exceptions import ValidationError

        try:
            return FamilyGroup.objects.filter(id=selected).first()
        except (ValueError, ValidationError):  # a malformed id
            return None
    session = getattr(request, "auth_session", None)
    if session is not None and session.family_group_id:
        return session.family_group
    header = request.headers.get("Authorization", "")
    if header.startswith("Bearer "):
        from apps.platform.authn.models import AuthSession, hash_token

        session = AuthSession.objects.filter(token_hash=hash_token(header[7:])).select_related("family_group").first()
        if session and session.family_group_id:
            return session.family_group
    return None


def _record(request, segment: str, rest: str, response, created):
    match = getattr(request, "resolver_match", None)
    kwargs = dict(match.kwargs) if match else {}
    object_type, object_id = "", ""
    for name, value in kwargs.items():
        found = RECORD_OF.get((segment, name)) or RECORD_OF.get(("*", name))
        if found:
            object_type, object_id = found, str(value)
            break
    if not object_type and request.method == "POST" and isinstance(created, dict) and created.get("id"):
        found = CREATED_AT.get(rest)
        if found:
            object_type, object_id = found, str(created["id"])
    return object_type, object_id, kwargs


class ActionRecorderMiddleware:
    """Write an audit entry for every successful changing request nothing else described."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method not in CHANGING or not request.path.startswith(PREFIX):
            return self.get_response(request)
        is_json = (request.content_type or "").startswith("application/json")
        raw = request.body if is_json else b""  # read now; the view reads it again from the cache
        token = open_request(getattr(request, "request_id", "") or "", _client_ip(request))
        try:
            response = self.get_response(request)
            done = current()
        finally:
            close_request(token)
        try:
            self._write(request, response, raw, done)
        except Exception:  # the log must never break the action itself
            logger.exception("Could not record action %s %s", request.method, request.path)
        return response

    def _write(self, request, response, raw, done):
        if not (200 <= response.status_code < 300):
            return
        account = getattr(request, "user", None)
        if account is None or not account.is_authenticated:
            return
        path = request.path[len(PREFIX):]
        segment = path.split("/", 1)[0]
        match = getattr(request, "resolver_match", None)
        route = match.url_name if match else ""
        if segment in SKIP_SEGMENTS or route in SKIP_ROUTES:
            return
        created = getattr(response, "data", None)
        object_type, object_id, kwargs = _record(request, segment, path, response, created)
        department = DEPARTMENT_OF.get(segment, DEFAULT_DEPARTMENT)
        family_group = _family(request, account)
        if not (done and done.recorded):
            keep_body = (segment not in NO_BODY_SEGMENTS and route not in NO_BODY_ROUTES
                         and not private_to_asker(segment, route))
            from .services import record_audit

            record_audit(
                department=department,
                action=f"{request.method.lower()}:{route or segment}",
                summary=_summary(request.method, route or path),
                actor=account,
                family_group=family_group,
                object_type=object_type,
                object_id=object_id,
                after=_sent(raw) if keep_body else None,
                metadata={"recorded_by": "action-recorder", "path": request.path, "route": route,
                          "status": response.status_code, "params": {k: str(v) for k, v in kwargs.items()}},
                request_id=getattr(request, "request_id", "") or "",
                ip_address=_client_ip(request),
            )
        # The console's changes are announced to the people concerned, or to everyone (§7).
        from apps.surfaces.console_alerts import announce

        announce(account=account, family_group=family_group, method=request.method, segment=segment, route=route,
                 object_type=object_type, object_id=object_id, department=department, saying=done.saying if done else None,
                 told=tuple(done.told) if done else ())


VERB = {"POST": "Did", "PUT": "Replaced", "PATCH": "Changed", "DELETE": "Removed"}

# What the apps do by themselves. Kept in the log and shown to the console, but not listed to members (PH-010).
BACKGROUND_ACTIONS = ("post:vault-quiet-key", "post:auth-familyai-link-secret", "post:recent")
AREA = {
    "D01": "the family's settings", "D02": "Family", "D03": "Relationships", "D04": "Contacts", "D05": "Property",
    "D06": "Business", "D07": "Finance", "D08": "Calendar", "D09": "Tasks", "D10": "Messages", "D11": "Documents",
    "D12": "the vault", "D13": "sign-in and security", "D14": "Governance", "D15": "Welfare", "D16": "Education",
    "D17": "Household", "D18": "the directory", "D19": "Reports", "D20": "Operations",
}


def shown_summary(record, *, detail: bool = False) -> str:
    """An entry's wording for people. One written here from an address ("Did: vault quiet key") is reworded when read:
    entries are never changed, so this covers the old ones too. `detail` adds the exact action, for the console."""
    if (record.metadata or {}).get("recorded_by") != "action-recorder":
        return record.summary
    did = "Removed something" if record.action.startswith("delete:") else "Made a change"
    exact = f" ({record.action.partition(':')[2].replace('-', ' ')})" if detail else ""
    return f"{did} in {AREA.get(record.department, 'the family')}{exact}"


def _summary(method: str, route: str) -> str:
    words = route.replace("-", " ").replace("_", " ").replace("/", " ").strip()
    return f"{VERB.get(method, method)}: {words}"
