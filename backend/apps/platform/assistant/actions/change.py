"""One of the changes in changes.py: the card shows every detail in plain words, and Confirm sends exactly those to the
page's own address, in the person's own session (Change, or Sensitive for money and archiving)."""

from __future__ import annotations

import datetime
from decimal import Decimal, InvalidOperation

from .. import office
from ..changes import CHANGES, LISTS, PARTS, WHOSE, F, choices
from . import Action, ActionError, Field, Prepared, date, display, local, member_options, members, moment, options, text, when
from . import person as member
from .relationship import find_person, people_options

MAX_PAGES = 10  # of 50 records each, looking for one by name
SHOWN = 8


def _rows(deps, path: str, key: str = "", query: str = "") -> list[dict]:
    from ..tools import pages

    rows, n = [], 1
    while n <= MAX_PAGES:
        data = pages.read(deps, path, f"page_size=50&page={n}&{query}".rstrip("&"))
        if data is None:
            break
        rows += pages._records(data.get(key) if key and isinstance(data, dict) else data)[0]
        if not isinstance(data, dict) or n >= int(data.get("pages") or 1):
            break
        n += 1
    return rows


_TITLES = ("name", "title", "display_name", "counterpart_name", "tenant_name", "guest_name", "occupant", "occupant_name", "occupant_person_name", "programme_name", "user", "username",
           "species", "text", "purpose", "description", "provider_name", "provider", "kind_label", "category",
           "who", "counterparty", "plan", "lender", "body", "comment", "reason", "author")
_WHEN = ("starts_at", "due_date", "scheduled_on", "starts_on", "arrives_on", "at", "status", "reference")


def _title(row: dict) -> str:
    from ..tools.pages import _title

    if row.get("from_person_name"):
        return f"{row['from_person_name']}, {str(row['relationship_type']).replace('_', ' ')} of {row['to_person_name']}"
    return next((str(row[k])[:120] for k in _TITLES if row.get(k)), "") or _title(row, "")


def _named(rows: list[dict]) -> list[tuple[str, str]]:
    """(id, name) of each. Two of the same name are told apart by their date or status."""
    from collections import Counter

    titles = [(r, _title(r)) for r in rows if r.get("id")]
    many = Counter(t.lower() for _, t in titles)
    return [(str(r["id"]), t if many[t.lower()] < 2 else f"{t} ({', '.join(str(r[k])[:16] for k in _WHEN if r.get(k))})") for r, t in titles]


def _pick(rows: list[dict], said: str, what: str) -> tuple[str, str]:
    """(id, name) of the one record meant, by id or by words in its name. Never a guess."""
    said = " ".join(str(said or "").split())
    if not said:
        raise ActionError(f"Say which {what}.")
    named = _named(rows)
    found = [x for x in named if x[0] == said] or [x for x in named if x[1].lower() == said.lower()]
    if not found:
        found = [x for x in named if all(w in x[1].lower().replace("(", "") for w in said.lower().replace("(", "").replace(")", "").replace(",", " ").split())]
    if not found:
        raise ActionError(f"There's no {what} called {said} that this person can see.")
    if len(found) > 1:
        raise ActionError(f"More than one {what} matches: {', '.join(n for _, n in found[:SHOWN])}. Ask which one.")
    return found[0]


def _listed(deps, kind: str) -> list[dict]:
    """The records of one kind this person can choose from."""
    from ..rules import _never_read
    from ..tools import Row, _entry

    listing = LISTS[kind]
    rows = _rows(deps, listing.path, listing.key, listing.query)
    if listing.type:
        kept = {e.object_id for e in _never_read([_entry(Row(type=listing.type, id=str(r["id"]), title="", text=""))
                                                 for r in rows if r.get("id")])}
        rows = [r for r in rows if str(r.get("id")) in kept]
    return rows + [{"id": i, "name": n} for i, n in listing.also]


def _record(deps, kind: str, said: str) -> tuple[str, str]:
    for i, n in LISTS[kind].also:  # "Whole family", also said as family or everyone
        if " ".join(str(said or "").lower().split()) in {i, n.lower(), "everyone", "everybody", "the family", "the whole family"}:
            return i, n
    return _pick(_listed(deps, kind), said, LISTS[kind].what)


def _parts(deps, kind: str, record_id: str) -> tuple[list[dict], tuple[str, str] | None]:
    """(those to choose from, or the only one there can be)."""
    from ..tools import pages

    part = PARTS[kind]
    data = pages.read(deps, part.path.format(id=record_id))
    held = data.get(part.key) if part.key and isinstance(data, dict) else data
    if isinstance(held, dict) and held.get("id"):  # there is only ever one, such as how a task repeats
        return [], (str(held["id"]), _title(held) or str(held.get("frequency") or ""))
    rows = pages._records(held)[0] if held else []
    if part.inside:
        rows = [{**x, "id": f"{r['id']}/{part.inside}/{x['id']}"} for r in rows for x in r.get(part.inside) or []]
    return rows, None


