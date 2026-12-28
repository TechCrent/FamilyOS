from rest_framework import status as http
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.platform.authn.permissions import IsAuthenticatedAndUnlocked
from apps.platform.common.api.family_context import resolve_family_group
from apps.surfaces.permissions import ConsoleSurfaceOnly, FamilyAISurfaceOnly, FamilySurfaceOnly

from . import services

# The family app, the FamilyAI app linked to it (ADR 0005) and the console (ADR 0004 A13).
# Never Family Circle.
FAMILY_OR_CONSOLE = [IsAuthenticatedAndUnlocked, FamilySurfaceOnly | FamilyAISurfaceOnly | ConsoleSurfaceOnly]
# What FamilyAI has and the family app doesn't: background work, usage and questions kept for later. The console has
# them too (ADR 0004 A13). What needs the phone itself stays with FamilyAISurfaceOnly.
FAMILYAI_OR_CONSOLE = [IsAuthenticatedAndUnlocked, FamilyAISurfaceOnly | ConsoleSurfaceOnly]


class StatusView(APIView):
    permission_classes = FAMILY_OR_CONSOLE

    def get(self, request):
        fg = resolve_family_group(request)
        data = services.status(account=request.user, family_group=fg).as_dict()
        data["personal_enabled"] = services.personal_enabled(request.user, fg)
        from . import pending

        data["actions_enabled"] = pending.actions_allowed(request.user, fg)
        data["suggested"] = services.suggested_questions(request.query_params.get("area") or "", account=request.user,
                                                         family_group=fg)
        data["easy_mode"] = pending.easy_mode(request.user, fg)
        from . import allowance

        # Questions kept until usage refreshed, now ready to ask again.
        data["later"] = allowance.later(request.user, fg) if data["available"] else []
        # The person's first name, for FamilyAI's greeting.
        person = getattr(request.user, "person", None)
        data["first_name"] = (person.display_name.split() or [""])[0] if person else ""
        return Response(data)


class PersonalSettingView(APIView):
    """The switches in Me; in the console, only "Let FamilyAI do things"."""

    permission_classes = FAMILY_OR_CONSOLE

    def put(self, request):
        from . import pending

        fg = resolve_family_group(request)
        if "enabled" in request.data:
            services.set_personal(account=request.user, family_group=fg, enabled=bool(request.data.get("enabled")))
        if "actions_enabled" in request.data:
            pending.set_actions(account=request.user, family_group=fg, enabled=bool(request.data.get("actions_enabled")))
        if "easy_mode" in request.data:
            pending.set_easy_mode(account=request.user, family_group=fg, enabled=request.data.get("easy_mode") is True)
        st = services.status(account=request.user, family_group=fg)
        return Response({**st.as_dict(), "personal_enabled": services.personal_enabled(request.user, fg),
                         "actions_enabled": pending.actions_allowed(request.user, fg),
                         "easy_mode": pending.easy_mode(request.user, fg)})


class AboutView(APIView):
    """What "Ask about this" is about, by name, or null when they can't see it: then the question won't use it either."""

    permission_classes = FAMILY_OR_CONSOLE

    def get(self, request):
        _, about = services.page_context(account=request.user, family_group=resolve_family_group(request),
                                         context={"type": request.query_params.get("type"), "id": request.query_params.get("id")})
        return Response({"title": about.title if about else None})


class AskView(APIView):
    permission_classes = FAMILY_OR_CONSOLE

    def post(self, request):
        data = services.ask(account=request.user, family_group=resolve_family_group(request),
                            question=request.data.get("question") or "",
                            conversation_id=request.data.get("conversation") or None,
                            context=request.data.get("context") or None, phone=_in_familyai(request),
                            texts_allowed=request.data.get("texts_allowed") is True,
                            texts=request.data.get("texts"), texts_range=request.data.get("texts_range"),
                            calls_allowed=request.data.get("calls_allowed") is True,
                            calls=request.data.get("calls"), calls_query=request.data.get("calls_query"),
                            apps_allowed=request.data.get("apps_allowed") is True,
                            notifications_allowed=request.data.get("notifications_allowed") is True,
                            notifications=request.data.get("notifications"),
                            notifications_query=request.data.get("notifications_query"),
                            progress_id=request.data.get("progress") or None,
                            session=getattr(request, "auth_session", None), phone_name=request.data.get("phone_name") or "",
                            voice=str(request.data.get("voice") or ""))
        waiting = any(k in data for k in ("needs_texts", "needs_calls", "needs_notifications", "needs_unlock", "needs_voice"))
        if _in_familyai(request) and data.get("messages"):
            from . import allowance

            fg = resolve_family_group(request)
            data["usage_note"] = allowance.warn_once(request.user, fg)
        return Response(data, status=http.HTTP_200_OK if waiting else http.HTTP_201_CREATED)


