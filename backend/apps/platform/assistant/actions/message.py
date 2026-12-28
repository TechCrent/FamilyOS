"""Prepare a message (Change): sends nothing. Confirm opens the conversation with that person, the text filled in;
the person presses Send themselves (ADR 0004: the assistant never sends messages)."""

from __future__ import annotations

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

    def run(self, *, account, family_group, values) -> dict:
        from apps.departments.messaging.services import direct_conversation
        from apps.platform.identity.models import UserAccount

        other = UserAccount.objects.get(id=values["to"])
        conv = direct_conversation(account=account, family_group=family_group, other=other)
        return {"type": "Conversation", "id": str(conv.id), "label": f"Message to {display(other)}",
                "open": {"type": "Conversation", "id": str(conv.id), "draft": values["text"]}}
