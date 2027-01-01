from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.authn.permissions import IsAuthenticatedAndUnlocked
from apps.surfaces.permissions import ConsoleSurfaceOnly

from apps.platform.common.api.family_context import resolve_family_group
from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.common.paging import page_numbers, wants_page

from .about import look, opened_by
from .models import Notification
from .services import (
    acknowledge_notification,
    breaks_quiet_hours,
    can_be_muted,
    get_or_create_preferences,
    present,
    restricted_ids,
    save_zone,
    snooze_until,
)


TRUE = {"1", "true", "yes"}


def _grouped(qs):
    """One row per record (Batch 15, G2): the newest notice about each record, with how many there are, plus
    every notice that isn't about a record. Built in the database, so page numbers stay right."""
    from django.db.models import Case, Count, Exists, IntegerField, OuterRef, Q, Subquery, Value, When
    from django.db.models.functions import Coalesce

    same = qs.filter(source_object_type=OuterRef("source_object_type"), source_object_id=OuterRef("source_object_id"))
    newer = same.filter(Q(created_at__gt=OuterRef("created_at")) | Q(created_at=OuterRef("created_at"), id__gt=OuterRef("id")))
    count = same.order_by().values("source_object_id").annotate(c=Count("id")).values("c")[:1]
    # A row is new while any notice in its group is unread, not only the newest (review finding).
    unread = same.filter(status__in=Notification.UNREAD).order_by().values("source_object_id") \
        .annotate(c=Count("id")).values("c")[:1]
    # A notice that isn't about a record is a group of one (device check: they all share the empty source).
    return qs.filter(Q(source_object_id="") | ~Exists(newer)).annotate(
        group_count=Case(When(source_object_id="", then=Value(1)),
                         default=Coalesce(Subquery(count, output_field=IntegerField()), Value(1)),
                         output_field=IntegerField()),
        group_unread=Case(When(source_object_id="", then=Value(0)),
                          default=Coalesce(Subquery(unread, output_field=IntegerField()), Value(0)),
                          output_field=IntegerField()))


class NotificationListView(APIView):
    def get(self, request):
        qs = Notification.objects.filter(recipient=request.user).exclude(status=Notification.Status.ARCHIVED)
        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)
        department = request.query_params.get("department")
        if department:
            qs = qs.filter(department=department)
        priority = request.query_params.get("priority")
        if priority:
            qs = qs.filter(priority=priority)
        qs = _narrow(qs, request.query_params)
        before = request.query_params.get("before")
        if before:
            from datetime import datetime

            try:
                stamp = datetime.fromisoformat(before.replace("Z", "+00:00"))
            except ValueError:
                stamp = None
            if stamp is not None:
                qs = qs.filter(created_at__lt=stamp)
        grouped = request.query_params.get("grouped") in TRUE
        if grouped:
            qs = _grouped(qs)
        qs = qs.select_related("family_group").order_by("-created_at", "-id")
        paging = wants_page(request)
        if paging:
            # Page numbers: one page, and the totals.
            count = qs.count()
            page, size, pages = page_numbers(request, count)
            items = list(qs[(page - 1) * size : page * size])
        else:
            try:
                limit = int(request.query_params.get("limit") or 100)
            except (TypeError, ValueError):
                limit = 100
            limit = min(max(limit, 1), 100)
            items = list(qs[:limit])
        hidden = restricted_ids(items, account=request.user)
        rows = (
            [
                {
                    "id": str(n.id),
                    "department": n.department,
                    "title": shown["title"],
                    "body": shown["body"],
                    "restricted": shown["restricted"],
                    "locked_preview": n.locked_preview,
                    "priority": n.priority,
                    "tag": n.tag,
                    # Masked with the rest when the record is restricted, so a restricted group can't be opened.
                    "source_object_type": shown["source_object_type"],
                    "source_object_id": shown["source_object_id"],
                    "look": look(n),
                    "metadata": {k: v for k, v in (shown["metadata"] or {}).items() if k in ("conversation", "place") and v},
                    "status": n.status,
                    "requires_acknowledgement": n.requires_acknowledgement,
                    "created_at": n.created_at,
                    "family_group_id": str(n.family_group_id) if n.family_group_id else None,
                    "app": n.app,
                    "snoozed_until": n.snoozed_until,
                    "can_mute": can_be_muted(n),
                    # A restricted record's group shows no count: even how many notices exist stays private.
                    "group_count": 1 if shown["restricted"] or not grouped else getattr(n, "group_count", 1),
                    "group_unread": 0 if shown["restricted"] or not grouped else getattr(n, "group_unread", 0),
                }
                for n in items
                for shown in [present(n, restricted=n.id in hidden)]
            ]
        )
        if paging:
            return Response({"results": rows, "count": count, "page": page, "pages": pages, "page_size": size})
        return Response(rows)


