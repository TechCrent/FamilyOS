"use client";

/** The parts of a property, one level at a time: a building, its floors, their rooms. */
import { useOpenRecord } from "@/components/ui/ListDetail";
import { useCrumbList } from "@/components/ui/Crumbs";
import { CRUMB_LEVEL } from "@/lib/crumbs";
import { askForm } from "@/components/ui/ask";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { text, type FormValues } from "@/components/ui/FormDialog";
import { ErrorText } from "@/components/ui/ErrorText";
import { Pager, useLocalPages } from "@/components/ui/Pager";
import { addPayload, addProblem, likelyType, MOST_AT_ONCE, moveTargets, type AddForm, type Part, type PartLevel } from "@/lib/propertyParts";
import { useResource } from "@/lib/useApi";
import { PropertyItems } from "./PropertyItems";
import { call, msg, type Act, type Detail } from "./types";

const form = (v: FormValues): AddForm => ({ type: text(v, "type"), many: text(v, "how") === "many", name: text(v, "name"), count: text(v, "count"), first: text(v, "first") });

export function PropertyParts({ p, act }: { p: Detail; act: Act }) {
  // The part you are inside is in the address (?part=), so Back goes up one step and Refresh keeps the place.
  const [under, setUnder] = useOpenRecord("part");
  const { data: level, error, setData } = useResource<PartLevel>(`/properties/${p.id}/parts/${under ? `?under=${under}` : ""}`);
  const { setPage, ...view } = useLocalPages(level?.parts || []);
  const rows = view.results;
  // Each step down (building, floor, room) joins the trail; each one leaves to the step above it.
  const chain = [...(level?.path ?? []), ...(level?.here ? [level.here] : [])];
  useCrumbList(CRUMB_LEVEL.inner, chain.map((x, i) => ({ id: x.id, label: x.name, close: () => setUnder(i === 0 ? null : chain[i - 1].id) })), Boolean(under));

  async function send(path: string, method: string, body: object, done: string) {
    const next = await call<PartLevel>(`/${p.id}/parts/${path}`, method, body);
    if ((next.here?.id ?? null) === under) setData(next);
    else setUnder(next.here?.id ?? null);
    act(async () => undefined, done);
  }
  if (!level) return error ? <ErrorText>{msg(error)}</ErrorText> : <p className="muted">Loading…</p>;
  const here = level.here;

  function add() {
    void askForm({
      title: here ? `Add to ${here.name}` : "Add a part",
      submitLabel: "Add",
      fields: [
        { name: "type", label: "What is it?", type: "select", required: true, defaultValue: likelyType(level!), options: level!.types },
        { name: "how", label: "How many?", type: "select", required: true, defaultValue: "one", options: [{ value: "one", label: "One" }, { value: "many", label: "Several, numbered" }] },
        { name: "count", label: "How many", type: "number", min: 1, max: MOST_AT_ONCE, step: 1, when: (v) => v.how === "many" },
        { name: "first", label: "First number", type: "number", min: 0, step: 1, defaultValue: "1", when: (v) => v.how === "many" },
        { name: "name", label: "Name", type: "text", help: "For several, the word before the number. It can be left empty." },
      ],
      onSubmit: async (v) => {
        const problem = addProblem(form(v));
        if (problem) throw new Error(problem);
        await send("", "POST", addPayload(form(v), here?.id ?? null), "Added.");
      },
    });
  }
  function edit(part: Part) {
    void askForm({
      title: "Edit this part",
      submitLabel: "Save",
      fields: [
        { name: "name", label: "Name", type: "text", required: true, defaultValue: part.name },
        { name: "reference", label: "Number or code (optional)", type: "text", defaultValue: part.reference || "" },
        { name: "description", label: "Notes (optional)", type: "textarea", defaultValue: part.description || "" },
      ],
      onSubmit: (v) => send(`${part.id}/`, "PATCH", { name: text(v, "name"), reference: text(v, "reference"), description: text(v, "description") }, "Saved."),
    });
  }
  function move(part: Part) {
    const places = moveTargets(p.components || [], part);
    void askForm({
      title: `Move ${part.name}`,
      submitLabel: "Move",
      fields: [{ name: "parent", label: "Where to?", type: "select", required: true, options: [...(part.parent ? [{ value: "top", label: `${p.name} (not inside a building or floor)` }] : []), ...places.map((t) => ({ value: t.id, label: t.label }))] }],
      onSubmit: (v) => send(`${part.id}/move/`, "POST", { parent_id: text(v, "parent") === "top" ? null : text(v, "parent") }, "Moved."),
    });
  }
  function close(part: Part) {
    void askForm({
      title: `Close ${part.name}?`, intro: "Everything inside it closes too. What was recorded there is kept.", submitLabel: "Close it", destructive: true,
      fields: [{ name: "reason", label: "Why? (optional)", type: "textarea" }],
      onSubmit: (v) => send(`${part.id}/close/`, "POST", { reason: text(v, "reason") }, "Closed."),
    });
  }

  return (
    <section aria-label="Parts">
      <header className="detail-section-head">
        <h3>{here?.name || "Parts"}</h3>
        <span className="cluster">
          {level.can.add ? <Button type="button" size="small" variant="secondary" onClick={add}>Add</Button> : null}
          {here && (level.can.edit || level.can.move || level.can.close) ? (
            <ActionMenu actions={[
              { label: "Edit", hidden: !level.can.edit, onSelect: () => edit(here) },
              { label: "Move somewhere else", hidden: !level.can.move, onSelect: () => move(here) },
              { label: "Close it", hidden: !level.can.close, destructive: true, onSelect: () => close(here) },
            ]} />
          ) : null}
        </span>
      </header>
      {here ? <p className="muted small">{[here.type_label, here.reference, here.description].filter(Boolean).join(" · ")}</p> : null}
      {error ? <ErrorText>{msg(error)}</ErrorText> : null}
      {rows.length ? (
        <ul className="plain-list">
          {rows.map((c) => (
            <li key={c.id}>
              <Button type="button" variant="quiet" size="small" onClick={() => setUnder(c.id)}>{c.name}</Button>
              <span className="muted small">{[c.type_label, c.inside ? `${c.inside} inside` : null, c.reference].filter(Boolean).join(" · ")}</span>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">{here ? "Nothing inside." : "No parts recorded."}</p>}
      <Pager page={view} onChange={setPage} label="Parts pages" />
      <PropertyItems key={here?.id || "all"} p={p} part={here} act={act} />
    </section>
  );
}
