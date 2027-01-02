"""Which actions on the web need the passkey again.

- EXACT: money, votes and approvals. The passkey signs that one request: its address and everything in it. The answer
  works once, for that request only, so changing the amount or the person makes it fail.
- FRESH: exports, private files, deleting, sharing and contact details. A passkey check in the last five minutes.

Everything is decided here, on the server. The page only asks because it is told to.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
import secrets

from apps.platform.common.exceptions import PasskeyNeededError, PermissionDeniedError, StepUpRequiredError, ValidationPlatformError

from . import passkeys

FRESH_SECONDS = 300
ANSWER_HEADER = "X-Passkey-Answer"
LONGEST_ANSWER = 8000
WRITES = frozenset({"POST", "PUT", "PATCH", "DELETE"})

EXACT = tuple((re.compile(pattern, re.DOTALL), words) for pattern, words in (
    (r"finance/entities/[^/]+/transactions/[^/]+/charge", "Change a charge"),
    (r"finance/.+", "Change money records"),
    (r"approvals/requests/[^/]+/decide", "Decide an approval"),
    (r"approvals/requests/[^/]+/(change|emergency-review)", "Change an approval"),
    (r"approvals/requests/[^/]+/conditions/.+", "Change an approval"),
    (r"approvals/(delegations|chain)(/.+)?", "Change who approves"),
    (r"governance/.+", "Family decision"),
    (r"directory/requests/[^/]+/decide", "Decide a request"),
    (r"authz/.+", "Private access"),
    (r"audit/(disputes|full-log)/.+", "Decide about the family log"),
    (r"families/life-status(/.+)?", "Confirm news about someone"),
    (r"families/(actions|import)/.+", "Change the family tree"),
    (r"households/home-asks/[^/]+/accept", "Let a household live in your home"),
    (r"properties/[^/]+/(interests|valuations|tenancies|insurance|actions)(/.+)?", "Change a property"),
    (r"properties/[^/]+/building(/.+)?", "Change building work"),
    (r"properties/[^/]+/operators(/.+)?", "Change who runs a property"),
    # Rooms, furniture and room checks hold no money and share nothing: no passkey for each chair that is moved.
    (r"properties/[^/]+/(?!parts/|items/|room-templates/|room-checks/)[^/]+/[^/]+/[^/]+", "Change a property"),
    (r"properties/jobs/.+", "Update a job"),
    (r"businesses/[^/]+/(interests|actions|contracts|parties)(/.+)?", "Change a business"),
    (r"places/.+", "Change a business, property or deal"),
    (r"deals/.+", "Change a deal"),
    (r"workflows/runs/[^/]+/steps/.+", "Answer a workflow step"),
    # FamilyAI does what this confirms, whatever it is, without asking again.
    (r"assistant/(actions/[^/]+/(confirm|undo|agent-step|phone-result)|tasks/[^/]+/start)", "Let FamilyAI do this"),
    (r"messages/conversations/[^/]+/drafts/[^/]+/add", "Let FamilyAI do this"),
    (r"welfare/assistance/.+", "Decide on help"),
    (r"circle/requests/.+", "Decide a Circle request"),
))
FRESH = tuple(re.compile(p, re.DOTALL) for p in (
    r"documents/[^/]+/(archive|supersede|shares|retention)(/.+)?",
    r"documents/retention-rules",
    r"notifications/contacts(/.+)?",
    r"auth/username/change",
    r"families/members/.+",
    r"education/profiles/[^/]+/shares(/.+)?",
    r"analytics/reports/[^/]+/share",
    r"dashboards/[^/]+/shares",
    r"calendar/calendars/[^/]+/access(/.+)?",
    r"welfare/(safeguarding|cases/[^/]+/(consent|participants|bereavement))(/.+)?",
    r"households/[^/]+/roles(/.+)?",
    r"households/[^/]+/properties/[^/]+/moved-out",
    r"directory/(.+/)?(share|archive|restore|status|verify|moderate)",
))
EXPORT = re.compile(r"(^|/)export(\.\w+)?(/|$)|\.(csv|ics)$")
# Taking away something small of your own: no check.
HARMLESS_DELETES = re.compile(
    r"^(notifications/mutes/|search/|navigation/|approvals/requests/[^/]+/watchers|dashboards/|assistant/|family-web/|"
    r"families/me/photo|circle/me/photo|tasks/|calendar/(invitations|events)/|messages/conversations/[^/]+/scheduled)")
FILE = re.compile(r"^documents/([0-9a-f-]{36})/((versions/[^/]+/)?download|preview)$")
PRIVATE = ("confidential", "highly_confidential", "legally_restricted")


def _inner(path: str) -> str:
    return path.removeprefix("/api/v1/").strip("/")


def exact_words(method: str, path: str) -> str | None:
    if method not in WRITES:
        return None
    inner = _inner(path)
    return next((words for pattern, words in EXACT if pattern.fullmatch(inner)), None)


def needs_fresh(method: str, path: str) -> bool:
    inner = _inner(path)
    if method == "DELETE" and not HARMLESS_DELETES.match(inner):
        return True
    if method in WRITES:
        return any(p.fullmatch(inner) for p in FRESH)
    return bool(EXPORT.search(inner)) or _is_private_file(inner)


def _is_private_file(inner: str) -> bool:
    found = FILE.match(inner)
    if not found:
        return False
    from apps.departments.documents.models import Document

    return Document.objects.filter(id=found.group(1), classification__in=PRIVATE).exists()


def require_fresh(session) -> None:
    if not session.has_recent_step_up(FRESH_SECONDS):
        raise StepUpRequiredError("Use your passkey to do this.")


def _fingerprint(request, session) -> str:
    """Everything that makes this request what it is. Any change to it gives another value."""
    parts = (str(session.id), request.method, request.get_full_path(), request.headers.get("X-Family-Group-Id", ""))
    whole = hashlib.sha256()
    for part in (*(p.encode() for p in parts), request.body):
        whole.update(len(part).to_bytes(8, "big") + part)
    return whole.hexdigest()


def _read_answer(raw: str) -> dict:
    try:
        if len(raw) > LONGEST_ANSWER:
            raise ValueError
        answer = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
        if not isinstance(answer, dict):
            raise ValueError
    except (ValueError, binascii.Error) as exc:
        raise PermissionDeniedError(passkeys.FAILED) from exc
    return answer


def _charge_in(value) -> str:
    """The charge exactly as it will be recorded (finance/charges.py reads it the same way)."""
    from apps.departments.finance.charges import typed

    try:
        charge = typed(value)
    except ValidationPlatformError:
        return ""  # refused when it is recorded
    return f"{charge} charge" if charge else ""


CHARGE = re.compile(r"finance/entities/[^/]+/transactions/[^/]+/charge")


def _shown(request) -> str:
    """The amount in the request, so the person sees what they are agreeing to."""
    try:
        body = json.loads(request.body or b"{}")
    except ValueError:
        return ""
    if not isinstance(body, dict):
        return ""
    if CHARGE.fullmatch(_inner(request.path)):  # here the amount is the charge itself; empty or 0 takes it off
        return _charge_in(body.get("amount")) or "No charge"
    amount, extra = body.get("amount"), _charge_in(body.get("charge"))
    if not isinstance(amount, (str, int, float)) or isinstance(amount, bool) or not str(amount).strip():
        return extra
    return f"{str(body.get('currency') or '')[:3]} {str(amount)[:24]}".strip() + (f" + {extra}" if extra else "")


def check(request, session) -> None:
    """Run for each request of an open web session (authn/authentication.py)."""
    words = exact_words(request.method, request.path)
    if words is None:
        if needs_fresh(request.method, request.path):
            require_fresh(session)
        return
    purpose = f"action:{_fingerprint(request, session)}"
    raw = request.headers.get(ANSWER_HEADER, "")
    if not raw:
        # The value the passkey signs is made from the action itself.
        challenge = hashlib.sha256(secrets.token_bytes(32) + purpose.encode()).digest()
        asked = passkeys.sign_in_options(purpose=purpose, account=session.account, challenge=challenge)
        raise PasskeyNeededError("Use your passkey to confirm this.", details={**asked, "words": words, "amount": _shown(request)})
    answer = _read_answer(raw)
    passkeys.verify(challenge_id=str(answer.get("challenge_id") or ""), credential=answer.get("credential"),
                    purpose=purpose, account=session.account)
