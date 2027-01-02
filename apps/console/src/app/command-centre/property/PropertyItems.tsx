"use client";

/** Furniture and equipment of a property, or of one building, floor or room, with room checks and templates. */
import { useState } from "react";
import { Eye, EyeOff } from "lucide-react";
import { askConfirm, askForm } from "@/components/ui/ask";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { ErrorText } from "@/components/ui/ErrorText";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { Pager } from "@/components/ui/Pager";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { TextField } from "@/components/ui/TextField";
import { formatDate, formatMoney, labelFor } from "@/lib/format";
import {
  checkRows, checkWords, EMPTY_ITEM, itemForm, itemMeta, itemPayload, itemProblem, itemsPage, itemsQuery, itemTitle, keepKinds, quantityProblem, templateRows, templateText, templateWords,
  type CheckStart, type Item, type ItemForm, type ItemList, type RoomCheck, type Template,
} from "@/lib/propertyItems";
import { partNames, roomsUnder, type Part } from "@/lib/propertyParts";
import { useResource } from "@/lib/useApi";
import { call, type Act, type Detail } from "./types";
import { useAmountsShown } from "@/lib/amountsShown";

const NOWHERE = { value: "none", label: "Not in a room" };
const OWNERS: { value: string; label: string }[] = [{ value: "property", label: "The property" }, { value: "other", label: "Someone else" }];

/** A field that wasn't shown keeps what the thing had. */
const formOf = (v: FormValues, before: ItemForm): ItemForm =>
  Object.fromEntries(Object.entries(before).map(([k, was]) => [k, k in v ? text(v, k) : was])) as ItemForm;

function itemFields(list: ItemList, before: ItemForm, item: Item | null, currency: string): FieldSpec[] {
  const own = !item?.appliance_id;
  const owners = OWNERS.some((o) => o.value === before.owner) ? OWNERS : [{ value: before.owner, label: item?.owner.label || labelFor(before.owner) }, ...OWNERS];
  return [
    ...(own ? [
      { name: "name", label: "What is it?", type: "text", required: true, defaultValue: before.name },
      { name: "quantity", label: "How many?", type: "number", required: true, min: 1, step: 1, defaultValue: before.quantity },
      { name: "category", label: "Kind", type: "select", required: true, defaultValue: before.category, options: list.categories.map((c) => ({ value: c, label: labelFor(c) })) },
    ] satisfies FieldSpec[] : []),
    { name: "condition", label: "Condition", type: "select", required: true, defaultValue: before.condition, options: list.conditions.filter((c) => item || c !== "missing").map((c) => ({ value: c, label: labelFor(c) })) },
    ...(own && (!item || item.can.owner) ? [
      { name: "owner", label: "Whose is it?", type: "select", required: true, defaultValue: before.owner, options: owners },
      { name: "ownerName", label: "Their name", type: "text", defaultValue: before.ownerName, when: (v: FormValues) => v.owner === "other" },
    ] satisfies FieldSpec[] : []),
    { name: "code", label: "Number or code (optional)", type: "text", defaultValue: before.code },
    ...(own ? [
      { name: "bought", label: "Bought on (optional)", type: "date", defaultValue: before.bought },
      { name: "warranty", label: "Warranty until (optional)", type: "date", defaultValue: before.warranty },
    ] satisfies FieldSpec[] : []),
    ...(!item || item.can.value ? [{ name: "value", label: "What it is worth (optional)", type: "money", currency, defaultValue: before.value, help: "This isn't counted as money spent." } satisfies FieldSpec] : []),
    { name: "notes", label: "Notes (optional)", type: "textarea", defaultValue: before.notes },
  ];
}