def _uuid_or_none(value):
    from .rules import _uuid

    return str(value) if _uuid(value) else None


class MyUsageView(APIView):
    """FamilyAI's Settings, Usage: how much of their own share this person has left, and when it refreshes."""

    permission_classes = FAMILYAI_OR_CONSOLE

    def get(self, request):
        from . import allowance

        return Response(allowance.mine(account=request.user, family_group=resolve_family_group(request)))


class LaterView(APIView):
    """Keep a question until usage refreshes, with a reminder; or let it go."""

    permission_classes = FAMILYAI_OR_CONSOLE

    def post(self, request):
        from . import allowance

        return Response(allowance.keep_for_later(account=request.user, family_group=resolve_family_group(request),
                                                 question=request.data.get("question") or ""), status=http.HTTP_201_CREATED)

    def delete(self, request):
        from . import allowance

        allowance.forget_later(account=request.user, family_group=resolve_family_group(request),
                               reminder_id=_uuid_or_none(request.query_params.get("id")))
        return Response(status=http.HTTP_204_NO_CONTENT)


class JobCurrentView(APIView):
    """Background mode: the question being worked on, or the finished one not looked at yet."""

    permission_classes = FAMILYAI_OR_CONSOLE

    def get(self, request):
        from . import jobs

        return Response({"job": jobs.current(account=request.user, family_group=resolve_family_group(request))})


class JobView(APIView):
    permission_classes = FAMILYAI_OR_CONSOLE

    def get(self, request, job_id):
        from . import jobs

        return Response(jobs.get(account=request.user, family_group=resolve_family_group(request), job_id=job_id))


class JobDoView(APIView):
    """Start it, cancel it, or say the app has shown that it's ready."""

    permission_classes = FAMILYAI_OR_CONSOLE

    def post(self, request, job_id, what):
        from . import jobs

        do = {"start": jobs.start, "cancel": jobs.cancel, "seen": jobs.seen}[what]
        sent = {"texts": request.data.get("texts"), "texts_range": request.data.get("texts_range"),
                "session": getattr(request, "auth_session", None),
                "phone_name": request.data.get("phone_name") or ""} if what == "start" else {}
        return Response(do(account=request.user, family_group=resolve_family_group(request), job_id=job_id, **sent))


class ConsolePersonView(APIView):
    """The console blocks someone from FamilyAI, or sets their monthly limit."""

    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def put(self, request, account_id):
        from apps.platform.authn.policy import require_console_step_up

        from . import allowance

        require_console_step_up(request, "change who may use FamilyAI")
        return Response(allowance.set_person(account=request.user, family_group=resolve_family_group(request),
                                             person_account=account_id, blocked=request.data.get("blocked"),
                                             limit=request.data.get("monthly_limit_usd")))


class ExplainReportView(APIView):
    permission_classes = FAMILY_OR_CONSOLE

    def post(self, request, run_id):
        return Response(services.explain_report(account=request.user, family_group=resolve_family_group(request),
                                                run_id=run_id))


class LastConversationView(APIView):
    """The chat the console's mini assistant opens with."""

    permission_classes = FAMILY_OR_CONSOLE

    def get(self, request):
        return Response({"conversation": services.last_conversation(
            account=request.user, family_group=resolve_family_group(request),
            screen=services.screen_of({"screen": request.query_params.get("screen")}))})


class ConversationListView(APIView):
    permission_classes = FAMILY_OR_CONSOLE

    def get(self, request):
        return Response(services.list_conversations(account=request.user, family_group=resolve_family_group(request)))

    def delete(self, request):
        services.delete_all(account=request.user, family_group=resolve_family_group(request))
        return Response(status=http.HTTP_204_NO_CONTENT)


class ConversationView(APIView):
    permission_classes = FAMILY_OR_CONSOLE

    def get(self, request, conversation_id):
        return Response(services.get_conversation(account=request.user, family_group=resolve_family_group(request),
                                                  conversation_id=conversation_id))

    def delete(self, request, conversation_id):
        services.delete_conversation(account=request.user, family_group=resolve_family_group(request),
                                     conversation_id=conversation_id)
        return Response(status=http.HTTP_204_NO_CONTENT)


