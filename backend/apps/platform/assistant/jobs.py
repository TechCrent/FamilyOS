"""Background mode (stage 9; ADR 0005 C69): one long question worked on by the server while the person does something
else, or waits.

- The AI offers it (offer_background) when a question needs more than a normal one may use. Nothing runs until the
  person chooses Move to background or Wait here, by a tap or by saying so.
- It survives the app closing. Only the person's own Cancel ends it early, or a limit: 30 rounds, 60 lookups, 15
  minutes and a highest cost set before it starts. At a limit it answers from what it has found.
- It reads and works things out. Anything that changes something comes back as a card, never done by itself, in Easy
  mode too.
- Texts it needs (C71) come from the phone when it starts, wait encrypted only until a worker takes it, and are then
  emptied: they're in that worker's memory for the one run, never kept.
- One at a time per person. The answer goes into the same conversation, with a notification unless the app has
  already shown it."""

from __future__ import annotations

import datetime
import json
import logging
import re
import threading
from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, close_old_connections, transaction
from django.utils import timezone

from apps.platform.common import crypto
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError

from . import allowance, progress, zone
from .models import AssistantConversation, AssistantJob, AssistantMessage, PendingAction

log = logging.getLogger(__name__)

ROUNDS, LOOKUPS = 30, 60
RUN_FOR = datetime.timedelta(minutes=15)
GRACE = datetime.timedelta(minutes=2)  # past its time, a job whose worker is gone is ended
START_WITHIN = datetime.timedelta(minutes=30)
TELL_AFTER = datetime.timedelta(seconds=45)  # the notification waits this long in case the app shows it first
SHOW_FOR = datetime.timedelta(hours=24)  # a finished one nobody has looked at
S = AssistantJob.Status
TEXTS_PURPOSE = "assistant-job-texts"

OFFER_INSTRUCTIONS = """

A question here gets 6 rounds and 10 lookups. If what they ask plainly needs many more (checking a long list of \
records one by one, or long working out over many figures), don't start it: call offer_background once with your \
honest estimate in minutes (you work fast: a round takes about 5 seconds, so most take about a minute and even a \
very long one 2 or 3), and answer only that it will take about that long. Buttons to move it to the background, \
wait or cancel appear by themselves, so don't describe them. Most questions don't need this. If it needs their texts, \
read those first; they go with it. It can't read calls or notifications, or use their phone."""

RUN_INSTRUCTIONS = """

You're working on one long request in the background; the person isn't there to ask. You have 30 rounds and 60 \
lookups: plan them, look up several things at once where you can, and use calculate for every sum. Then give the full \
answer, laid out with tables and lists as described, and one line on anything you couldn't check. Choose the full \
length. Never call offer_background."""

YES = re.compile(r"^(yes|yeah|yep|ok|okay|sure|please|go ahead|do it|move it|background)\b|\bbackground\b", re.I)
WAIT = re.compile(r"\bwait\b", re.I)
NO = re.compile(r"^(no|nope|cancel|stop|never ?mind|leave it)\b|\b(don['’]?t|do not|not now)\b", re.I)


def minutes_for(texts: int) -> int:
    """About how long going through this many texts takes."""
    return max(2, min(15, round(texts / 150)))


def limit_usd(account, family_group) -> Decimal:
    most = Decimal(str(getattr(settings, "ASSISTANT_JOB_LIMIT_USD", "0.50") or "0.50"))
    return min(most, allowance.left_for(account, family_group)).quantize(Decimal("0.0001"))


# --- offering it --------------------------------------------------------------------------------------------------

def create(deps, *, question: str, conversation) -> None:
    """After an answer that offered it: the offer, tied to that answer."""
    message = conversation.messages.filter(role=AssistantMessage.Role.ANSWER).order_by("-created_at").first()
    session = deps.session if getattr(deps.session, "pk", None) else None
    wanted = None
    if deps.texts_range:
        first, last, _count, more = deps.texts_range
        wanted = {"from": first, "to": last, "money": more["money"]}
    AssistantJob.objects.create(account=deps.account, family_group=deps.family_group, conversation=conversation,
                                texts_range=wanted,
                                message=message, question=question, minutes=deps.background, session=session)