def _part(deps, kind: str, record_id: str, said: str) -> tuple[str, str]:
    rows, only = _parts(deps, kind, record_id)
    return only or _pick(rows, said, PARTS[kind].what)


def _fund_rows(deps, fund_id: str, key: str) -> list[dict]:
    """A fund's accounts or categories. Money goes to a multi-account's places, so those are listed instead of it, and
    an account someone else keeps says who: what's recorded there waits for them."""
    from ..tools import pages

    rows = (pages.read(deps, f"finance/entities/{fund_id}/") or {}).get(key) or []
    if key != "accounts":
        return rows
    out = [{**p, "name": f"{a['name']}, {p['name']}"} for a in rows for p in (a.get("places") or [a]) if p is not a]
    out += [a for a in rows if not a.get("places")]
    return [{**a, "name": f"{a['name']} (kept by {a['keeper']['name']})"} if a.get("keeper") and not a.get("may_move") else a for a in out]


def _of_fund(deps, fund_id: str, key: str, said: str) -> tuple[str, str]:
    return _pick(_fund_rows(deps, fund_id, key), said, "account in that fund" if key == "accounts" else "category in that fund")


def _fund_options(deps, fund_id: str, key: str) -> tuple:
    return options(_named(_fund_rows(deps, fund_id, key))) if fund_id else ()


_FUND_KEYS = {"fund_account": "accounts", "fund_category": "categories"}
_KINDS = {"date": "date", "moment": "moment", "money": "number", "decimal": "number", "number": "number", "yes": "choice", "choice": "choice",
          "budget": "lines", "words": "lines", "people": "many", "accounts": "many", "person": "choice", "account": "choice"}
SHORT = 300  # a longer text gets a taller box
DETAIL = "detail:"  # before a detail's name, so it is never taken for the record or the part


def _split(value: str, by: str) -> list[str]:
    return [x.strip() for x in str(value).split(by) if x.strip()]


def _same_length(deps, event_id: str, starts_at: str) -> datetime.datetime | None:
    """When an event moved to `starts_at` ends if it lasts as long as before: moving only the start would stretch it.
    None for an all-day event, whose days are changed by date."""
    from apps.departments.calendars.services import get_event

    event, _, _ = get_event(account=deps.account, event_id=event_id, family_group=deps.family_group)
    if event.all_day:
        return None
    return datetime.datetime.fromisoformat(starts_at) + (event.ends_at - event.starts_at)


def _value(f: F, said: str, *, deps, record_id: str):
    """(what is sent, how the card says it)."""
    account, family_group = deps.account, deps.family_group
    who = dict(account=account, family_group=family_group)
    if f.kind == "choice":
        allowed = choices(f)
        key = said.strip().lower().replace(" ", "_").replace("-", "_")
        if key not in allowed:
            raise ActionError(f"{f.label} must be one of: {', '.join(allowed)}.")
        return key, allowed[key]
    if f.kind == "date":
        d = date(said, what=f.label.lower(), allow_past=True)
        return d.isoformat(), f"{d:%d %b %Y}".lstrip("0")
    if f.kind == "moment":
        m = moment(said, what=f.label.lower())
        return m.isoformat(), when(m)
    if f.kind in ("money", "decimal"):
        try:
            amount = Decimal(said.replace(",", ""))
        except InvalidOperation as exc:
            raise ActionError(f"{f.label} must be a number.") from exc
        if not amount.is_finite() or amount < 0:
            raise ActionError(f"{f.label} must be a number.")
        return str(amount), f"{amount:,}"
    if f.kind in ("number", "numbers"):
        try:
            numbers = [int(x) for x in _split(said, ",")]
        except ValueError as exc:
            raise ActionError(f"{f.label} must be a whole number.") from exc
        if not numbers or min(numbers) < 0 or (f.kind == "number" and len(numbers) > 1):
            raise ActionError(f"{f.label} must be a whole number.")
        return (numbers if f.kind == "numbers" else numbers[0]), ", ".join(str(n) for n in numbers)
    if f.kind == "budget":
        lines, shown = [], []
        for line in _split(said, ";"):
            name, _, amount = line.rpartition(":")
            category, name = _of_fund(deps, record_id, "categories", name)
            amount, words = _value(F(f.name, name, "money"), amount.strip(), deps=deps, record_id=record_id)
            lines.append({"category_id": category, "amount": amount})
            shown.append(f"{name}: {words}")
        return lines, "; ".join(shown)
    if f.kind == "yes":
        if said.strip().lower() not in {"yes", "true", "no", "false"}:
            raise ActionError(f"{f.label} must be yes or no.")
        yes = said.strip().lower() in {"yes", "true"}
        return yes, "Yes" if yes else "No"
    if f.kind == "words":
        items = [text(x, what=f.label.lower(), limit=255) for x in _split(said, ";")]
        return items, "; ".join(items)
    if f.kind == "person":
        p = find_person(name=said, **who)
        return str(p.id), p.display_name
    if f.kind == "people":
        found = [find_person(name=n, **who) for n in _split(said, ",")]
        return [str(p.id) for p in found], ", ".join(p.display_name for p in found)
    if f.kind in ("account", "accounts"):
        found = [member(name=n, **who) for n in ([said] if f.kind == "account" else _split(said, ","))]
        if any(a.is_console_holder for a in found):  # "me", from the console: it has tasks and chats for no one
            raise ActionError("Say which family member.")
        names = ", ".join(display(a) for a in found)
        return (found[0].username if f.kind == "account" else [a.username for a in found]), names
    if f.kind in ("fund_account", "fund_category"):
        return _of_fund(deps, record_id, "accounts" if f.kind == "fund_account" else "categories", said)
    if f.kind in LISTS:
        return _record(deps, f.kind, said)
    said = text(said, what=f.label.lower(), limit=f.limit)
    return said, said