def _narrow(qs, params):
    """The filters the list and "mark all read" share: tag (one or more, comma-separated, §7), app
    (family or circle), and read or unread (`unread=true`, or `read=true|false`)."""
    # Dismissed and snoozed notices are out of the inbox (Batch 15, G1), unless asked for.
    if params.get("status") != Notification.Status.DISMISSED:
        qs = qs.exclude(status=Notification.Status.DISMISSED)
    # One held for later (quiet hours, or a reminder set ahead) isn't here yet; reading it now would stop it from coming.
    qs = qs.exclude(status=Notification.Status.PENDING, scheduled_for__gt=timezone.now())
    if params.get("snoozed") in TRUE:
        qs = qs.filter(snoozed_until__gt=timezone.now())
    else:
        qs = qs.exclude(snoozed_until__gt=timezone.now())
    # One record's notices (opening a group, G2).
    if params.get("source_object_type") and params.get("source_object_id"):
        qs = qs.filter(source_object_type=params["source_object_type"], source_object_id=str(params["source_object_id"]))
    tags = params.get("tag")
    if tags:
        qs = qs.filter(tag__in=[t for t in tags.split(",") if t])
    app = params.get("app")
    if app in Notification.App.values:
        qs = qs.filter(app=app)
    read = params.get("read")
    if params.get("unread") in {"1", "true", "yes"} or read in {"0", "false", "no"}:
        qs = qs.filter(status__in=Notification.UNREAD)
    elif read in {"1", "true", "yes"}:
        qs = qs.exclude(status__in=Notification.UNREAD)
    return qs


class NotificationReadAllView(APIView):
    """Mark every unread notification read at once, within the same filters as the list. Ones that
    need acknowledging stay as they are: they still need an answer."""

    def post(self, request):
        params = {**request.query_params.dict(), **(request.data if isinstance(request.data, dict) else {})}
        params.pop("read", None)
        params["unread"] = "true"
        qs = _narrow(Notification.objects.filter(recipient=request.user).exclude(status=Notification.Status.ARCHIVED), params)
        waiting = qs.filter(requires_acknowledgement=True).count()
        marked = qs.filter(requires_acknowledgement=False).update(
            status=Notification.Status.READ, read_at=timezone.now(), updated_at=timezone.now())
        return Response({"marked": marked, "need_acknowledging": waiting})


class NotificationDetailView(APIView):
    def get(self, request, notification_id):
        try:
            n = Notification.objects.get(id=notification_id, recipient=request.user)
        except Notification.DoesNotExist as exc:
            raise PermissionDeniedError("Notification not found.") from exc
        # Recheck access to the underlying record each time it is opened.
        shown = present(n, restricted=n.id in restricted_ids([n], account=request.user))
        held = n.status == Notification.Status.PENDING and n.scheduled_for is not None and n.scheduled_for > timezone.now()
        if n.status in Notification.UNREAD and not held:
            n.status = Notification.Status.READ
            n.read_at = timezone.now()
            n.snoozed_until = None  # opened, so it needn't come back
            n.save(update_fields=["status", "read_at", "snoozed_until", "updated_at"])
        return Response(
            {
                "id": str(n.id),
                "department": n.department,
                "title": shown["title"],
                "body": shown["body"],
                "restricted": shown["restricted"],
                "priority": n.priority,
                "status": n.status,
                "requires_acknowledgement": n.requires_acknowledgement,
                "source_object_type": shown["source_object_type"],
                "source_object_id": shown["source_object_id"],
                "metadata": shown["metadata"],
                "look": look(n),
                # Something with no page of its own opens what it belongs to: a repair's property, a contribution's fund.
                "opens": opened_by(n, shown, account=request.user),
            }
        )