def reply(*, account, family_group, conversation, question: str, texts_allowed: bool = False, texts=None,
          texts_range=None, session=None, phone_name: str = "", hold: dict | None = None) -> str | dict | None:
    """A short "yes", "wait" or "no" straight after the offer, typed or said in Live: done here, without the AI.
    None: it's an ordinary question. {"needs_texts": ...}: the phone must read those first, then say it again.
    `hold`: what the phone needs first (its lock, or the owner's voice), as the work may read private things (C91)."""
    if conversation is None or len(question.split()) > 8 or question.rstrip().endswith("?"):
        return None
    last = conversation.messages.order_by("-created_at").first()
    job = AssistantJob.objects.filter(conversation=conversation, message=last, status=S.OFFERED).first() if last else None
    if job is None:
        return None
    if NO.search(question):
        cancel(account=account, family_group=family_group, job_id=job.id)
        return "Okay, I won't."
    if YES.search(question) or WAIT.search(question):
        if hold:
            return hold
        if job.texts_range and not texts_allowed:
            return "I can't read your texts. Turn that on in Settings first."
        if job.texts_range and texts_range is None:
            return {"needs_texts": job.texts_range}
        start(account=account, family_group=family_group, job_id=job.id, texts=texts, texts_range=texts_range,
              session=session, phone_name=phone_name)
        return "I'm on it. I'll tell you when it's ready."
    return None


# --- showing it ---------------------------------------------------------------------------------------------------

def present(job: AssistantJob) -> dict:
    notes = progress.read(job.account, str(job.id)) if job.status == S.RUNNING else []
    stale = job.status == S.OFFERED and job.created_at < timezone.now() - START_WITHIN
    return {"id": str(job.id), "conversation": str(job.conversation_id), "question": job.question, "minutes": job.minutes,
            "status": S.CANCELLED if stale else job.status, "reason": job.reason, "note": notes[-1] if notes else "",
            "started_at": job.started_at, "finished_at": job.finished_at, "seen": job.seen_at is not None,
            "needs_texts": job.texts_range if job.status == S.OFFERED else None}


def _mine(account, family_group, job_id, *, lock=False) -> AssistantJob:
    from .rules import _uuid

    rows = AssistantJob.objects.select_for_update() if lock else AssistantJob.objects
    job = rows.filter(id=job_id, account=account, family_group=family_group).first() if _uuid(job_id) else None
    if job is None:
        raise PermissionDeniedError("Not found.")
    return job


def get(*, account, family_group, job_id) -> dict:
    job = _mine(account, family_group, job_id)
    _look_after(job)
    return present(job)


def current(*, account, family_group) -> dict | None:
    """The one that's running, or the latest finished one this person hasn't looked at."""
    rows = AssistantJob.objects.filter(account=account, family_group=family_group)
    job = rows.filter(status=S.RUNNING).first() or rows.filter(
        status__in=(S.DONE, S.STOPPED), seen_at__isnull=True, finished_at__gte=timezone.now() - SHOW_FOR
    ).order_by("-finished_at").first()
    if job is None:
        return None
    _look_after(job)
    return present(job)


def seen(*, account, family_group, job_id) -> dict:
    """The app has shown it's ready, so no notification is needed."""
    from apps.platform.notifications.models import Notification

    job = _mine(account, family_group, job_id)
    if job.status in (S.DONE, S.STOPPED) and job.seen_at is None:
        job.seen_at = timezone.now()
        job.save(update_fields=["seen_at"])
        if job.notification_id:
            Notification.objects.filter(id=job.notification_id, status=Notification.Status.PENDING).update(
                status=Notification.Status.DISMISSED)
    return present(job)


