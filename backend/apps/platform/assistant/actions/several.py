"""Several of the same thing on one card: people added to a property or a household, new family
members, contacts, shopping items, calendar events. One Confirm does them all or none, through the same address (or the
same calendar function) a single one uses, so every check a single one meets is met by each. The card lists each one."""

from __future__ import annotations

from dataclasses import replace

from apps.platform.common.exceptions import ValidationPlatformError

from ..changes import CHANGES, SEVERAL
from . import Action, ActionError, Field, Prepared, members
from .calendar import AddEvent
from .change import DETAIL, MakeChange

MOST = 20  # on one card, like several tasks; ask again for the rest
SEPARATOR = "|"  # between the details of one item: "name=Ama | relationship=cousin"


def _split(items, what: str) -> list[list[str]]:
    """Each item as its details, name=value. Two the same count once."""
    if not isinstance(items, (list, tuple)):
        raise ActionError(f"List the {what}.")
    out, seen = [], set()
    for line in items:
        parts = [p.strip() for p in str(line or "").split(SEPARATOR) if p.strip()]
        key = tuple(sorted(p.lower() for p in parts))
        if parts and key not in seen:
            seen.add(key)
            out.append(parts)
    if len(out) < 2:
        raise ActionError(f"For one, use the single card for it. Several needs at least two {what}.")
    if len(out) > MOST:
        raise ActionError(f"At most {MOST} on one card. Ask for the rest after.")
    return out


def _named(rows: list[tuple[str, str]]) -> str:
    return rows[0][1] if rows else "One of them"


# To correct one of them, each has the single card's own boxes, named "2:title" and labelled "2. Title". What all of
# them share is asked once.
KEEP = "keep"


def _own(n: int, f: Field) -> Field:
    return replace(f, name=f"{n}:{f.name}", label=f"{n}. {f.label}")


def _which(names: list[str]) -> list[Field]:
    """Leaving some out. Not offered for two: one alone has its own card."""
    ids = [str(n) for n in range(1, len(names) + 1)]
    return [Field(KEEP, "Which ones", ids, "many", tuple(zip(ids, names, strict=True)), required=True)] if len(names) > 2 else []


def _kept(inputs, count: int) -> list[tuple[int, dict]]:
    """(its place, what was said in its own boxes) for each one kept."""
    kept = inputs.get(KEEP) or [str(n) for n in range(1, count + 1)]
    if len(kept) < 2:
        raise ActionError("Keep at least two, or cancel this card.")
    return [(n - 1, {name.partition(":")[2]: v for name, v in inputs.items() if name.partition(":")[0] == str(n)})
            for n in range(1, count + 1) if str(n) in kept]


def _joined(details: list[str]) -> str:
    return f" {SEPARATOR} ".join(d.replace(SEPARATOR, "/") for d in details)


class MakeChanges(Action):
    code = "make_changes"
    label = "Make the same change for several"
    done = "Done"
    in_session = True

    def prepare(self, *, account, family_group, deps, change="", record="", part="", details=(), items=()) -> Prepared:
        code = str(change or "").strip()
        spec = CHANGES.get(code)
        if spec is None or code not in SEVERAL:
            raise ActionError(f"{code or 'That'} can't be done for several at once here. Use a single card for each.")
        pieces = _split(items, "people or items")
        single = MakeChange()
        made = [single.prepare(account=account, family_group=family_group, deps=deps, change=code, record=record, part=part,
                               details=[*(details or ()), *piece]) for piece in pieces]
        common = [r for r in made[0].rows if all(r in p.rows for p in made)]
        varying = [[r for r in p.rows if r not in common] for p in made]
        if not all(varying):
            raise ActionError("Each one needs something of its own, like a name.")
        names = [_named(v) for v in varying]
        if len({n.lower() for n in names}) < len(names):
            raise ActionError("Two of them are the same. Say each only once.")
        rows = common + [(str(i), "; ".join(f"{label}: {value}" if k else value for k, (label, value) in enumerate(v)))
                         for i, v in enumerate(varying, 1)]
        return Prepared(title=f"{spec.title.rstrip('?')} ({len(made)} at once)?",
                        rows=rows, label=spec.title.rstrip("?"), done=f"{spec.done}: {len(made)}", sensitive=spec.sensitive,
                        values={"change": code, "names": names, "each": [p.values for p in made]})

    def fields(self, *, account, family_group, deps, inputs, values, chosen=None) -> list[Field]:
        spec, each, single = CHANGES[values["change"]], values["each"], MakeChange()
        first = single.fields(account=account, family_group=family_group, deps=deps, inputs={}, chosen=chosen,
                              values={"change": values["change"], **each[0]})
        shared = {DETAIL + f.name for f in spec.fields if all(e["sent"].get(f.name) == each[0]["sent"].get(f.name) for e in each)}
        by_username = {a.username: str(a.id) for a in members(family_group)}
        own = [_own(n, single._field(f, e["sent"], {}, deps, e["id"], True, by_username))
               for n, e in enumerate(each, 1) for f in spec.fields if DETAIL + f.name not in shared]
        return [f for f in first if f.name in shared or not f.name.startswith(DETAIL)] + _which(values["names"]) + own

    def corrected(self, inputs, values) -> dict:
        single = MakeChange()
        whole = single.corrected({k: v for k, v in inputs.items() if k == "record" or k == "part" or k.startswith(DETAIL)}, values)
        return {**whole, "items": [_joined(single.corrected(own, values)["details"]) for _, own in _kept(inputs, len(values["each"]))]}

    def run(self, *, account, family_group, values, session=None) -> dict:
        if session is None:
            raise ActionError("This change is no longer available.")
        single, result = MakeChange(), {}
        for each, name in zip(values["each"], values["names"], strict=True):
            try:
                result = single.run(account=account, family_group=family_group, values={"change": values["change"], **each}, session=session)
            except ValidationPlatformError as exc:  # the card is undone as a whole (pending.py)
                raise ValidationPlatformError(f"Nothing was added. {name}: {exc}") from exc
        kept = {k: result[k] for k in ("announce", "area") if k in result}
        return {**kept, "label": f"{CHANGES[values['change']].done}: {len(values['each'])}"}


