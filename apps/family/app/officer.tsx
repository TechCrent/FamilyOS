import { useState } from "react";
import { router } from "expo-router";
import { GraduationCap, HandHeart, KeyRound, ShieldCheck, Siren } from "lucide-react-native";
import { ActionSheet, Empty, ErrorNote, Meta, Row, Rows, Screen, SectionHead, Skeleton, useToast, type SheetAction } from "@/design/ui";
import { ChoiceSheet, type ChoiceField } from "@/design/ChoiceSheet";
import { errorText } from "@/lib/api";
import { labelFor, statusTone } from "@/lib/format";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";
import { OPEN, priorityTone, type Case, type IncidentRow } from "@/lib/welfare";

// The officer area. People given officer roles in the console work here with
// their own account. Each section shows only when the server says the person holds that power.

type Me = { permissions: string[] };
type Responsibility = { id: string; reference: string; category: string; custom_label: string; scope: string; responsible: string; status: string; may_delegate: boolean; actions: string[] };
type Handovers = { awaiting_release?: { id: string; owner: string; owner_deceased: boolean; condition: string; recipient: string }[] };
type Form = { title: string; intro?: string; fields: ChoiceField[]; submitLabel: string; destructive?: boolean; run: (v: Record<string, string>) => Promise<void> };

