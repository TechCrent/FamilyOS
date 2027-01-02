"use client";

/** Building work: the projects, then one project with its stages, costs and payments. The console plans and asks; it never pays. */
import { useState } from "react";
import { useOpenRecord } from "@/components/ui/ListDetail";
import { useCrumb } from "@/components/ui/Crumbs";
import { CRUMB_LEVEL } from "@/lib/crumbs";
import { Eye, EyeOff } from "lucide-react";
import { askForm } from "@/components/ui/ask";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { ErrorText } from "@/components/ui/ErrorText";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { chargeField, chargeToSend } from "../finance/charges";
import { Pager } from "@/components/ui/Pager";
import { Status } from "@/components/ui/Status";
import { RecordDocuments } from "@/components/RecordDocuments";
import { PlaceNotes } from "@/components/place/PlaceKit";
import { figureLines, optionalMoney, overBudget, paymentProblem, paymentTone, statusAction, type BuildCost, type BuildFigures, type BuildList, type BuildPayment, type BuildProject, type BuildStage } from "@/lib/building";
import { hideAmount, toneClass, toned } from "@/lib/deals";
import { formatDate, statusTone } from "@/lib/format";
import { partNames } from "@/lib/propertyParts";
import { api, useResource } from "@/lib/useApi";
import { call, type Act, type Detail } from "./types";
import { useAmountsShown } from "@/lib/amountsShown";

const TYPED = "typed";
type Papers = { documents: { document: { id: string; title: string } }[] };
const dates = (a: string | null, b: string | null) => (a || b ? [a ? formatDate(a) : null, b ? `to ${formatDate(b)}` : null].filter(Boolean).join(" ") : null);
const today = () => new Date().toISOString().slice(0, 10);
type Show = (value: string | null, currency: string, tone?: "out" | "move") => React.ReactNode;