class PictureView(APIView):
    """A picture shown in one of your own chats, fetched by this server so its site never sees your device."""

    permission_classes = FAMILY_OR_CONSOLE

    def get(self, request, conversation_id, picture_id):
        from django.http import HttpResponse

        from . import web

        data, kind = web.picture(account=request.user, family_group=resolve_family_group(request),
                                 conversation_id=conversation_id, picture_id=str(picture_id))
        return HttpResponse(data, content_type=kind, headers={"Cache-Control": "private, max-age=86400",
                                                              "X-Content-Type-Options": "nosniff"})


class ConsoleSettingsView(APIView):
    """The console's Assistant page: the family switch, the monthly limit, usage and provider status."""

    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def get(self, request):
        return Response(services.console_settings(account=request.user, family_group=resolve_family_group(request)))

    def put(self, request):
        from apps.platform.authn.policy import require_console_step_up

        require_console_step_up(request, "change the assistant's settings")
        return Response(services.update_console_settings(
            account=request.user, family_group=resolve_family_group(request),
            enabled=request.data.get("enabled"), web_enabled=request.data.get("web_enabled"),
            monthly_cap_usd=request.data.get("monthly_cap_usd")))


class ConsoleUsageView(APIView):
    """Usage per person for one month: counts, tokens and cost, never what anyone asked."""

    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def get(self, request):
        return Response(services.usage(account=request.user, family_group=resolve_family_group(request),
                                       month=request.query_params.get("month") or ""))


class ConsoleProviderView(APIView):
    """The AI providers screen: a provider's trust, on/off and prices. Keys stay in the server's settings file."""

    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def put(self, request, code):
        from apps.platform.authn.policy import require_console_step_up

        require_console_step_up(request, "change an AI provider")
        d = request.data
        return Response(services.update_provider(
            account=request.user, family_group=resolve_family_group(request), code=code,
            trusted=d.get("trusted"), enabled=d.get("enabled"),
            price_in=d.get("price_in_per_million"), price_out=d.get("price_out_per_million")))


class ConsoleRouteView(APIView):
    """Which provider and model does a job."""

    permission_classes = [IsAuthenticatedAndUnlocked, ConsoleSurfaceOnly]

    def put(self, request, job):
        from apps.platform.authn.policy import require_console_step_up

        require_console_step_up(request, "change which AI does a job")
        d = request.data
        return Response(services.update_route(
            account=request.user, family_group=resolve_family_group(request), job=job,
            provider=d.get("provider") or "", model=d.get("model") or "", fallback=d.get("fallback") or None,
            fallback_model=d.get("fallback_model") or ""))



def _in_familyai(request) -> bool:
    return getattr(getattr(request, "auth_session", None), "surface", "") == "familyai"


class ActionListView(APIView):
    """Cards waiting for the person (stage 2)."""

    permission_classes = FAMILY_OR_CONSOLE

    def get(self, request):
        from . import pending

        return Response(pending.waiting(account=request.user, family_group=resolve_family_group(request),
                                        phone=_in_familyai(request)))


class ActionConfirmView(APIView):
    permission_classes = FAMILY_OR_CONSOLE

    def post(self, request, action_id):
        from . import pending

        d = request.data
        # In the FamilyAI app a Sensitive card may be confirmed with the fingerprint (ADR 0005, C7): the
        # server's one-time challenge signed with the phone's key. Checked here, before the card is touched.
        # On the web the passkey has already signed this very request (family_web/actions.py).
        fingerprint_ok = getattr(getattr(request, "auth_session", None), "surface", "") == "family_web"
        if d.get("signature") and _in_familyai(request):
            from apps.platform.authn import familyai

            # Signed for this card as shown, not for unlocking or another card.
            familyai.check_signed_challenge(request=request, signature=str(d.get("signature")),
                                              purpose=familyai.confirm_purpose(action_id, str(d.get("fingerprint") or "")))
            fingerprint_ok = True
        return Response(pending.confirm(account=request.user, family_group=resolve_family_group(request),
                                        action_id=action_id, shown_fingerprint=str(d.get("fingerprint") or ""),
                                        request=request, password=str(d.get("password") or ""),
                                        code=str(d.get("code") or ""), proven=fingerprint_ok,
                                        phone=_in_familyai(request)))