export function PropertyItems({ p, part, act }: { p: Detail; part: Part | null; act: Act }) {
  const [q, setQ] = useState("");
  const [state, setState] = useState("");
  const [page, setPage] = useState(1);
  const [checkPage, setCheckPage] = useState(1);
  const [shown, setShown] = useAmountsShown();
  const [templatesOpen, setTemplatesOpen] = useState(false);
  const base = `/properties/${p.id}`;
  const where = part?.id || null;
  const { data: list, error, reload } = useResource<ItemList>(`${base}/items/${itemsQuery({ part: where, q, condition: state === "gone" ? "" : state, gone: state === "gone" }, page)}`);
  const checks = useResource<{ results: RoomCheck[]; count: number; page: number; pages: number; page_size: number }>(`${base}/room-checks/?page=${checkPage}${where ? `&component=${where}` : ""}`);
  const cur = p.currency || "";
  const parts = p.components || [];

  async function send(path: string, method: string, body: object, done: string) {
    await call(`/${p.id}/${path}`, method, body);
    await Promise.all([reload(), checks.reload()]);
    act(async () => undefined, done);
  }
  if (!list) return error ? <ErrorText>Could not load the furniture.</ErrorText> : <p className="muted">Loading…</p>;
  const filtered = Boolean(q || state);

  function edit(item: Item | null) {
    const before = item ? itemForm(item) : EMPTY_ITEM;
    void askForm({
      title: item ? `Edit ${item.name}` : "Add furniture or equipment",
      submitLabel: item ? "Save" : "Add",
      fields: [
        ...(!item && parts.length ? [{ name: "room", label: "Where", type: "select", required: true, defaultValue: where || "none", options: [NOWHERE, ...partNames(parts)] } satisfies FieldSpec] : []),
        ...itemFields(list!, before, item, cur),
      ],
      onSubmit: async (v) => {
        const f = formOf(v, before);
        const problem = itemProblem(f);
        if (problem) throw new Error(problem);
        if (item) return send(`items/${item.id}/`, "PATCH", itemPayload(f, item), "Saved.");
        const room = text(v, "room");
        return send("items/", "POST", { ...itemPayload(f), component_id: room && room !== "none" ? room : null }, "Added.");
      },
    });
  }
  const howMany = (item: Item, label: string): FieldSpec[] => (item.quantity > 1 ? [{ name: "quantity", label, type: "number", required: true, min: 1, max: item.quantity, step: 1, defaultValue: item.quantity }] : []);
  const counted = (v: FormValues, item: Item) => {
    const n = item.quantity > 1 ? text(v, "quantity") : "1";
    const problem = quantityProblem(n, item.quantity);
    if (problem) throw new Error(problem);
    return Number(n);
  };
  function move(item: Item) {
    void askForm({
      title: `Move ${item.name}`, submitLabel: "Move",
      fields: [
        { name: "to", label: "Where to?", type: "select", required: true, options: [...(item.component ? [NOWHERE] : []), ...partNames(parts).filter((x) => x.value !== item.component?.id)] },
        ...howMany(item, `How many of the ${item.quantity}?`),
      ],
      onSubmit: async (v) => send(`items/${item.id}/move/`, "POST", { component_id: text(v, "to") === "none" ? null : text(v, "to"), quantity: counted(v, item) }, "Moved."),
    });
  }
  function gone(item: Item) {
    void askForm({
      title: `${item.name} is gone`, submitLabel: "Take it off the list", destructive: true,
      fields: [...howMany(item, "How many?"), { name: "reason", label: "What happened to it?", type: "text", required: true }],
      onSubmit: async (v) => send(`items/${item.id}/gone/`, "POST", { reason: text(v, "reason"), quantity: counted(v, item) }, "Done."),
    });
  }
  async function check() {
    if (!part) return;
    const start = await call<CheckStart>(`/${p.id}/room-checks/start/?component=${part.id}`).catch(() => null);
    if (!start?.items.length) {
      act(async () => { throw new Error(start ? "Nothing is listed in this room itself. Open a room inside it to check that one." : "Could not start the check. Try again."); });
      return;
    }
    void askForm({
      title: `Check ${part.name}`, submitLabel: "Save the check",
      fields: [
        ...start.items.map((i): FieldSpec => ({ name: `i_${i.item_id}`, label: itemTitle(i), type: "select", required: true, placeholder: "What did you find?", options: ["good", "worn", "broken", "missing"].map((c) => ({ value: c, label: labelFor(c) })) })),
        { name: "note", label: "Note (optional)", type: "textarea" },
      ],
      onSubmit: (v) => send("room-checks/", "POST", { component_id: part.id, rows: checkRows(Object.fromEntries(start.items.map((i) => [i.item_id, text(v, `i_${i.item_id}`)]))), note: text(v, "note") }, "Check saved."),
    });
  }

  return (
    <section aria-label="Furniture and equipment">
      <header className="detail-section-head">
        <h3>Furniture and equipment</h3>
        <span className="cluster">
          {list.items.some((i) => i.value) ? <Button type="button" variant="quiet" size="small" aria-pressed={shown} onClick={() => setShown((v) => !v)}>{shown ? <Eye size={16} aria-hidden /> : <EyeOff size={16} aria-hidden />} {shown ? "Hide amounts" : "Show amounts"}</Button> : null}
          {part && list.can.check && list.total ? <Button type="button" variant="quiet" size="small" onClick={() => void check()}>Check this room</Button> : null}
          {list.can.add || list.can.templates ? <Button type="button" variant="quiet" size="small" aria-expanded={templatesOpen} onClick={() => setTemplatesOpen((v) => !v)}>Room templates</Button> : null}
          {list.can.add ? <Button type="button" variant="secondary" size="small" onClick={() => edit(null)}>Add</Button> : null}
        </span>
      </header>
      {templatesOpen ? <Templates p={p} part={part} act={act} onUsed={reload} /> : null}
      {list.total > 5 || filtered ? (
        <div className="cluster">
          <TextField label="Search" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
          <SearchSelect aria-label="Condition" value={state} onChange={(e) => { setState(e.target.value); setPage(1); }}>
            <option value="">All conditions</option>
            {list.conditions.map((c) => <option key={c} value={c}>{labelFor(c)}</option>)}
            <option value="gone">With gone</option>
          </SearchSelect>
        </div>
      ) : null}
      {list.items.length ? (
        <ul className="plain-list">
          {list.items.map((i) => (
            <li key={i.id}>
              <span>
                <strong>{itemTitle(i)}</strong> <span className="muted small">{[itemMeta(i, where), i.code].filter(Boolean).join(" · ")}</span>
                {i.notes ? <span className="muted small block">{i.notes}</span> : null}
              </span>
              <span className="cluster">
                {i.value ? <span className="amount">{shown ? formatMoney(i.value, cur) : `${cur} *****`}</span> : null}
                {i.can.change || i.can.move || i.can.gone ? (
                  <ActionMenu actions={[
                    { label: "Edit", hidden: !i.can.change, onSelect: () => edit(i) },
                    { label: "Move", hidden: !i.can.move, onSelect: () => move(i) },
                    { label: "It is gone", hidden: !i.can.gone, destructive: true, onSelect: () => gone(i) },
                  ]} />
                ) : null}
              </span>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">{filtered ? "Nothing matches." : "Nothing here yet."}</p>}
      <Pager page={itemsPage(list)} onChange={setPage} label="Furniture pages" />
      {checks.data?.count ? (
        <>
          <h3>Room checks</h3>
          <ul className="plain-list">
            {checks.data.results.map((c) => (
              <li key={c.id}>
                <span>
                  <strong>{part ? checkWords(c) : `${c.component.name}: ${checkWords(c)}`}</strong> <span className="muted small">{[formatDate(c.checked_on), c.checked_by].filter(Boolean).join(" · ")}</span>
                  <span className="muted small block">{[c.rows.filter((r) => r.condition !== "good").map((r) => `${r.name}: ${r.condition}`).join(", "), c.note].filter(Boolean).join(" · ")}</span>
                </span>
              </li>
            ))}
          </ul>
          <Pager page={checks.data} onChange={setCheckPage} label="Room check pages" />
        </>
      ) : null}
    </section>
  );
}

function Templates({ p, part, act, onUsed }: { p: Detail; part: Part | null; act: Act; onUsed: () => Promise<void> }) {
  const { data, error, reload } = useResource<{ templates: Template[]; can: { change: boolean } }>(`/properties/${p.id}/room-templates/`);
  const rooms = roomsUnder(p.components || [], part?.id || null);
  if (!data) return error ? <ErrorText>Could not load the templates.</ErrorText> : <p className="muted">Loading…</p>;
  function edit(t: Template | null) {
    void askForm({
      title: t ? `Edit ${t.name}` : "New template", submitLabel: "Save",
      fields: [
        { name: "name", label: "Name", type: "text", required: true, defaultValue: t?.name || "" },
        { name: "rows", label: "What is in it", type: "textarea", required: true, defaultValue: t ? templateText(t.rows) : "", help: "One thing on each line, with its number first: 2 Lamp" },
      ],
      onSubmit: async (v) => {
        const { rows, problem } = templateRows(text(v, "rows"));
        if (problem) throw new Error(problem);
        await call(`/${p.id}/room-templates/${t ? `${t.id}/` : ""}`, t ? "PATCH" : "POST", { name: text(v, "name"), rows: keepKinds(rows, t?.rows || []) });
        await reload();
      },
    });
  }
  function fill(t: Template) {
    void askForm({
      title: `Put ${t.name} in rooms`, intro: "Only what a room is missing is added.", submitLabel: "Add",
      fields: rooms.map((r): FieldSpec => ({ name: `r_${r.value}`, label: r.label, type: "checkbox", defaultValue: rooms.length === 1 })),
      onSubmit: async (v) => {
        const ids = rooms.filter((r) => v[`r_${r.value}`] === true).map((r) => r.value);
        if (!ids.length) throw new Error("Choose at least one room.");
        const out = await call<{ items_added: number }>(`/${p.id}/room-templates/${t.id}/use/`, "POST", { component_ids: ids });
        await onUsed();
        act(async () => undefined, out.items_added ? `${out.items_added} added.` : "These rooms already have everything.");
      },
    });
  }
  async function remove(t: Template) {
    if (!(await askConfirm(`Delete ${t.name}? The furniture already in rooms stays.`, { confirmLabel: "Delete", destructive: true }))) return;
    act(async () => { await call(`/${p.id}/room-templates/${t.id}/`, "DELETE"); await reload(); }, "Deleted.");
  }
  return (
    <div>
      {data.templates.length ? (
        <ul className="plain-list">
          {data.templates.map((t) => (
            <li key={t.id}>
              <span><strong>{t.name}</strong> <span className="muted small">{templateWords(t.rows)}</span></span>
              <ActionMenu actions={[
                { label: "Put it in rooms", hidden: !rooms.length, onSelect: () => fill(t) },
                { label: "Edit", hidden: !data.can.change, onSelect: () => edit(t) },
                { label: "Delete", hidden: !data.can.change, destructive: true, onSelect: () => void remove(t) },
              ]} />
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">A template lists what a room should have, so many rooms can be filled at once.</p>}
      {data.can.change ? <Button type="button" variant="quiet" size="small" onClick={() => edit(null)}>New template</Button> : null}
    </div>
  );
}
