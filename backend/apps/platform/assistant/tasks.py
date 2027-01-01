import logging

from celery import shared_task

from .services import purge_expired

log = logging.getLogger(__name__)


@shared_task
def purge_assistant_conversations_task() -> int:
    """Daily: conversations are kept 30 days after the last question, calls made in chats
    two days, and event drafts nobody added three."""
    from .chat_events import purge_expired as purge_drafts
    from .in_chat import purge_runs

    return purge_expired() + purge_runs() + purge_drafts()


@shared_task(acks_late=True)
def advance_assistant_task(task_id: str) -> None:
    """Run a started multi-step task as far as it can go (FamilyAI stage 4)."""
    from .multistep import advance

    advance(task_id)


@shared_task
def run_assistant_job(job_id: str) -> None:
    """Work on one background question (stage 9)."""
    from .jobs import run

    run(job_id)


@shared_task
def sweep_assistant_tasks_task() -> int:
    """Every minute: move on tasks whose cards expired, whose worker stopped, or whose time ran out."""
    from . import jobs
    from .multistep import sweep

    return sweep() + jobs.sweep()


@shared_task
def read_for_memories_task(conversation_id: str) -> dict:
    """Read a quiet conversation's new questions for things to remember (FamilyAI stage 5)."""
    from .memory import read_conversation

    return read_conversation(conversation_id)


@shared_task
def sweep_briefings_task() -> int:
    """Every 15 minutes: make the daily briefings whose time has come (stage 6), and give each repeating reminder its
    next time once its last notice is done."""
    from .proactive import sweep_briefings, sweep_reminder_repeats

    made = sweep_briefings()
    try:
        sweep_reminder_repeats()
    except Exception:  # noqa: BLE001 - the briefings above already ran; the next sweep tries the reminders again
        log.exception("reminder repeats failed")
    return made


@shared_task
def sweep_memories_task() -> int:
    """Every 5 minutes: queue the conversations that have been quiet for 10 minutes with new questions."""
    from .memory import sweep

    return sweep()


@shared_task
def run_chat_ai(run_id: str) -> None:
    """Answer one @ai call in a family chat (in_chat.py)."""
    from .in_chat import run

    run(run_id)