class MakeChange(Action):
    code = "make_change"
    label = "Make a change"
    done = "Done"
    may_have_blanks = True
    in_session = True  # prepared from, and sent through, the person's own signed-in session

    def prepare(self, *, account, family_group, deps, change="", record="", part="", details=(), blanks=False) -> Prepared:
        spec = CHANGES.get(str(change or "").strip())
        if spec is None:
            raise ActionError("There's no such change. Look them up with changes_i_can_prepare first.")
        if spec.mine and office.is_console(account):
            raise ActionError("That's done by each person from their own phone.")
        given: dict[str, str] = {}
        for line in details or ():
            name, sep, value = str(line).partition("=")
            if not sep:
                raise ActionError("Give each detail as name=value.")
            if value.strip():
                given[name.strip()] = value.strip()
        known = {f.name for f in spec.fields}
        if extra := set(given) - known:
            raise ActionError(f"{', '.join(sorted(extra))} can't be set here. It takes: {', '.join(f.name for f in spec.fields)}.")
        missing = [f for f in spec.fields if f.required and f.name not in given]
        if missing and not blanks:
            raise ActionError(f"Still needed: {', '.join(f.name for f in missing)}. Ask the person; never make them up.")
        if spec.method == "PATCH" and not set(given) - {"reason"} and not any(f.default for f in spec.fields):
            raise ActionError("Say what should change.")
        rows: list[tuple[str, str]] = []
        record_id = ""
        if spec.on == "person":
            p = find_person(account=account, family_group=family_group, name=record)
            record_id, name = str(p.id), p.display_name
            rows.append(("Person", name))
        elif spec.on:
            record_id, name = _record(deps, spec.on, record)
            what = LISTS[spec.on].what
            rows.append((what[0].upper() + what[1:], name))
        item_id = ""
        if spec.part:
            item_id, name = _part(deps, spec.part, record_id, part)
            what = PARTS[spec.part].what
            rows.append((what[0].upper() + what[1:], name))
        sent: dict = {}
        for f in spec.fields:
            said = given.get(f.name) or (f.default() if callable(f.default) else f.default)
            if said == WHOSE:
                said = "family" if office.is_console(account) else "personal"
            if not said:
                continue
            sent[f.name], shown = _value(f, said, deps=deps, record_id=record_id)
            rows.append((f.label, shown))
        if change.strip() == "change_investment" and "return_value" in sent and "return_kind" not in sent:
            # A rate said as "% a year" is a yearly rate, even on a record saved as "% in total": set it, and show it on the card.
            sent["return_kind"] = "percent_year"
            rows.append(("The rate is", choices(next(f for f in spec.fields if f.name == "return_kind"))["percent_year"]))
        if change.strip() == "change_event" and "starts_at" in sent and "ends_at" not in sent:
            if ends := _same_length(deps, record_id, sent["starts_at"]):
                sent["ends_at"] = ends.isoformat()
                rows.append(("Ends", when(ends)))
        return Prepared(title=spec.title, rows=rows, label=spec.title.rstrip("?"), done=spec.done, sensitive=spec.sensitive,
                        missing=[f.label for f in missing],
                        values={"change": change.strip(), "id": record_id, "item": item_id, "sent": sent})

    def fields(self, *, account, family_group, deps, inputs, values, chosen=None) -> list[Field]:
        spec = CHANGES.get(values["change"])
        if spec is None:
            return []
        of_fund = any(f.kind in _FUND_KEYS or f.kind == "budget" for f in spec.fields)
        out, record_id = [], str((chosen or {}).get("record") or values["id"])
        same = record_id == values["id"]
        if spec.on:
            choose = (people_options(account=account, family_group=family_group) if spec.on == "person"
                      else options(_named(_listed(deps, spec.on))))
            what = "person" if spec.on == "person" else LISTS[spec.on].what
            out.append(Field("record", what[0].upper() + what[1:], record_id, "choice", choose, required=True, reload=bool(spec.part or of_fund)))
        if spec.part:
            rows, only = _parts(deps, spec.part, record_id)
            what = PARTS[spec.part].what
            out.append(Field("part", what[0].upper() + what[1:], values["item"] if same else only[0] if only else "", "choice",
                             options([only] if only else _named(rows)), required=True, depends=True))
        given = dict(str(line).partition("=")[::2] for line in inputs.get("details") or ())
        given = {k.strip(): v.strip() for k, v in given.items()}
        by_username = {a.username: str(a.id) for a in members(family_group)}
        return out + [self._field(f, values["sent"], given, deps, record_id, same, by_username) for f in spec.fields]

    @staticmethod
    def _field(f: F, sent: dict, given: dict, deps, record_id: str, same: bool, by_username: dict) -> Field:
        who = dict(account=deps.account, family_group=deps.family_group)
        kind = _KINDS.get(f.kind) or ("choice" if f.kind in LISTS or f.kind in _FUND_KEYS else "long" if f.kind == "text" and f.limit > SHORT else "text")
        value, choose = sent.get(f.name, ""), ()
        depends = f.kind in _FUND_KEYS or f.kind == "budget"
        if f.kind == "choice":
            choose = options(choices(f).items())
        elif f.kind == "yes":
            value, choose = ("" if value == "" else "yes" if value else "no"), (("yes", "Yes"), ("no", "No"))
        elif f.kind == "moment":
            value = local(value)
        elif f.kind == "numbers":
            value = ", ".join(str(n) for n in value or ())
        elif f.kind == "budget":
            value = _split(given.get(f.name, ""), ";") if same else []
        elif f.kind in ("person", "people"):
            choose = people_options(**who)
        elif f.kind == "account":
            value, choose = by_username.get(value, ""), member_options(deps.account, deps.family_group, me="" if office.is_console(deps.account) else "You")
        elif f.kind == "accounts":
            value = [by_username[u] for u in value or () if u in by_username]
            choose = member_options(deps.account, deps.family_group, me="" if office.is_console(deps.account) else "You")
        elif f.kind in _FUND_KEYS:
            value, choose = (value if same else ""), _fund_options(deps, record_id, _FUND_KEYS[f.kind])
        elif f.kind in LISTS:
            choose = options(_named(_listed(deps, f.kind)))
        if kind in ("many", "lines"):
            value = list(value or ())
        elif not isinstance(value, str):
            value = str(value)
        return Field(DETAIL + f.name, f.label, value, kind, choose, required=f.required, depends=depends,
                     extra=f.name not in sent and not f.required, money=f.kind == "money")

    def corrected(self, inputs, values) -> dict:
        spec = CHANGES[values["change"]]
        by = {f.name: "," if f.kind in ("people", "accounts") else ";" for f in spec.fields}
        details = []
        for name, value in inputs.items():
            if name.startswith(DETAIL) and value:
                name = name.removeprefix(DETAIL)
                details.append(f"{name}={by[name].join(value) if isinstance(value, list) else value}")
        return {"change": values["change"], "record": inputs.get("record", ""), "part": inputs.get("part", ""), "details": details}

    def run(self, *, account, family_group, values, session=None) -> dict:
        from types import SimpleNamespace

        from ..tools import pages

        spec = CHANGES.get(values["change"])
        if spec is None or session is None:
            raise ActionError("This change is no longer available.")
        sent = {**dict(spec.fixed), **values["sent"]}
        path = spec.path.format(id=values["id"], item=values["item"], **sent)
        sent = {k: v for k, v in sent.items() if f"{{{k}}}" not in spec.path}  # said in the address already
        body = spec.body(values["id"], values["item"], sent) if spec.body else sent
        deps = SimpleNamespace(account=account, family_group=family_group, session=session)
        return pages.send(deps, spec.method, path, body, area=spec.area)