# --- start and cancel ---------------------------------------------------------------------------------------------

def _hold_texts(job, texts, texts_range, session, phone_name) -> None:
    """The texts this job works on, from the phone that starts it. Codes are dropped, and the rest is encrypted until
    a worker takes the job."""
    from . import phone_texts

    dates = phone_texts.parse_range(texts_range)
    if dates is None or not isinstance(texts, list):
        raise ValidationPlatformError("Your texts couldn't be read. Try again.")
    more = phone_texts.details(texts_range)
    most, longest = ((phone_texts.MAX_MONEY, phone_texts.MONEY_CHARS) if more["money"]
                     else (phone_texts.MAX_TEXTS, phone_texts.MAX_CHARS))
    keep = [{"from": str(t.get("from") or "")[:60], "at": t.get("at"), "text": str(t.get("text") or "")[:longest]}
            for t in texts[:most] if isinstance(t, dict) and not phone_texts.is_secret(str(t.get("text") or ""))]
    job.texts_range = {"from": dates[0], "to": dates[1], **more, "phone": phone_texts.phone_of(session, phone_name)}
    job.texts_encrypted = crypto.encrypt(json.dumps(keep), TEXTS_PURPOSE)


def _take_texts(job) -> tuple[list, dict | None, dict | None]:
    """The held texts, as sources for the one run. The copy in the database is emptied first."""
    from . import phone_texts

    held, wanted = job.texts_encrypted, job.texts_range
    if not held:
        return [], None, None
    AssistantJob.objects.filter(id=job.id).update(texts_encrypted="")
    job.texts_encrypted = ""
    sources, _ = phone_texts.sources_from(json.loads(crypto.decrypt(held, TEXTS_PURPOSE)), money=bool(wanted.get("money")))
    return sources, wanted, wanted.get("phone") or None


def start(*, account, family_group, job_id, texts=None, texts_range=None, session=None, phone_name: str = "") -> dict:
    from apps.platform.authn.familyai import require_unlocked

    from .services import _require_available

    require_unlocked(session)
    _require_available(account, family_group)
    busy = "Something is already running in the background. Wait for it, or cancel it first."
    try:
        with transaction.atomic():
            job = _mine(account, family_group, job_id, lock=True)
            if job.status != S.OFFERED:
                return present(job)  # tapped twice
            if job.created_at < timezone.now() - START_WITHIN:
                raise ValidationPlatformError("That was a while ago. Ask again.")
            running = AssistantJob.objects.filter(account=account, status=S.RUNNING).first()
            if running is not None:
                _look_after(running)
                if running.status == S.RUNNING:
                    raise ValidationPlatformError(busy)
            if job.texts_range:
                _hold_texts(job, texts, texts_range, session, phone_name)
            now = timezone.now()
            job.status, job.started_at, job.deadline = S.RUNNING, now, now + RUN_FOR
            job.limit_usd = limit_usd(account, family_group)
            job.save(update_fields=["status", "started_at", "deadline", "limit_usd", "texts_range", "texts_encrypted"])
            transaction.on_commit(lambda: enqueue(job.id))
    except IntegrityError:  # two started at the same moment: the database allows one
        raise ValidationPlatformError(busy) from None
    return present(job)


def cancel(*, account, family_group, job_id) -> dict:
    with transaction.atomic():
        job = _mine(account, family_group, job_id, lock=True)
        _cancel(job)
    return present(job)


def _cancel(job: AssistantJob) -> None:
    if job.status in (S.OFFERED, S.RUNNING):
        was = job.status
        job.status, job.finished_at, job.texts_encrypted = S.CANCELLED, timezone.now(), ""
        job.save(update_fields=["status", "finished_at", "texts_encrypted"])
        if was == S.RUNNING:
            progress.stop(job.account, str(job.id))