class ActionEditView(APIView):
    """Correct a detail on a waiting card (editing.py): what can be changed, then the card made again from it."""

    permission_classes = FAMILY_OR_CONSOLE

    def _who(self, request, action_id):
        return dict(account=request.user, family_group=resolve_family_group(request), action_id=action_id,
                    session=getattr(request, "auth_session", None), phone=_in_familyai(request))

    def get(self, request, action_id):
        from . import editing

        return Response(editing.fields(**self._who(request, action_id), chosen=request.query_params.dict()))

    def post(self, request, action_id):
        from . import editing

        return Response(editing.correct(**self._who(request, action_id), shown_fingerprint=str(request.data.get("fingerprint") or ""),
                                        given=request.data.get("values")))


class ActionPhoneResultView(APIView):
    """The FamilyAI app says how a phone action went (stage 3F), so the card and later answers can say it."""

    permission_classes = [IsAuthenticatedAndUnlocked, FamilyAISurfaceOnly]

    def post(self, request, action_id):
        from . import pending

        return Response(pending.phone_result(account=request.user, family_group=resolve_family_group(request),
                                             action_id=action_id, ok=request.data.get("ok") is True,
                                             note=str(request.data.get("note") or ""),
                                             by_person=request.data.get("by_person") is True))


class ProgressView(APIView):
    """What the assistant is doing for one of your questions, while it works (progress.py)."""

    permission_classes = FAMILY_OR_CONSOLE

    def get(self, request, progress_id):
        from . import progress

        return Response({"notes": progress.read(request.user, progress_id)})

    def delete(self, request, progress_id):
        """Stop: no more lookups for that question, and nothing of it is kept."""
        from . import progress

        progress.stop(request.user, progress_id)
        return Response(status=http.HTTP_204_NO_CONTENT)


class ActionAgentStepView(APIView):
    """Stage 7c: the FamilyAI app sends the screen and gets the next step of a confirmed "use an app" task."""

    permission_classes = [IsAuthenticatedAndUnlocked, FamilyAISurfaceOnly]

    def post(self, request, action_id):
        from . import use_apps

        fg = resolve_family_group(request)
        if request.data.get("stop") is True:
            return Response(use_apps.stop(account=request.user, family_group=fg, action_id=action_id,
                                          reason=str(request.data.get("reason") or "")))
        answer = request.data.get("answer")
        return Response(use_apps.step(account=request.user, family_group=fg, action_id=action_id,
                                      screen=request.data.get("screen"), outcome=str(request.data.get("outcome") or ""),
                                      answer=answer if answer in {"yes", "no", "waited"} else "",
                                      many=request.data.get("many") is True,
                                      timed=request.data.get("timed") is True,
                                      replayed=request.data.get("replayed")))


class ActionUndoView(APIView):
    """Take back something Easy mode just did."""

    permission_classes = FAMILY_OR_CONSOLE

    def post(self, request, action_id):
        from . import pending

        return Response(pending.undo(account=request.user, family_group=resolve_family_group(request),
                                     action_id=action_id))


class ActionCancelView(APIView):
    permission_classes = FAMILY_OR_CONSOLE

    def post(self, request, action_id):
        from . import pending

        return Response(pending.cancel(account=request.user, family_group=resolve_family_group(request),
                                       action_id=action_id))


# --- multi-step tasks and the activity history (stage 4): the person's own ---


class TaskView(APIView):
    permission_classes = FAMILY_OR_CONSOLE

    def get(self, request, task_id):
        from . import multistep

        return Response(multistep.get(account=request.user, family_group=resolve_family_group(request), task_id=task_id))

    def delete(self, request, task_id):
        from . import multistep

        multistep.delete(account=request.user, family_group=resolve_family_group(request), task_id=task_id)
        return Response(status=http.HTTP_204_NO_CONTENT)


class TaskEditView(APIView):
    """Correct the words of a plan that hasn't started, such as a name the voice got wrong."""

    permission_classes = FAMILY_OR_CONSOLE

    def post(self, request, task_id):
        from . import multistep

        return Response(multistep.correct(account=request.user, family_group=resolve_family_group(request), task_id=task_id,
                                          goal=request.data.get("goal"), steps=request.data.get("steps")))


class TaskStartView(APIView):
    permission_classes = FAMILY_OR_CONSOLE

    def post(self, request, task_id):
        from . import multistep

        return Response(multistep.start(account=request.user, family_group=resolve_family_group(request), task_id=task_id,
                                        session=getattr(request, "auth_session", None)))