class NotificationAcknowledgeView(APIView):
    def post(self, request, notification_id):
        try:
            n = Notification.objects.get(id=notification_id, recipient=request.user)
        except Notification.DoesNotExist as exc:
            raise PermissionDeniedError("Notification not found.") from exc
        n = acknowledge_notification(notification=n, account=request.user)
        return Response({"id": str(n.id), "status": n.status})


def _own(request, notification_id) -> Notification:
    import uuid

    try:
        return Notification.objects.get(id=uuid.UUID(str(notification_id)), recipient=request.user)
    except (Notification.DoesNotExist, ValueError) as exc:
        raise PermissionDeniedError("Notification not found.") from exc


class NotificationDismissView(APIView):
    """Take a notice out of the inbox (Batch 15, G1). One still waiting for an answer can't be."""

    def post(self, request, notification_id):
        n = _own(request, notification_id)
        if n.status in (Notification.Status.ARCHIVED, Notification.Status.DISMISSED):
            raise ValidationPlatformError("This notification isn't in your inbox.")
        if n.requires_acknowledgement and n.status != Notification.Status.ACKNOWLEDGED:
            raise ValidationPlatformError("This one needs acknowledging first.")
        # `group: true` dismisses every notice about the same record (a grouped row), except ones still
        # waiting to be acknowledged. The ids come back, so Undo can restore exactly those.
        targets = [n]
        if request.data.get("group") and n.source_object_id:
            targets = list(
                Notification.objects.filter(
                    recipient=request.user,
                    source_object_type=n.source_object_type,
                    source_object_id=n.source_object_id,
                ).exclude(status__in=[Notification.Status.ARCHIVED, Notification.Status.DISMISSED])
                .exclude(requires_acknowledgement=True, acknowledged_at__isnull=True)
            )
        now = timezone.now()
        for t in targets:
            t.status = Notification.Status.DISMISSED
            t.read_at = t.read_at or now
            t.snoozed_until = None
            t.save(update_fields=["status", "read_at", "snoozed_until", "updated_at"])
        return Response({"id": str(n.id), "status": n.status, "ids": [str(t.id) for t in targets]})


class NotificationRestoreView(APIView):
    """Undo a dismissal: back in the inbox, read."""

    def post(self, request, notification_id):
        n = _own(request, notification_id)
        import uuid

        def _valid(value) -> bool:
            try:
                uuid.UUID(str(value))
                return True
            except ValueError:
                return False

        given = request.data.get("ids") or []
        ids = [str(i) for i in (given if isinstance(given, list) else [])[:200] if _valid(i)] or [str(n.id)]
        restored = []
        for t in Notification.objects.filter(recipient=request.user, id__in=ids, status=Notification.Status.DISMISSED):
            # One that was acknowledged before it was dismissed stays acknowledged (review finding).
            t.status = Notification.Status.ACKNOWLEDGED if t.acknowledged_at else Notification.Status.READ
            t.save(update_fields=["status", "updated_at"])
            restored.append(str(t.id))
        n.refresh_from_db()
        return Response({"id": str(n.id), "status": n.status, "ids": restored})


