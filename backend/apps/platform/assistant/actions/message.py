"""Prepare a message (Change): sends nothing. Confirm opens the conversation with that person, the text filled in;
the person presses Send themselves (ADR 0004). In Easy mode it is sent at once, with Undo."""

from __future__ import annotations

from dataclasses import replace

from . import Action, ActionError, Field, Prepared, display, member_options, person, text


class PrepareMessage(Action):
    code = "prepare_message"
    label = "Prepare a message"
    done = "Message ready to send"

    def prepare(self, *, account, family_group, to="", text_="", **kw) -> Prepared:
        body = text(text_ or kw.get("message", ""), what="message", limit=2000)
        other = person(account=account, family_group=family_group, name=to)
        if other.id == account.id:
            raise ActionError("Say who the message is for.")
        return Prepared(title="Prepare this message?", values={"to": str(other.id), "text": body},
                        rows=[("To", display(other)), ("Message", body),
                              ("Note", "Nothing is sent. The conversation opens with this text, and you press Send.")])

    def fields(self, *, account, family_group, inputs, values) -> list[Field]:
        return [Field("to", "To", values["to"], "choice", member_options(account, family_group, me=""), required=True),
                Field("text_", "Message", values["text"], "long", required=True)]

    def in_easy_mode(self, prepared: Prepared) -> Prepared:
        return replace(prepared, title="Send this message?", label="Send a message", done="Message sent",
                       rows=[r for r in prepared.rows if r[0] != "Note"])

    def finish(self, *, account, family_group, values, key: str) -> dict:
        from apps.departments.messaging.services import membership, send_message

        other, conv = self._conversation(account, family_group, values)
        sent = send_message(account=account, conversation=conv, body=values["text"], client_id=f"assistant-{key}",
                            member=membership(account=account, conversation=conv))
        return {"type": "Conversation", "id": str(conv.id), "label": f"Message to {display(other)}", "message": str(sent.id)}

    def undo(self, *, account, family_group, result) -> None:
        from apps.departments.messaging.features import retract_message
        from apps.departments.messaging.models import Message
        from apps.departments.messaging.services import membership

        sent = Message.objects.select_related("conversation").filter(id=result.get("message") or None, author=account).first()
        if sent is None:
            raise ActionError("This can't be undone here.")
        retract_message(account=account, conversation=sent.conversation, message=sent,
                        member=membership(account=account, conversation=sent.conversation))

    @staticmethod
    def _conversation(account, family_group, values):
        from apps.departments.messaging.services import direct_conversation
        from apps.platform.identity.models import UserAccount

        other = UserAccount.objects.get(id=values["to"])
        return other, direct_conversation(account=account, family_group=family_group, other=other)

    def run(self, *, account, family_group, values) -> dict:
        other, conv = self._conversation(account, family_group, values)
        return {"type": "Conversation", "id": str(conv.id), "label": f"Message to {display(other)}",
                "open": {"type": "Conversation", "id": str(conv.id), "draft": values["text"]}}
