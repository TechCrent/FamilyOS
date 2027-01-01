import logging

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from .models import Notification
from .services import deliver_notification

log = logging.getLogger(__name__)


@shared_task
def deliver_due_notifications() -> int:
    """Deliver scheduled notifications whose time has arrived."""
    due = Notification.objects.filter(status=Notification.Status.PENDING, scheduled_for__lte=timezone.now())
    count = 0
    for pk in list(due.order_by("scheduled_for").values_list("pk", flat=True)):
        # Each on its own: one that fails never stops the others, and two runs at once never send the same one twice.
        try:
            with transaction.atomic():
                notification = due.select_for_update(of=("self",), skip_locked=True).filter(pk=pk).first()
                if notification is None:
                    continue
                deliver_notification(notification)
                count += 1
        except Exception:
            log.exception("A notice could not be delivered; it is tried again next time")
    return count


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def send_external_delivery(self, delivery_id: str) -> str:
    """Send one queued email/push delivery; retry transient failures with
    backoff (1, 2, 4 minutes), then record it as failed."""
    from .channels import ChannelError
    from .contacts import send_delivery
    from .models import NotificationDelivery

    delivery = NotificationDelivery.objects.select_related("notification__recipient").filter(id=delivery_id).first()
    if delivery is None or delivery.status not in ("queued", "retrying"):
        return "skipped"
    try:
        return send_delivery(delivery).status
    except ChannelError as exc:
        if self.request.retries >= self.max_retries:
            NotificationDelivery.objects.filter(id=delivery_id).update(status="failed")
            return "failed"
        raise self.retry(exc=exc, countdown=60 * 2 ** self.request.retries) from exc

@shared_task
def send_security_email_task(address: str, subject: str, text: str, mail: dict | None = None) -> str:
    from .channels import ChannelError, send_security_email

    try:
        send_security_email(address, subject, text, mail=mail)
        return "sent"
    except ChannelError:
        return "failed"


@shared_task
def retry_queued_deliveries() -> int:
    """Send external deliveries still queued after 2 minutes (the broker was
    down, or the worker restarted)."""
    import datetime

    from .channels import ChannelError
    from .contacts import send_delivery
    from .models import NotificationDelivery

    cutoff = timezone.now() - datetime.timedelta(minutes=2)
    count = 0
    for delivery in NotificationDelivery.objects.filter(status__in=["queued", "retrying"], created_at__lt=cutoff,
                                                        created_at__gte=timezone.now() - datetime.timedelta(days=1))[:200]:
        try:
            send_delivery(delivery)
        except ChannelError:
            pass  # stays "retrying"; tried again next sweep, for up to a day
        count += 1
    NotificationDelivery.objects.filter(status__in=["queued", "retrying"],
                                        created_at__lt=timezone.now() - datetime.timedelta(days=1)).update(status="failed")
    return count

@shared_task
def archive_old_notifications() -> int:
    """Daily (Batch 9.7): notices older than 90 days leave the inbox; they're kept, marked archived."""
    import datetime

    from django.utils import timezone

    from .models import Notification

    cutoff = timezone.now() - datetime.timedelta(days=90)
    # Never one still waiting for an answer: it stays in the inbox until it's acknowledged.
    return (Notification.objects.filter(created_at__lt=cutoff).exclude(status=Notification.Status.ARCHIVED)
            .exclude(requires_acknowledgement=True, acknowledged_at__isnull=True)
            .update(status=Notification.Status.ARCHIVED))