class NotificationSnoozeView(APIView):
    """Out of the inbox until later; it comes back unread. `until`: 1h, tonight or morning."""

    def post(self, request, notification_id):
        n = _own(request, notification_id)
        if n.status in (Notification.Status.DISMISSED, Notification.Status.ARCHIVED):
            raise ValidationPlatformError("This notification isn't in your inbox.")
        if breaks_quiet_hours(n):
            raise ValidationPlatformError("Emergencies and security alerts can't be snoozed.")
        if n.requires_acknowledgement and not n.acknowledged_at:
            raise ValidationPlatformError("This one needs acknowledging first.")
        prefs = get_or_create_preferences(account=request.user)
        n.snoozed_until = snooze_until(prefs, str(request.data.get("until") or ""))
        if n.status in (Notification.Status.READ, Notification.Status.NOT_DELIVERED):
            n.status = Notification.Status.DELIVERED
            n.read_at = None
        n.save(update_fields=["snoozed_until", "status", "read_at", "updated_at"])
        return Response({"id": str(n.id), "snoozed_until": n.snoozed_until})


class NotificationMuteListView(APIView):
    """Your mutes (Batch 15, G1). Mute from a notice: `{notification_id, scope: record|area}`."""

    def get(self, request):
        from .models import NotificationMute
        from apps.platform.common.departments import DEPARTMENTS

        names = {code: d.name for code, d in DEPARTMENTS.items()}
        return Response([
            {"id": str(m.id), "scope": m.scope, "department": m.department, "area": names.get(m.department, m.department),
             "label": m.label or names.get(m.department, m.department), "created_at": m.created_at}
            for m in NotificationMute.objects.filter(account=request.user)
        ])

    def post(self, request):
        from .models import NotificationMute

        n = _own(request, request.data.get("notification_id"))
        scope = request.data.get("scope")
        if scope not in NotificationMute.Scope.values:
            raise ValidationPlatformError("Mute this record or this area.")
        if not can_be_muted(n):
            raise ValidationPlatformError("Emergencies and security alerts always get through.")
        shown = present(n, restricted=n.id in restricted_ids([n], account=request.user))
        if scope == NotificationMute.Scope.RECORD:
            if not (n.source_object_type and n.source_object_id) or shown["restricted"]:
                raise ValidationPlatformError("This notice isn't about a record you can mute.")
            target = {"source_object_type": n.source_object_type, "source_object_id": n.source_object_id}
            label = shown["title"]
        else:
            target = {"source_object_type": "", "source_object_id": ""}
            label = ""
        mute, _ = NotificationMute.objects.get_or_create(
            account=request.user, scope=scope, department=n.department, **target, defaults={"label": label[:255]})
        return Response({"id": str(mute.id), "scope": mute.scope, "department": mute.department}, status=status.HTTP_201_CREATED)