class AddEvents(Action):
    code = "add_events"
    label = "Add several calendar events"
    done = "Events added"

    def undo(self, *, account, family_group, result) -> None:
        for event_id in result.get("made", ()):
            AddEvent().undo(account=account, family_group=family_group, result={"id": event_id})

    def prepare(self, *, account, family_group, events=(), calendar="") -> Prepared:
        keys = {"title", "starts_at", "ends_at", "location", "description", "all_day", "calendar"}
        made, rows = [], []
        for n, piece in enumerate(_split(events, "events"), 1):
            kw: dict = {"calendar": calendar}
            for line in piece:
                name, sep, value = line.partition("=")
                name = name.strip()
                if not sep or name not in keys:
                    raise ActionError(f"Give each event as name=value, using {', '.join(sorted(keys))}.")
                kw[name] = value.strip().lower() in ("yes", "true") if name == "all_day" else value.strip()
            one = AddEvent().prepare(account=account, family_group=family_group, **kw)
            made.append(one)
            rows.append((str(n), "; ".join(f"{v}" for _, v in one.rows if v)))
        titles = [p.values["title"].lower() + p.values["starts_at"] for p in made]
        if len(set(titles)) < len(titles):
            raise ActionError("Two of them are the same. Say each only once.")
        return Prepared(title=f"Add these {len(made)} events?", rows=rows, values={"each": [p.values for p in made]})

    def fields(self, *, account, family_group, inputs, values) -> list[Field]:
        each = values["each"]
        found = [AddEvent().fields(account=account, family_group=family_group, inputs={}, values=v) for v in each]
        one_calendar = len({v["calendar_id"] for v in each}) == 1
        return ([f for f in found[0] if f.name == "calendar" and one_calendar] + _which([v["title"] for v in each])
                + [_own(n, replace(f, extra=f.extra or (f.name == "all_day" and f.value == "no")))
                   for n, fs in enumerate(found, 1) for f in fs if not (f.name == "calendar" and one_calendar)])

    def corrected(self, inputs, values) -> dict:
        events = []
        for i, own in _kept(inputs, len(values["each"])):
            said = AddEvent().corrected(own, values["each"][i])
            said["all_day"] = "yes" if said["all_day"] else ""
            events.append(_joined([f"{k}={v}" for k, v in said.items() if v]))
        return {"events": events, "calendar": inputs.get("calendar", "")}

    def run(self, *, account, family_group, values) -> dict:
        made = []
        for each in values["each"]:
            try:
                made.append(AddEvent().run(account=account, family_group=family_group, values=each))
            except ValidationPlatformError as exc:  # the card is undone as a whole (pending.py)
                raise ValidationPlatformError(f"No events were added. {each['title']}: {exc}") from exc
        return {"label": f"{len(made)} events added", "area": "calendar", "made": [m["id"] for m in made]}
