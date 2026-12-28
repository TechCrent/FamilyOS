"""One of the changes in changes.py: the card shows every detail in plain words, and Confirm sends exactly those to the
page's own address, in the person's own session (Change, or Sensitive for money and archiving)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from .. import office
from ..changes import CHANGES, LISTS, PARTS, WHOSE, F, choices
from . import Action, ActionError, Prepared, date, display, moment, text, when
from . import person as member
from .relationship import find_person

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


def _record(deps, kind: str, said: str) -> tuple[str, str]:
    from ..rules import _never_read
    from ..tools import Row, _entry

    listing = LISTS[kind]
    for i, n in listing.also:  # "Whole family", also said as family or everyone
        if " ".join(str(said or "").lower().split()) in {i, n.lower(), "everyone", "everybody", "the family", "the whole family"}:
            return i, n
    rows = _rows(deps, listing.path, listing.key, listing.query)
    if listing.type:
        kept = {e.object_id for e in _never_read([_entry(Row(type=listing.type, id=str(r["id"]), title="", text=""))
                                                 for r in rows if r.get("id")])}
        rows = [r for r in rows if str(r.get("id")) in kept]
    return _pick(rows + [{"id": i, "name": n} for i, n in listing.also], said, listing.what)


def _part(deps, kind: str, record_id: str, said: str) -> tuple[str, str]:
    from ..tools import pages

    part = PARTS[kind]
    data = pages.read(deps, part.path.format(id=record_id))
    held = data.get(part.key) if part.key and isinstance(data, dict) else data
    if isinstance(held, dict) and held.get("id"):  # there is only ever one, such as how a task repeats
        return str(held["id"]), _title(held) or str(held.get("frequency") or "")
    rows = pages._records(held)[0] if held else []
    if part.inside:
        rows = [{**x, "id": f"{r['id']}/{part.inside}/{x['id']}"} for r in rows for x in r.get(part.inside) or []]
    return _pick(rows, said, part.what)


def _of_fund(deps, fund_id: str, key: str, said: str) -> tuple[str, str]:
    from ..tools import pages

    data = pages.read(deps, f"finance/entities/{fund_id}/") or {}
    return _pick(data.get(key) or [], said, "account in that fund" if key == "accounts" else "category in that fund")


def _split(value: str, by: str) -> list[str]:
    return [x.strip() for x in str(value).split(by) if x.strip()]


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
    if f.kind == "money":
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
    in_session = True  # prepared from, and sent through, the person's own signed-in session

    def prepare(self, *, account, family_group, deps, change="", record="", part="", details=()) -> Prepared:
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
        missing = [f.name for f in spec.fields if f.required and f.name not in given]
        if missing:
            raise ActionError(f"Still needed: {', '.join(missing)}. Ask the person; never make them up.")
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
        return Prepared(title=spec.title, rows=rows, label=spec.title.rstrip("?"), done=spec.done, sensitive=spec.sensitive,
                        values={"change": change.strip(), "id": record_id, "item": item_id, "sent": sent})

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