class TaskCancelView(APIView):
    permission_classes = FAMILY_OR_CONSOLE

    def post(self, request, task_id):
        from . import multistep

        return Response(multistep.cancel(account=request.user, family_group=resolve_family_group(request), task_id=task_id))


class ActivityView(APIView):
    permission_classes = FAMILY_OR_CONSOLE

    def get(self, request):
        from . import multistep

        return Response(multistep.activity(account=request.user, family_group=resolve_family_group(request)))


class ActivityActionView(APIView):
    permission_classes = FAMILY_OR_CONSOLE

    def delete(self, request, action_id):
        from . import multistep

        multistep.delete_action(account=request.user, family_group=resolve_family_group(request), action_id=action_id)
        return Response(status=http.HTTP_204_NO_CONTENT)


class MemoryView(APIView):
    """Stage 5: the person's own memories. The console's are the office's, never a member's."""

    permission_classes = FAMILY_OR_CONSOLE

    def get(self, request):
        from . import memory

        fg = resolve_family_group(request)
        return Response({**memory.overview(account=request.user, family_group=fg),
                         "history": memory.history(account=request.user, family_group=fg)})

    def put(self, request):
        from . import memory

        return Response(memory.set_enabled(account=request.user, family_group=resolve_family_group(request),
                                           on=bool(request.data.get("enabled")),
                                           delete_all=bool(request.data.get("delete_all"))))

    def post(self, request):
        from . import memory

        fg = resolve_family_group(request)
        memory.add(account=request.user, family_group=fg, text=request.data.get("text") or "",
                   kind=request.data.get("kind") or "preference")
        return Response(memory.overview(account=request.user, family_group=fg), status=http.HTTP_201_CREATED)

    def delete(self, request):
        from . import memory

        fg = resolve_family_group(request)
        memory.forget_all(account=request.user, family_group=fg)
        return Response(memory.overview(account=request.user, family_group=fg))


class MemoryItemView(APIView):
    permission_classes = FAMILY_OR_CONSOLE

    def patch(self, request, memory_id):
        from . import memory

        return Response(memory.change(account=request.user, family_group=resolve_family_group(request),
                                      memory_id=memory_id, text=request.data.get("text") or ""))

    def delete(self, request, memory_id):
        from . import memory

        memory.forget(account=request.user, family_group=resolve_family_group(request), memory_id=memory_id)
        return Response(status=http.HTTP_204_NO_CONTENT)


class ProactiveView(APIView):
    """Stage 6: the daily briefing and reminder switches."""

    permission_classes = FAMILY_OR_CONSOLE

    def get(self, request):
        from . import proactive

        return Response(proactive.settings_for(account=request.user, family_group=resolve_family_group(request)))

    def put(self, request):
        from . import proactive

        return Response(proactive.update_settings(account=request.user, family_group=resolve_family_group(request),
                                                  data=request.data))


class BriefingView(APIView):
    """The latest briefing, or one by id (?id=), rechecked against what the person can see now."""

    permission_classes = FAMILY_OR_CONSOLE

    def get(self, request):
        from . import proactive

        if request.query_params.get("all"):
            return Response({"briefings": proactive.list_briefings(account=request.user, family_group=resolve_family_group(request))})
        found = proactive.get_briefing(account=request.user, family_group=resolve_family_group(request),
                                       briefing_id=request.query_params.get("id") or None)
        return Response({"briefing": found})


class RemindersView(APIView):
    permission_classes = FAMILY_OR_CONSOLE

    def get(self, request):
        from . import proactive

        return Response(proactive.list_reminders(account=request.user, family_group=resolve_family_group(request)))


class ReminderItemView(APIView):
    permission_classes = FAMILY_OR_CONSOLE

    def patch(self, request, reminder_id):
        """{"ring": true or false}: whether the phone rings for this one, in the app it was asked from."""
        from . import proactive

        return Response(proactive.set_ring(account=request.user, family_group=resolve_family_group(request),
                                           reminder_id=reminder_id, on=request.data.get("ring") is True,
                                           session=getattr(request, "auth_session", None)))

    def delete(self, request, reminder_id):
        from . import proactive

        return Response(proactive.cancel_reminder(account=request.user, family_group=resolve_family_group(request),
                                                  reminder_id=reminder_id))