class NotificationMuteDetailView(APIView):
    def delete(self, request, mute_id):
        from .models import NotificationMute

        NotificationMute.objects.filter(id=mute_id, account=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class NotificationPreferencesView(APIView):
    def get(self, request):
        prefs = get_or_create_preferences(account=request.user)
        return Response(
            {
                "quiet_hours_enabled": prefs.quiet_hours_enabled,
                "quiet_hours_start": prefs.quiet_hours_start,
                "quiet_hours_end": prefs.quiet_hours_end,
                "timezone": prefs.timezone,
                "channels_enabled": prefs.channels_enabled,
                "digest_enabled": prefs.digest_enabled,
                "digest_hour_utc": prefs.digest_hour_utc,
                "lock_screen_details": prefs.lock_screen_details,
                "show_sender": prefs.show_sender,
            }
        )

    def patch(self, request):
        from .contacts import clean_channels

        if "timezone" in request.data:
            save_zone(account=request.user, zone=request.data["timezone"])
        prefs = get_or_create_preferences(account=request.user)
        if "channels_enabled" in request.data:
            # Validated (round 1 review): only in_app/email/push booleans, in_app always on.
            # Only what was sent changes: a phone sends just its own switch, and the email choice stays.
            prefs.channels_enabled = {**prefs.channels_enabled, **clean_channels(request.data["channels_enabled"])}
        for field in ("lock_screen_details", "show_sender"):
            if field in request.data:
                if not isinstance(request.data[field], bool):
                    raise ValidationPlatformError(f"{field} must be true or false.")
                setattr(prefs, field, request.data[field])
        for field in (
            "quiet_hours_enabled",
            "digest_enabled",
            "digest_hour_utc",
        ):
            if field in request.data:
                setattr(prefs, field, request.data[field])
        for field in ("quiet_hours_start", "quiet_hours_end"):
            if field in request.data:
                setattr(prefs, field, request.data[field] or None)
        prefs.save()
        return Response({"status": "updated"})


class ContactMethodListView(APIView):
    """Your own contact methods: GET lists, POST adds an email (a code is sent)
    or registers this device's push token."""

    def get(self, request):
        from .contacts import contact_dict
        from .models import ContactMethod

        prefs = get_or_create_preferences(account=request.user)
        return Response({
            "contacts": [contact_dict(c) for c in ContactMethod.objects.filter(account=request.user, is_active=True)],
            "channels_enabled": {"in_app": True, "email": bool(prefs.channels_enabled.get("email")),
                                 "push": bool(prefs.channels_enabled.get("push"))},
        })

    def post(self, request):
        from . import contacts

        kind = request.data.get("kind") or "email"
        if kind == "push":
            c = contacts.register_push(account=request.user, token=request.data.get("token") or "",
                                       label=request.data.get("label") or "", channel_set=request.data.get("channel_set"),
                                       device=getattr(getattr(request, "auth_session", None), "device", None))
        else:
            c = contacts.add_email(account=request.user, address=request.data.get("address") or "",
                                   label=request.data.get("label") or "")
        return Response(contacts.contact_dict(c), status=status.HTTP_201_CREATED)


class ContactMethodDetailView(APIView):
    """POST {action: verify, code} | {action: resend}; DELETE removes."""

    def post(self, request, contact_id):
        from . import contacts
        from .models import ContactMethod

        action = request.data.get("action")
        if action == "verify":
            c = contacts.verify_email(account=request.user, contact_id=contact_id, code=request.data.get("code") or "")
        elif action == "resend":
            c = ContactMethod.objects.filter(id=contact_id, account=request.user, is_active=True).first()
            if c is None:
                from apps.platform.common.exceptions import PermissionDeniedError

                raise PermissionDeniedError("Not found.")
            contacts.send_code(c)
        else:
            raise ValidationPlatformError("Unknown action.")
        return Response(contacts.contact_dict(c))

    def delete(self, request, contact_id):
        from . import contacts

        contacts.remove(account=request.user, contact_id=contact_id)
        return Response(status=204)


class PushStatusView(APIView):
    """Whether phone notifications can be switched on yet (Batch 9.1). Until the push service is set up
    (the Firebase project file and PUSH_PROVIDER=expo), the apps show "Coming soon" and nothing leaves."""

    def get(self, request):
        from django.conf import settings

        return Response({"available": (getattr(settings, "PUSH_PROVIDER", "") or "") == "expo"})


class DeliveryHistoryView(APIView):
    """The console's delivery history (Batch 9.7): what was sent where and whether it arrived. Never the
    notice's contents: its area, the safe lock-screen line and the outcome only."""

    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def get(self, request):
        from apps.surfaces.console import name_of

        from .models import NotificationDelivery

        rows = (NotificationDelivery.objects.select_related("notification__recipient__person")
                .order_by("-created_at")[:200])
        return Response([{
            "id": str(d.id), "at": d.attempted_at or d.created_at, "channel": d.channel, "status": d.status,
            "error": (d.error or "")[:200], "to": name_of(d.notification.recipient),
            "department": d.notification.department, "preview": d.notification.locked_preview or "New notification",
        } for d in rows])


class RingsView(APIView):
    """What this person's phone rings for: the coming times, and the switch for one event or task."""

    def get(self, request):
        from . import rings

        return Response(rings.coming(account=request.user, family_group=resolve_family_group(request)))

    def post(self, request):
        from . import rings

        on = rings.choose(account=request.user, family_group=resolve_family_group(request), kind=str(request.data.get("type") or ""),
                          object_id=str(request.data.get("id") or ""), on=request.data.get("on") is True)
        return Response({"on": on})