def stop_all(*, account, family_group) -> None:
    """The person turned the assistant off, or was blocked."""
    for job in AssistantJob.objects.filter(account=account, family_group=family_group, status__in=(S.OFFERED, S.RUNNING)):
        _cancel(job)


# --- running it ---------------------------------------------------------------------------------------------------

def enqueue(job_id) -> None:
    from .tasks import run_assistant_job

    if getattr(settings, "ASSISTANT_TASKS_INLINE", False):
        threading.Thread(target=_in_thread, args=(str(job_id),), daemon=True).start()
        return
    try:
        run_assistant_job.apply_async(args=[str(job_id)], retry=False)
    except Exception:  # noqa: BLE001 - broker unavailable: the sweep picks it up
        pass


def _in_thread(job_id: str) -> None:
    close_old_connections()
    try:
        run(job_id)
    except Exception:  # noqa: BLE001
        log.exception("assistant job %s failed", job_id)
    finally:
        close_old_connections()


def _look_after(job: AssistantJob) -> None:
    """A running job no worker took is handed on again; one whose worker is gone is ended once its time is up."""
    now = timezone.now()
    if job.status != S.RUNNING:
        return
    if job.deadline and now > job.deadline + GRACE:
        _finish(job.id, S.STOPPED, "It took too long, so it stopped. Ask for a smaller part of it.")
        job.refresh_from_db()
    elif not job.taken and job.started_at and job.started_at < now - datetime.timedelta(seconds=15):
        enqueue(job.id)


def sweep() -> int:
    jobs = list(AssistantJob.objects.filter(status=S.RUNNING)[:200])
    for job in jobs:
        _look_after(job)
    return len(jobs)


def _asked(job: AssistantJob, sources: list, wanted: dict | None, phone: dict | None) -> str:
    from . import memory, phone_texts

    me = getattr(getattr(job.account, "person", None), "display_name", "") or ""
    remembered, _ = memory.for_question(job.account, job.family_group)
    texts = ""
    if wanted and phone:
        texts = (f"({phone_texts.about(wanted['from'], wanted['to'], len(sources), wanted)}) "
                 f"{phone_texts.elsewhere(job.account, job.family_group, phone)}")
    return " ".join(x for x in (remembered, texts, f"(I'm {me}.)" if me else "",
                                zone.now_line(job.account), job.question) if x)


def _earlier(job: AssistantJob) -> list[dict]:
    """The messages before this question, without the offer itself."""
    from . import services

    shown = services.present(job.account, job.conversation)["messages"]
    ends = next((i for i, m in enumerate(shown) if m["id"] == str(job.message_id)), len(shown))
    return shown[:max(0, ends - 1)]


def run(job_id) -> None:
    from . import office, pending, phone_texts, plan_check, services, web
    from .tools import Ctx, all_tools

    if not AssistantJob.objects.filter(id=job_id, status=S.RUNNING, taken=False).update(taken=True):
        return  # taken, cancelled or gone
    job = AssistantJob.objects.select_related("account__person", "family_group", "conversation", "session").get(id=job_id)
    account, family_group, key = job.account, job.family_group, str(job.id)

    def working(text):
        if progress.stopped(account, key):
            raise progress.Stopped
        progress.add(account, key, text)

    # Pages open only with a session that could open them now; signing out ends that.
    s = job.session
    usable = plan_check.usable(s)
    deps = Ctx(account=account, family_group=family_group, session=s if usable else None, signed_out=not usable, in_task=True, progress=working,
               conversation=job.conversation_id, question=job.question)
    answer, problem, sources, phone = None, "", [], None
    try:
        sources, wanted, phone = _take_texts(job)
        earlier = _earlier(job)
        deps.outside = bool(sources) or pending.held_outside(job.conversation, [m["id"] for m in earlier])
        deps.private = bool(sources) or bool(pending.private_ones(job.conversation, [m["id"] for m in earlier]))
        can_act, at_console = pending.actions_allowed(account, family_group), office.is_console(account)
        online = web.allowed(account, family_group)
        answer = services._call(
            family_group=family_group, account=account, question=_asked(job, sources, wanted, phone), sources=sources,
            history=services.turns(earlier),
            tools=all_tools(actions=can_act, plans=False, pages=usable, office=at_console, web=online), deps=deps, job="planning", max_cost=job.limit_usd,
            extra=(services.ACTION_INSTRUCTIONS if can_act else services.NO_ACTION_INSTRUCTIONS)
            + (services.CONSOLE_INSTRUCTIONS if at_console else services.FAMILYAI_INSTRUCTIONS) + (web.INSTRUCTIONS if online else "") + (phone_texts.INSTRUCTIONS if wanted else "") + RUN_INSTRUCTIONS,
            long=services.Long(rounds=ROUNDS, lookups=LOOKUPS, until=job.deadline))
    except ValidationPlatformError as exc:
        problem = str(exc)
    except Exception:  # noqa: BLE001
        log.exception("assistant job %s failed", job.id)
        problem = "Something went wrong. Ask again."
    if answer is None or answer.declined:
        _finish(job.id, S.STOPPED, problem or "The assistant won't answer that one.", deps=deps, answer=answer)
    else:
        _finish(job.id, S.DONE, "", deps=deps, answer=answer, sources=sources, phone=phone)