export default function OfficerScreen() {
  const { call } = useSession();
  const toast = useToast();
  const { nameOf, members } = useMemberNames();
  const me = useApi<Me>("/authz/me/");
  const codes = new Set(me.data?.permissions || []);
  const welfare = ["d15.welfare.officer", "d15.welfare.approve", "d15.welfare.administer"].some((c) => codes.has(c));
  const respond = codes.has("d15.emergency.respond") || codes.has("d15.welfare.officer");
  const authorise = codes.has("d03.responsibilities.authorise");
  const release = codes.has("d03.handover.release");
  const cases = useApi<Case[]>(welfare ? "/welfare/cases/" : null);
  const incidents = useApi<{ incidents: IncidentRow[] }>(respond ? "/welfare/incidents/" : null);
  const resps = useApi<Responsibility[]>("/social/responsibilities/");
  const handovers = useApi<Handovers>(release ? "/social/handover/" : null);
  const reload = () => Promise.all([me.reload(), cases.reload(), incidents.reload(), resps.reload(), handovers.reload()]);
  useRefocus(() => void reload());

  const [form, setForm] = useState<Form | null>(null);
  const [menu, setMenu] = useState<{ title: string; actions: SheetAction[] } | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function act(action: string, body: object, done: string) {
    await call(`/social/actions/${action}/`, { method: "POST", body: JSON.stringify(body) });
    toast(done);
    await reload();
  }
  const tap = (action: string, body: object, done: string) => void act(action, body, done).catch((err) => setError(errorText(err)));

  if (!me.data) return <Screen back title="Officer">{me.error ? <ErrorNote message={me.error} onRetry={() => void me.reload()} /> : <Skeleton rows={3} />}</Screen>;

  const people = (members.data || []).filter((m) => m.username).map((m) => ({ id: m.username as string, label: m.display_name }));
  const toAuthorise = (resps.data || []).filter((r) => r.actions.includes("authorise") && r.status === "proposed");
  const mine = (resps.data || []).filter((r) => r.actions.includes("responsible") && ["proposed", "authorised", "active"].includes(r.status));
  const openIncidents = (incidents.data?.incidents || []).filter((i) => OPEN.includes(i.status));
  const openCases = (cases.data || []).filter((c) => !["resolved", "declined", "withdrawn", "ineligible"].includes(c.status));
  const title = (r: Responsibility) => `${r.reference} · ${r.custom_label || labelFor(r.category)}`;
  const nothing = !welfare && !respond && !authorise && !release && !codes.has("d16.records.verify") && !mine.length;

  function responsibilityMenu(r: Responsibility) {
    const actions: SheetAction[] = [];
    if (r.actions.includes("authorise") && r.status === "proposed") {
      actions.push({ label: "Authorise", onPress: () => tap("responsibility-authorise", { id: r.id }, "Authorised.") });
    }
    if (r.actions.includes("responsible") && r.status === "authorised") {
      actions.push({ label: "Accept", onPress: () => tap("responsibility-accept", { id: r.id }, "Accepted.") });
    }
    if (r.actions.includes("responsible") && ["authorised", "proposed"].includes(r.status)) {
      actions.push({ label: "Decline", destructive: true, onPress: () => setForm({
        title: "Decline the responsibility", submitLabel: "Decline", destructive: true,
        fields: [{ name: "note", label: "Why?", required: true, multiline: true }],
        run: (v) => act("responsibility-decline", { id: r.id, note: v.note }, "Declined."),
      }) });
    }
    if (r.actions.includes("responsible") && r.may_delegate && r.status === "active") {
      actions.push({ label: "Delegate part of it", onPress: () => setForm({
        title: "Delegate part of it", submitLabel: "Delegate", intro: "It needs authorising, like the original.",
        fields: [
          { name: "responsible_username", label: "To whom", kind: "choice", required: true, options: people },
          { name: "scope", label: "What exactly they take on", required: true, multiline: true },
        ],
        run: (v) => act("responsibility-delegate", { id: r.id, responsible_username: v.responsible_username, scope: v.scope }, "Delegated; it waits to be authorised."),
      }) });
    }
    if (actions.length) setMenu({ title: title(r), actions });
  }

  return (
    <Screen back title="Officer">
      {error ? <ErrorNote message={error} /> : null}
      {nothing ? <Empty icon={ShieldCheck}>No officer roles. The console gives them.</Empty> : null}

      {welfare ? (
        <>
          <SectionHead title="Support cases" aside={openCases.length} />
          {cases.error ? <ErrorNote message={cases.error} onRetry={() => void cases.reload()} /> : openCases.length ? (
            <Rows>
              {openCases.map((c) => (
                <Row key={c.id} icon={HandHeart} tour="officer.first" title={c.summary || `${c.reference} · ${c.category}`}
                  meta={[c.reference, c.owner ? `Looked after by ${nameOf(c.owner)}` : "Nobody looks after it yet"].join(" · ")}
                  status={{ label: labelFor(c.status), tone: statusTone(c.status) }}
                  onPress={() => router.push({ pathname: "/case/[id]", params: { id: c.id } })} />
              ))}
            </Rows>
          ) : <Empty icon={HandHeart}>No open cases.</Empty>}
        </>
      ) : null}

      {respond ? (
        <>
          <SectionHead title="Emergencies" aside={openIncidents.length} />
          {openIncidents.length ? (
            <Rows>
              {openIncidents.map((i) => (
                <Row key={i.id} icon={Siren} title={`${labelFor(i.kind)} · ${i.reference}`}
                  meta={i.coordinator ? `Coordinating: ${nameOf(i.coordinator)}` : "Nobody coordinating yet"}
                  status={{ label: labelFor(i.priority), tone: priorityTone(i.priority) }}
                  onPress={() => router.push({ pathname: "/incident/[id]", params: { id: i.id } })} />
              ))}
            </Rows>
          ) : <Empty icon={Siren}>No open emergencies.</Empty>}
        </>
      ) : null}

      {authorise ? (
        <>
          <SectionHead title="Responsibilities to authorise" aside={toAuthorise.length} />
          {toAuthorise.length ? (
            <Rows>
              {toAuthorise.map((r) => (
                <Row key={r.id} icon={KeyRound} title={title(r)} meta={`${r.responsible} · ${r.scope}`} onPress={() => responsibilityMenu(r)} />
              ))}
            </Rows>
          ) : <Empty icon={KeyRound}>Nothing to authorise.</Empty>}
        </>
      ) : null}

      {mine.length ? (
        <>
          <SectionHead title="Responsibilities given to you" aside={mine.length} />
          <Rows>
            {mine.map((r) => (
              <Row key={r.id} icon={KeyRound} title={title(r)} meta={r.scope} status={{ label: labelFor(r.status), tone: statusTone(r.status) }}
                onPress={() => responsibilityMenu(r)} />
            ))}
          </Rows>
        </>
      ) : null}

      {release ? (
        <>
          <SectionHead title="Handovers waiting for release" aside={handovers.data?.awaiting_release?.length || 0} />
          {handovers.data?.awaiting_release?.length ? (
            <Rows>
              {handovers.data.awaiting_release.map((h) => (
                <Row key={h.id} icon={KeyRound} title={`${h.owner} to ${nameOf(h.recipient)}`}
                  meta={[labelFor(h.condition), h.owner_deceased ? "recorded as deceased" : null].filter(Boolean).join(" · ")}
                  onPress={() => setForm({
                    title: "Release the handover", submitLabel: "Release",
                    intro: "The recipient gets the relationship details the owner chose.",
                    fields: [{ name: "evidence", label: "What shows the condition is met?", required: true, multiline: true }],
                    run: (v) => act("handover-release", { id: h.id, evidence: v.evidence }, "Released."),
                  })} />
              ))}
            </Rows>
          ) : <Empty icon={KeyRound}>Nothing waiting.</Empty>}
        </>
      ) : null}

      {codes.has("d16.records.verify") ? (
        <>
          <SectionHead title="Education records" />
          <Rows>
            <Row icon={GraduationCap} title="Verify a record" meta="Open a record someone shared with you, then choose Verify" onPress={() => router.push("/education")} />
          </Rows>
        </>
      ) : null}
      <Meta style={{ marginTop: 12 }}>Every action here is recorded.</Meta>

      <ActionSheet open={Boolean(menu)} title={menu?.title || ""} actions={menu?.actions || []} onClose={() => setMenu(null)} />
      <ChoiceSheet open={Boolean(form)} title={form?.title || ""} intro={form?.intro} fields={form?.fields || []} submitLabel={form?.submitLabel || ""}
        destructive={form?.destructive} onSubmit={(v) => form?.run(v) ?? Promise.resolve()} onClose={() => setForm(null)} />
    </Screen>
  );
}
