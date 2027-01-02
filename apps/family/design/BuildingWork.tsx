/** Building work on a property, opened one level at a time: the projects, one project's stages, one stage's costs and payments. */
import { useCallback, useState } from "react";
import { View } from "react-native";
import { HardHat, Hammer, Layers } from "lucide-react-native";
import { ActionSheet, Body, Empty, ErrorNote, Meta, PrimaryButton, Row, Rows, SecondaryButton, SectionHead, Skeleton, StatusDot, useToast, type SheetAction } from "./ui";
import { BuildCosts } from "./BuildCosts";
import { EyeButton, useHiddenAmounts } from "./HiddenAmounts";
import { Pager } from "./Pager";
import { RecordDocuments } from "./RecordDocuments";
import { InfoButton, PlaceRequestPanel } from "./PlaceParts";
import { FormSheet, type FormField } from "./forms";
import { Step } from "./Trail";
import { errorText } from "@/lib/api";
import { figureLines, optionalMoney, overBudget, statusAction, type BuildFigures, type BuildList, type BuildProject, type BuildStage } from "@/lib/building";
import { amountText, toned } from "@/lib/deals";
import { formatDate, statusTone } from "@/lib/format";
import { partNames, type Part } from "@/lib/propertyParts";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type Eye = ReturnType<typeof useHiddenAmounts>;
type Form = { title: string; intro?: string; submitLabel: string; fields: FormField[]; run: (v: Record<string, string>) => Promise<void> };
const dates = (a: string | null, b: string | null) => (a || b ? [a ? formatDate(a) : null, b ? `to ${formatDate(b)}` : null].filter(Boolean).join(" ") : null);