def _finish(job_id, status: str, reason: str, *, deps=None, answer=None, sources=(), phone=None) -> None:
    """Saves the answer and how it ended, once. Cancelled or deleted meanwhile: nothing it made stays."""
    from apps.platform.notifications.services import create_notification

    from . import pending, phone_texts, services
    from .proactive import DEPARTMENT

    cards = list(deps.cards) if deps else []
    with transaction.atomic():
        job = AssistantJob.objects.select_for_update().filter(id=job_id).first()
        if job is not None and answer is not None:
            job.cost_usd = Decimal(str(answer.cost_usd or 0))
            job.save(update_fields=["cost_usd"])
        if job is None or job.status != S.RUNNING or status != S.DONE:
            PendingAction.objects.filter(id__in=cards, conversation__isnull=True).delete()
        if job is None or job.status != S.RUNNING:
            return
        now = timezone.now()
        if status == S.DONE:
            seen_by_ai = list(sources) + list(deps.refs)
            parts, suggestions = services._clean_answer(answer, seen_by_ai, deps.links)
            parts = phone_texts.mark_parts(parts, {s.ref for s in sources})
            parts = parts or [{"kind": "guess", "text": "The assistant didn't find an answer.", "sources": []}]
            message = services.add_answer(job.conversation, parts, suggestions, seen_by_ai, deps.checked,
                                          provider=answer.provider, offer="", phone=phone, pictures=deps.pictures,
                                          outside=pending.heard_outside(deps), private=deps.private)
            AssistantConversation.objects.filter(id=job.conversation_id).update(updated_at=now)
            pending.attach(cards, conversation=job.conversation, message=message)
            # Nobody is watching when it ends, so its cards wait as long as the answer does. Confirming one still
            # checks everything again.
            PendingAction.objects.filter(id__in=cards, status=PendingAction.Status.WAITING).update(expires_at=now + SHOW_FOR)
        job.status, job.reason, job.finished_at, job.texts_encrypted = status, reason[:300], now, ""
        title = "Your answer is ready" if status == S.DONE else "FamilyAI stopped"
        job.notification = create_notification(
            recipient=job.account, family_group=job.family_group, department=DEPARTMENT, title=title,
            body=f"{job.question[:150]}\n{reason or 'Open FamilyAI to read it.'}", locked_preview=title,
            scheduled_for=now + TELL_AFTER, source_object_type="AssistantJob", source_object_id=str(job.id),
            metadata={"why": "You moved this question to the background.", "conversation": str(job.conversation_id)}, tag="private")
        job.save(update_fields=["status", "reason", "finished_at", "notification", "texts_encrypted"])
