from celery import shared_task


@shared_task
def welfare_emergencies_task() -> dict:
    """Escalate emergencies nobody has acknowledged in time, and bring
    assistance in line with Finance (paid only once settled)."""
    from .models import Assistance
    from .response import escalate_unacknowledged, sync_payment

    synced = 0
    for a in Assistance.objects.filter(status=Assistance.Status.PAYMENT_REQUESTED):
        before = a.status
        if sync_payment(a).status != before:
            synced += 1
    return {"escalated": escalate_unacknowledged(), "payments_synced": synced}