export function BuildingWork({ propertyId, parts = [] }: { propertyId: string; parts?: Part[] }) {
  const { call } = useSession();
  const toast = useToast();
  const eye = useHiddenAmounts();
  const [page, setPage] = useState(1);
  const [project, setProject] = useState<BuildProject | null>(null);
  const [stageId, setStageId] = useState<string | null>(null);
  const [form, setForm] = useState<Form | null>(null);
  const [menu, setMenu] = useState(false);
  const base = `/properties/${propertyId}/building/`;
  const list = useApi<BuildList>(`${base}?page=${page}`);
  const stage = project?.stages.find((s) => s.id === stageId) || null;
  const contractors = useApi<{ id: string; name: string; status: string }[]>(project?.can.edit ? "/properties/contractors/" : null);
  const known = (Array.isArray(contractors.data) ? contractors.data : []).filter((c) => c.status === "active").map((c) => ({ id: c.id, label: c.name }));

  /** Every answer is the whole project, so the screen always shows what the server now has. */
  const send = useCallback(async (path: string, method: string, body: object) => {
    const next = await call<BuildProject>(`${base}${path}`, { method, body: JSON.stringify(body) });
    setProject(next);
    void list.reload();
    return next;
  }, [base, call, list]);
  const fresh = async () => {
    if (project) setProject(await call<BuildProject>(`${base}${project.id}/`));
    await list.reload();
  };

  const planFields = (p: BuildProject | null): FormField[] => [
    { name: "name", label: "What is being built?", required: true, initial: p?.name || "" },
    { name: "starts_on", label: "Starts", hint: "Optional.", date: true, initial: p?.starts_on || "" },
    { name: "ends_on", label: "Should end", hint: "Optional.", date: true, initial: p?.ends_on || "" },
    { name: "notes", label: "Notes", hint: "Optional.", multiline: true, initial: p?.notes || "" },
  ];
  const plan = (v: Record<string, string>) => ({ name: v.name, starts_on: v.starts_on || null, ends_on: v.ends_on || null, notes: v.notes });
  /** The one already chosen stays in the list, even when they no longer work for the family. */
  const contractorChoices = (s: BuildStage | null) => [
    { id: "", label: "Nobody yet" }, ...(s?.contractor && !known.some((c) => c.id === s.contractor!.id) ? [{ id: s.contractor.id, label: s.contractor.name }] : []), ...known,
  ];
  const stageForm = (s: BuildStage | null): Form => ({
    title: s ? `Edit ${s.name}` : "Add a stage", submitLabel: s ? "Save" : "Add",
    fields: [
      { name: "name", label: "Stage", hint: "Such as Foundation or Roofing.", required: true, initial: s?.name || "" },
      ...(known.length ? [{ name: "contractor", label: "Contractor", initial: s?.contractor?.id || "", dropdown: true, options: contractorChoices(s) }] : []),
      { name: "budget", label: `Budget (${project?.currency || ""})`, hint: "Optional.", money: true, initial: s?.budget || "", check: optionalMoney },
      { name: "starts_on", label: "Starts", hint: "Optional.", date: true, initial: s?.starts_on || "" },
      { name: "ends_on", label: "Should end", hint: "Optional.", date: true, initial: s?.ends_on || "" },
      { name: "notes", label: "Notes", hint: "Optional.", multiline: true, initial: s?.notes || "" },
    ],
    run: async (v) => {
      await send(s ? `stages/${s.id}/` : `${project!.id}/stages/`, s ? "PATCH" : "POST", { ...plan(v), budget: v.budget || null, ...(known.length && v.contractor !== (s?.contractor?.id || "") ? { contractor_id: v.contractor || null } : {}) });
      toast(s ? "Saved." : "Added.");
    },
  });

  const sheets = (
    <FormSheet open={Boolean(form)} title={form?.title || ""} intro={form?.intro} fields={form?.fields || []} submitLabel={form?.submitLabel || ""} onSubmit={async (v) => { await form?.run(v); }} onClose={() => setForm(null)} />
  );

  if (project && stage) {
    const actions: SheetAction[] = stage.can.edit ? [
      { label: "Edit", onPress: () => setForm(stageForm(stage)) },
      ...(["waiting", "going", "done"] as const).filter((s) => s !== stage.status).map((s) => ({
        label: s === "done" ? "It is finished" : s === "going" ? "Work has started" : "It hasn't started",
        onPress: () => void send(`stages/${stage.id}/`, "PATCH", { status: s }).then(() => toast("Saved.")).catch((e) => toast(errorText(e))),
      })),
    ] : [];
    return (
      <>
        <Step level={3} label={project.name} close={() => { setStageId(null); setProject(null); }} />
        <Step level={4} label={stage.name} close={() => setStageId(null)} />
        <Head title={stage.name} status={stage} meta={[stage.contractor?.name, dates(stage.starts_on, stage.ends_on)]} notes={stage.notes} eye={stage.figures ? eye : null} />
        <Figures f={stage.figures} currency={project.currency} eye={eye} />
        {actions.length ? <View style={{ marginTop: 12 }}><SecondaryButton label="Change this stage" onPress={() => setMenu(true)} /></View> : null}
        <BuildCosts propertyId={propertyId} project={project} stage={stage} eye={eye} send={send} reload={fresh} />
        <ActionSheet open={menu} title={stage.name} actions={actions} onClose={() => setMenu(false)} />
        {sheets}
      </>
    );
  }

  if (project) {
    const actions: SheetAction[] = [
      ...(project.can.edit ? [{ label: "Edit", onPress: () => setForm({ title: "Edit the project", submitLabel: "Save", fields: planFields(project), run: async (v) => { await send(`${project.id}/`, "PATCH", plan(v)); toast("Saved."); } }) }] : []),
      ...(project.can.set_limit ? [{
        label: "Change the limit",
        onPress: () => setForm({
          title: "Change the limit", submitLabel: "Save",
          intro: "Once the whole project's costs come to more than this, each new cost needs a yes from another adult.",
          fields: [{ name: "limit", label: `Limit (${project.currency})`, required: true, money: true, initial: project.limit || "", check: optionalMoney }],
          run: async (v) => { const next = await send(`${project.id}/`, "PATCH", { limit: v.limit }); toast(next.limit_request ? "Sent. Another adult has to say yes first." : "Saved."); },
        }),
      }] : []),
      ...project.can.statuses.map((s) => ({
        label: statusAction(project, s), destructive: s === "stopped",
        onPress: () => void send(`${project.id}/`, "PATCH", { status: s }).then(() => toast("Saved.")).catch((e) => toast(errorText(e))),
      })),
    ];
    return (
      <>
        <Step level={3} label={project.name} close={() => setProject(null)} />
        <Head title={project.name} status={project} meta={[project.component?.name, dates(project.starts_on, project.ends_on)]} notes={project.notes} eye={project.figures ? eye : null} />
        <Figures f={project.figures} currency={project.currency} eye={eye} limit={project.limit} />
        {project.linked ? <Meta style={{ marginTop: 8 }}>{`Counted once, with ${project.investment?.name || (project.loan ? `the loan ${project.loan.reference}` : "its investment or loan")}.`}</Meta> : null}
        {project.limit_request ? <PlaceRequestPanel x={{ request: project.limit_request }} reload={fresh} /> : null}
        {actions.length ? <View style={{ marginTop: 12 }}><SecondaryButton label="Change this project" onPress={() => setMenu(true)} /></View> : null}
        <SectionHead title="Stages" aside={project.stages.length || undefined} action={project.can.add_stage ? { label: "Add", onPress: () => setForm(stageForm(null)) } : undefined} />
        {project.stages.length ? (
          <Rows>
            {project.stages.map((s) => (
              <Row key={s.id} icon={Layers} title={s.name} meta={[s.contractor?.name, dates(s.starts_on, s.ends_on)].filter(Boolean).join(" · ") || null}
                status={{ label: s.status_label, tone: statusTone(s.status) }} aside={s.figures ? eye.mask(amountText(s.figures.agreed, project.currency)) : null} onPress={() => setStageId(s.id)} />
            ))}
          </Rows>
        ) : <Empty icon={Layers}>{project.can.add_stage ? "Add the first stage, such as Foundation." : "No stages yet."}</Empty>}
        <RecordDocuments recordType="BuildProject" recordId={project.id} title="Photos and papers" />
        <ActionSheet open={menu} title={project.name} actions={actions} onClose={() => setMenu(false)} />
        {sheets}
      </>
    );
  }

  if (list.error && !list.data) return <ErrorNote message={list.error} onRetry={() => void list.reload()} />;
  if (!list.data) return <Skeleton rows={3} />;
  const l = list.data;
  const add = () => setForm({
    title: "New building work", submitLabel: "Add",
    fields: [
      ...planFields(null),
      ...(parts.length ? [{ name: "part", label: "Where", dropdown: true, options: [{ id: "", label: "The whole property" }, ...partNames(parts).map((x) => ({ id: x.value, label: x.label }))] }] : []),
      ...(l.can.set_limit ? [{ name: "limit", label: `Limit (${l.currency})`, hint: "Set it for the whole job. Once the whole project's costs come to more than this, each new cost needs a yes from another adult. A higher limit needs a yes too.", money: true, initial: l.default_limit || "", check: optionalMoney }] : []),
    ],
    run: async (v) => { const made = await send("", "POST", { ...plan(v), component_id: v.part || null, ...(v.limit ? { limit: v.limit } : {}) }); toast(made.limit_request ? "Added. Another adult has to say yes to the higher limit." : "Added."); },
  });
  return (
    <>
      <SectionHead title="Building work" aside={l.total || undefined} action={l.can.add && l.total ? { label: "Add", onPress: add } : undefined} />
      {l.spent?.length ? (
        <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
          <View style={{ flex: 1 }}><Rows>{l.spent.map((s) => <Row key={s.currency} title="Spent on building" arrow={false} aside={eye.mask(toned(s.amount, s.currency, "out"))} asideTone={eye.shown ? "out" : "move"} />)}</Rows></View>
          <EyeButton shown={eye.shown} onToggle={eye.toggle} />
        </View>
      ) : null}
      {l.projects.length ? (
        <View style={{ marginTop: 12 }}>
          <Rows>
            {l.projects.map((p) => <Row key={p.id} icon={HardHat} title={p.name} meta={[p.component?.name, p.stages.length === 1 ? "1 stage" : `${p.stages.length} stages`].filter(Boolean).join(" · ")} status={{ label: p.status_label, tone: statusTone(p.status) }} onPress={() => { setStageId(null); setProject(p); }} />)}
          </Rows>
        </View>
      ) : (
        <>
          <Empty icon={Hammer}>No building work.</Empty>
          {l.can.add ? <PrimaryButton label="Add building work" onPress={add} /> : null}
        </>
      )}
      <Pager page={{ count: l.total, page: l.page, page_size: l.page_size, pages: Math.max(1, Math.ceil(l.total / l.page_size)) }} onChange={setPage} />
      {sheets}
    </>
  );
}