export function BuildingWork({ p, act }: { p: Detail; act: Act }) {
  const [page, setPage] = useState(1);
  // The open project is in the address (?project=), so Back, Refresh and the trail at the top find it.
  const [openId, setOpenId] = useOpenRecord("project");
  const [shown, setShown] = useAmountsShown();
  const base = `/properties/${p.id}/building/`;
  const list = useResource<BuildList>(`${base}?page=${page}`);
  const one = useResource<BuildProject>(openId ? `${base}${openId}/` : null);
  useCrumb(CRUMB_LEVEL.inner, openId ? one.data?.name : null, () => setOpenId(null));

  const show: Show = (value, currency, tone = "move") => {
    const words = toned(value, currency, tone);
    return <strong className={`num ${shown ? toneClass(tone) : ""}`}>{shown || value === null ? words : hideAmount(words)}</strong>;
  };
  async function send(path: string, method: string, body: object, done?: string): Promise<BuildProject> {
    const next = await call<BuildProject>(`/${p.id}/building/${path}`, method, body);
    if (openId === next.id) one.setData(next);
    else setOpenId(next.id);
    await list.reload();
    act(async () => undefined, done);
    return next;
  }
  const eye = <Button type="button" variant="quiet" size="small" aria-pressed={shown} onClick={() => setShown((v) => !v)}>{shown ? <Eye size={16} aria-hidden /> : <EyeOff size={16} aria-hidden />} {shown ? "Hide amounts" : "Show amounts"}</Button>;

  if (openId) {
    if (!one.data) return one.error ? <ErrorText>Could not open the project.</ErrorText> : <p className="muted">Loading…</p>;
    return <Project key={one.data.id} p={p} project={one.data} show={show} eye={eye} send={send} reload={() => { void one.reload(); void list.reload(); }} />;
  }
  const l = list.data;
  if (!l) return list.error ? <ErrorText>Could not load the building work.</ErrorText> : <p className="muted">Loading…</p>;
  function add() {
    void askForm({
      title: "New building work", submitLabel: "Add",
      fields: [
        ...planFields(null),
        ...(p.components?.length ? [{ name: "part", label: "Where", type: "select", defaultValue: "", options: [{ value: "", label: "The whole property" }, ...partNames(p.components)] } satisfies FieldSpec] : []),
        ...(l!.can.set_limit ? [{ name: "limit", label: "Limit", type: "money", currency: l!.currency, defaultValue: l!.default_limit || "", help: "Set it for the whole job. Once the whole project's costs come to more than this, each new cost needs a yes from another adult. A higher limit needs a yes too." } satisfies FieldSpec] : []),
      ],
      onSubmit: (v) => send("", "POST", { ...plan(v), component_id: text(v, "part") || null, ...(text(v, "limit") ? { limit: text(v, "limit") } : {}) }, "Added."),
    });
  }
  return (
    <section aria-label="Building work">
      <header className="detail-section-head">
        <h3>Building work</h3>
        <span className="cluster">{l.spent?.length ? eye : null}{l.can.add ? <Button type="button" variant="secondary" size="small" onClick={add}>Add</Button> : null}</span>
      </header>
      {l.spent?.length ? <ul className="plain-list">{l.spent.map((s) => <li key={s.currency}><span>Spent on building</span>{show(s.amount, s.currency, "out")}</li>)}</ul> : null}
      {l.projects.length ? (
        <ul className="plain-list">
          {l.projects.map((x) => (
            <li key={x.id}>
              <Button type="button" variant="quiet" size="small" onClick={() => setOpenId(x.id)}>{x.name}</Button>
              <span className="cluster"><span className="muted small">{[x.component?.name, x.stages.length === 1 ? "1 stage" : `${x.stages.length} stages`].filter(Boolean).join(" · ")}</span><Status tone={statusTone(x.status)}>{x.status_label}</Status></span>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">No building work.</p>}
      <Pager page={{ count: l.total, page: l.page, page_size: l.page_size, pages: Math.max(1, Math.ceil(l.total / l.page_size)) }} onChange={setPage} label="Building work pages" />
    </section>
  );
}

function planFields(x: { name: string; starts_on: string | null; ends_on: string | null; notes: string } | null, label = "What is being built?"): FieldSpec[] {
  return [
    { name: "name", label, type: "text", required: true, defaultValue: x?.name || "" },
    { name: "starts_on", label: "Starts (optional)", type: "date", defaultValue: x?.starts_on || "" },
    { name: "ends_on", label: "Should end (optional)", type: "date", defaultValue: x?.ends_on || "" },
    { name: "notes", label: "Notes (optional)", type: "textarea", defaultValue: x?.notes || "" },
  ];
}
const plan = (v: FormValues) => ({ name: text(v, "name"), starts_on: text(v, "starts_on") || null, ends_on: text(v, "ends_on") || null, notes: text(v, "notes") });

function Figures({ f, currency, show, limit }: { f: BuildFigures | null; currency: string; show: Show; limit?: string | null }) {
  if (!f) return null;
  return (
    <>
      <ul className="plain-list">
        {figureLines(f).map((l) => <li key={l.label}><span>{l.label}</span>{show(l.value, currency, l.paid ? "out" : "move")}</li>)}
        {limit ? <li><span>Limit</span>{show(limit, currency)}</li> : null}
      </ul>
      {overBudget(f) ? <ErrorText>The agreed costs are above the budget.</ErrorText> : null}
    </>
  );
}

type Send = (path: string, method: string, body: object, done?: string) => Promise<BuildProject>;

function Project({ p, project, show, eye, send, reload }: { p: Detail; project: BuildProject; show: Show; eye: React.ReactNode; send: Send; reload: () => void }) {
  const cur = project.currency;
  const contractors = useResource<{ id: string; name: string; status: string }[]>("/properties/contractors/");
  const known = (Array.isArray(contractors.data) ? contractors.data : []).filter((c) => c.status === "active").map((c) => ({ value: c.id, label: c.name }));
  const papers = useResource<Papers>(`/documents/records/Property/${p.id}/`);
  /** The project's own papers first, asked for now since one may just have been added, then the property's; one attached to both shows once. */
  async function paperChoices() {
    const own = await api<Papers>(`/documents/records/BuildProject/${project.id}/`).catch(() => ({ documents: [] }) as Papers);
    const all = [...own.documents, ...(papers.data?.documents || [])].map((d) => ({ value: d.document.id, label: d.document.title }));
    return all.filter((d, i) => all.findIndex((x) => x.value === d.value) === i);
  }

  function edit() {
    void askForm({ title: "Edit the project", submitLabel: "Save", fields: planFields(project), onSubmit: (v) => send(`${project.id}/`, "PATCH", plan(v), "Saved.") });
  }
  function limit() {
    void askForm({
      title: "Change the limit", submitLabel: "Save", intro: "Once the whole project's costs come to more than this, each new cost needs a yes from another adult.",
      fields: [{ name: "limit", label: "Limit", type: "money", currency: cur, required: true, defaultValue: project.limit || "" }],
      onSubmit: (v) => send(`${project.id}/`, "PATCH", { limit: text(v, "limit") }, "Done."),
    });
  }
  function stageForm(s: BuildStage | null) {
    void askForm({
      title: s ? `Edit ${s.name}` : "Add a stage", submitLabel: s ? "Save" : "Add",
      fields: [
        ...planFields(s, "Stage"),
        { name: "budget", label: "Budget (optional)", type: "money", currency: cur, defaultValue: s?.budget || "" },
        ...(known.length ? [{ name: "contractor", label: "Contractor (optional)", type: "select", defaultValue: s?.contractor?.id || "", options: [{ value: "", label: "Nobody yet" }, ...(s?.contractor && !known.some((c) => c.value === s.contractor!.id) ? [{ value: s.contractor.id, label: s.contractor.name }] : []), ...known] } satisfies FieldSpec] : []),
      ],
      onSubmit: async (v) => {
        const problem = optionalMoney(text(v, "budget"));
        if (problem) throw new Error(problem);
        await send(s ? `stages/${s.id}/` : `${project.id}/stages/`, s ? "PATCH" : "POST", { ...plan(v), budget: text(v, "budget") || null, ...(known.length && text(v, "contractor") !== (s?.contractor?.id || "") ? { contractor_id: text(v, "contractor") || null } : {}) }, s ? "Saved." : "Added.");
      },
    });
  }
  async function addCost(s: BuildStage) {
    const docs = await paperChoices();
    void askForm({
      title: `Add a cost to ${s.name}`, submitLabel: "Add",
      fields: [
        { name: "what", label: "What is it for?", type: "text", required: true },
        { name: "amount", label: "Agreed price", type: "money", currency: cur, required: true },
        { name: "contractor", label: "Contractor", type: "select", defaultValue: known.find((c) => c.value === s.contractor?.id)?.value || "", options: [{ value: "", label: "Nobody named" }, ...known, { value: TYPED, label: "Someone else" }] },
        { name: "contractor_name", label: "Their name", type: "text", when: (v) => v.contractor === TYPED },
        ...(docs.length ? [{ name: "paper", label: "Quote or contract (optional)", type: "select", defaultValue: "", options: [{ value: "", label: "None" }, ...docs] } satisfies FieldSpec] : []),
      ],
      onSubmit: async (v) => {
        const problem = paymentProblem(text(v, "amount"), null, cur);
        if (problem) throw new Error(problem);
        const who = text(v, "contractor");
        await send(`stages/${s.id}/costs/`, "POST", {
          what: text(v, "what"), amount: text(v, "amount"), ...(who === TYPED ? { contractor_name: text(v, "contractor_name") } : who ? { contractor_id: who } : {}), ...(text(v, "paper") ? { document_id: text(v, "paper") } : {}),
        }, "Added.");
      },
    });
  }
  function pay(c: BuildCost, asked?: BuildPayment) {
    const pays = Boolean(asked || c.can.pay);
    void askForm({
      title: pays ? "Record the payment" : "Ask for it to be paid", submitLabel: pays ? "Record" : "Ask",
      fields: [
        ...(asked ? [] : [{ name: "amount", label: "Amount", type: "money", currency: cur, required: true } satisfies FieldSpec]),
        ...(pays ? [
          { name: "date", label: "Paid on", type: "date", required: true, defaultValue: today(), max: today() },
          { name: "account", label: "From which account?", type: "select", required: true, options: project.pay_accounts.map((a) => ({ value: a.id, label: a.waiting_for ? `${a.name} (${a.waiting_for} confirms it)` : a.name })) },
        ] satisfies FieldSpec[] : []),
        ...(asked ? [] : [{ name: "note", label: "Note (optional)", type: "text" } satisfies FieldSpec]),
        ...(pays ? [chargeField({ account: (v) => text(v, "account"), amount: (v) => (asked ? asked.amount : text(v, "amount")), currency: cur })] : []),
      ],
      onSubmit: async (v) => {
        const problem = asked ? null : paymentProblem(text(v, "amount"), c.left, cur);
        if (problem) throw new Error(problem);
        await send(asked ? `payments/${asked.id}/pay/` : `costs/${c.id}/pay/`, "POST", {
          ...(asked ? {} : { amount: text(v, "amount"), note: text(v, "note") }), ...(pays ? { date: text(v, "date"), account_id: text(v, "account"), ...chargeToSend(v, text(v, "account")) } : {}),
        }, pays ? "Recorded." : "Asked for.");
      },
    });
  }
  const why = (title: string, path: string, submitLabel: string, done: string) => void askForm({
    title, submitLabel, destructive: true, fields: [{ name: "reason", label: "Why?", type: "textarea", required: true }],
    onSubmit: (v) => send(path, "POST", { reason: text(v, "reason") }, done),
  });
  const sure = (title: string, intro: string | undefined, path: string, method: string, body: object, submitLabel: string, done: string) => void askForm({ title, intro, submitLabel, fields: [], onSubmit: () => send(path, method, body, done) });

  return (
    <section aria-label={project.name}>
      <header className="detail-section-head">
        <h3>{project.name}</h3>
        <span className="cluster">
          <Status tone={statusTone(project.status)}>{project.status_label}</Status>
          {project.figures ? eye : null}
          <ActionMenu actions={[
            { label: "Edit", hidden: !project.can.edit, onSelect: edit },
            { label: "Change the limit", hidden: !project.can.set_limit, onSelect: limit },
            ...project.can.statuses.map((s) => ({ label: statusAction(project, s), destructive: s === "stopped", onSelect: () => sure(`${statusAction(project, s)}?`, undefined, `${project.id}/`, "PATCH", { status: s }, statusAction(project, s), "Saved.") })),
          ]} />
        </span>
      </header>
      <p className="muted small">{[project.component?.name, dates(project.starts_on, project.ends_on), project.notes].filter(Boolean).join(" · ")}</p>
      <Figures f={project.figures} currency={cur} show={show} limit={project.limit} />
      {project.linked ? <p className="muted small">Counted once, with {project.investment?.name || (project.loan ? `the loan ${project.loan.reference}` : "its investment or loan")}.</p> : null}
      {project.limit_request ? <PlaceNotes x={{ request: project.limit_request }} reload={reload} /> : null}
      <header className="detail-section-head">
        <h3>Stages</h3>
        {project.can.add_stage ? <Button type="button" variant="secondary" size="small" onClick={() => stageForm(null)}>Add a stage</Button> : null}
      </header>
      {!project.stages.length ? <p className="empty-line">No stages yet.</p> : null}
      {project.stages.map((s) => (
        <details key={s.id} open={project.stages.length === 1 || undefined}>
          <summary><strong>{s.name}</strong> <span className="muted small">{[s.status_label, s.contractor?.name, dates(s.starts_on, s.ends_on)].filter(Boolean).join(" · ")}</span></summary>
          <span className="cluster">
            {s.can.add_cost ? <Button type="button" variant="secondary" size="small" onClick={() => void addCost(s)}>Add a cost</Button> : null}
            {s.can.edit ? (
              <ActionMenu actions={[
                { label: "Edit the stage", onSelect: () => stageForm(s) },
                ...(["waiting", "going", "done"] as const).filter((x) => x !== s.status).map((x) => {
                  const label = x === "done" ? "It is finished" : x === "going" ? "Work has started" : "It hasn't started";
                  return { label, onSelect: () => sure(`${label}?`, undefined, `stages/${s.id}/`, "PATCH", { status: x }, "Save", "Saved.") };
                }),
              ]} />
            ) : null}
          </span>
          {s.notes ? <p>{s.notes}</p> : null}
          <Figures f={s.figures} currency={cur} show={show} />
          {s.costs.length ? (
            <ul className="plain-list">
              {s.costs.map((c) => (
                <li key={c.id}>
                  <span>
                    <strong>{c.what}</strong> <span className="muted small">{[c.contractor.name, c.status_label, c.reason].filter(Boolean).join(" · ")}</span>
                    {c.request && c.status === "waiting" ? <PlaceNotes x={{ request: c.request }} reload={reload} /> : null}
                    {c.payments.map((x) => (
                      <span key={x.id} className="cluster">
                        <span className="muted small">{[x.state_label, formatDate(x.date), x.waiting_for ? `waiting for ${x.waiting_for}` : null, x.note, x.reason].filter(Boolean).join(" · ")}</span>
                        {show(x.amount, cur, paymentTone(x))}
                        {x.can.pay ? <Button type="button" variant="secondary" size="small" onClick={() => pay(c, x)}>Pay it</Button> : null}
                        {x.can.decline ? <Button type="button" variant="quiet" size="small" onClick={() => why("Don't pay it", `payments/${x.id}/decline/`, "Send", "They've been told.")}>Don&apos;t pay it</Button> : null}
                        {x.can.withdraw ? <Button type="button" variant="quiet" size="small" onClick={() => sure("Take it back?", undefined, `payments/${x.id}/withdraw/`, "POST", {}, "Take it back", "Taken back.")}>Take it back</Button> : null}
                        {x.can.undo ? <Button type="button" variant="quiet" size="small" onClick={() => why("Undo this payment?", `payments/${x.id}/undo/`, "Undo it", "Undone.")}>Undo it</Button> : null}
                      </span>
                    ))}
                  </span>
                  <span className="cluster">
                    {show(c.amount, cur)}
                    {c.can.pay || c.can.ask ? <Button type="button" variant="secondary" size="small" onClick={() => pay(c)}>{c.can.pay ? "Pay" : "Ask for payment"}</Button> : null}
                    {c.can.close || c.can.withdraw ? (
                      <ActionMenu actions={[
                        { label: "Nothing more to pay", hidden: !c.can.close, onSelect: () => sure(`Close ${c.what}?`, "Nothing more can be paid on it.", `costs/${c.id}/close/`, "POST", {}, "Close it", "Closed.") },
                        { label: "Take it back", hidden: !c.can.withdraw, destructive: true, onSelect: () => sure("Take this cost back?", undefined, `costs/${c.id}/withdraw/`, "POST", {}, "Take it back", "Taken back.") },
                      ]} />
                    ) : null}
                  </span>
                </li>
              ))}
            </ul>
          ) : <p className="empty-line">No costs agreed yet.</p>}
        </details>
      ))}
      <RecordDocuments recordType="BuildProject" recordId={project.id} heading="Photos and papers" />
    </section>
  );
}