function Head({ title, status, meta, notes, eye }: { title: string; status: { status: string; status_label: string }; meta: (string | null | undefined)[]; notes: string; eye: Eye | null }) {
  return (
    <View style={{ gap: 6, marginBottom: 12 }}>
      <SectionHead title={title} />
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
        <StatusDot label={status.status_label} tone={statusTone(status.status)} />
        {eye ? <EyeButton shown={eye.shown} onToggle={eye.toggle} /> : null}
      </View>
      {meta.some(Boolean) ? <Meta>{meta.filter(Boolean).join(" · ")}</Meta> : null}
      {notes ? <Body>{notes}</Body> : null}
    </View>
  );
}

function Figures({ f, currency, eye, limit }: { f: BuildFigures | null; currency: string; eye: Eye; limit?: string | null }) {
  if (!f) return null;
  return (
    <>
      <Rows>
        {figureLines(f).map((l) => <Row key={l.label} title={l.label} arrow={false} aside={eye.mask(l.paid ? toned(l.value, currency, "out") : amountText(l.value, currency))} asideTone={eye.shown && l.paid ? "out" : "move"} />)}
        {limit ? <Row title="Limit" arrow={false} aside={eye.mask(amountText(limit, currency))} asideTone="move" /> : null}
      </Rows>
      {limit ? <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "flex-end" }}><Meta>About the limit</Meta><InfoButton infoKey="building_limit" /></View> : null}
      {overBudget(f) ? <Body tone="danger" style={{ marginTop: 8 }}>The agreed costs are above the budget.</Body> : null}
    </>
  );
}
