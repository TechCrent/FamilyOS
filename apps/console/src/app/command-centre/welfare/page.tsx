"use client";

/**
 * D15 Welfare (Stages 1-3). Cases are private: you see your own, ones you raised
 * (summary only), and ones you're on. The server decides what each person
 * may see; this page shows whatever comes back. Safeguarding is not listed here.
 */
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { RecordDocuments } from "@/components/RecordDocuments";
import { ListDetail } from "@/components/ui/ListDetail";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { RecordList } from "@/components/ui/RecordList";
import { SectionNav } from "@/components/ui/SectionNav";
import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { askForm } from "@/components/ui/ask";
import { ActionMenu, type MenuAction } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { DetailHeader } from "@/components/ui/Detail";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { CaseStage3, NO_PERMS, OfficerDesk, SafeguardingDesk, type WelfarePerms } from "./stage3";
import { AssistancePanel, Emergencies } from "./support";
import { formatDateTime, labelFor } from "@/lib/format";
import { Part, Split } from "@/components/ui/Split";

type Category = { id: string; name: string };
type Note = { id: string; author: string; text: string; source: string; source_detail: string; internal: boolean; corrects: string | null; at: string };
type Case = {
  id: string;
  reference: string;
  category: string;
  status: string;
  urgency: string;
  confidential: boolean;
  owner: string | null;
  my_access: "metadata" | "general" | "full";
  can_manage: boolean;
  can_assign: boolean;
  can_decide?: boolean;
  via_emergency_access: boolean;
  summary?: string;
  beneficiary?: string;
  reported_by?: string;
  details?: string;
  immediate_needs?: string;
  requested_assistance?: string;
  consent?: string;
  outcome?: string;
  notes?: Note[];
};
type Event = { action: string; actor: string | null; from: string; to: string; reason: string; at: string };

// What a case manager can move a case to next (the server enforces the real rules).
const NEXT: Record<string, string[]> = {
  submitted: ["awaiting_review", "under_assessment", "declined"],
  awaiting_review: ["under_assessment", "awaiting_information", "declined"],
  under_assessment: ["awaiting_information", "eligible", "ineligible"],
  awaiting_information: ["under_assessment", "declined"],
  eligible: ["awaiting_approval", "under_review"],
  awaiting_approval: ["approved", "declined", "under_review"],
  approved: ["assistance_in_progress", "under_review"],
  assistance_in_progress: ["awaiting_follow_up", "resolved", "under_review"],
  awaiting_follow_up: ["assistance_in_progress", "resolved", "under_review"],
  under_review: ["under_assessment", "eligible", "ineligible", "awaiting_approval", "assistance_in_progress", "resolved", "declined"],
  resolved: ["reopened"],
  declined: ["reopened", "under_review"],
  withdrawn: ["reopened"],
  ineligible: ["reopened", "under_review"],
  reopened: ["awaiting_review", "under_assessment", "assistance_in_progress"],
};
const label = (s: string) => labelFor(s);

function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}
function call<T>(path: string, method = "GET", body?: unknown) {
  return apiFetch<T>(`/welfare${path}`, { method, ...ctx(), body: body === undefined ? undefined : JSON.stringify(body) });
}

export default function WelfarePage() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const requested = params.get("section");
  const [cases, setCases] = useState<Case[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [perms, setPerms] = useState<WelfarePerms>(NO_PERMS);
  const [open, setOpen] = useState<Case | null>(null);
  const [history, setHistory] = useState<Event[]>([]);
  const [historyHidden, setHistoryHidden] = useState(false);
  const [openEmergencies, setOpenEmergencies] = useState(0);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [c, cats, p] = await Promise.all([
        call<Case[]>("/cases/"),
        call<Category[]>("/categories/"),
        call<WelfarePerms>("/my-permissions/").catch(() => NO_PERMS),
      ]);
      setCases(c);
      setCategories(cats);
      setPerms(p);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load");
    }
  }, []);

  useEffect(() => {
    if (getToken()) void Promise.resolve().then(load);
  }, [load]);

  async function openCase(id: string) {
    setError(null);
    try {
      const [c, h] = await Promise.all([call<Case>(`/cases/${id}/`), call<Event[]>(`/cases/${id}/history/`).catch(() => null)]);
      setHistoryHidden(h === null);
      setOpen(c);
      setHistory(h || []);
    } catch (err) {
      // e.g. an approver whose view ended with their decision
      setOpen(null);
      setError(err instanceof Error ? err.message : "Could not open the case");
    }
  }

  // A notice about a case opens that case.
  const asked = params.get("id");
  useEffect(() => {
    if (asked) void openCase(asked);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [asked]);

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      await load();
      if (open) await openCase(open.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    }
  }

  const sections = [
    { id: "cases", label: "Cases" },
    { id: "emergencies", label: "Emergencies", count: openEmergencies },
    ...(perms.officer ? [{ id: "officer", label: "Officer desk" }] : []),
    ...(perms.safeguarding ? [{ id: "safeguarding", label: "Safeguarding" }] : []),
  ];
  // An open emergency comes first until a section is chosen.
  const section = sections.some((x) => x.id === requested) ? (requested as string) : openEmergencies ? "emergencies" : "cases";

  /** A dialog that writes, then reloads; errors stay in the dialog. */
  function dialog(title: string, submitLabel: string, fields: FieldSpec[], send: (v: FormValues) => Promise<unknown>, opts?: { destructive?: boolean; intro?: string }) {
    void askForm({
      title, submitLabel, fields, destructive: opts?.destructive, intro: opts?.intro,
      onSubmit: async (v) => {
        await send(v);
        void act(async () => undefined);
      },
    });
  }

  return (
    <div>
      <PageHeader
        title="Welfare"
        intro="Every emergency, and every support case in outline: its reference, status and urgency."
        note="A case's details stay private to the people on it. Ask the person concerned for read-only access, or call a family vote if they refuse or can't answer. You never change a case. In an emergency, contact emergency services first."
      />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}

      <SectionNav crumb={1} label="Welfare sections" sections={sections} value={section} onChange={(id) => router.replace(`${pathname}?section=${id}`, { scroll: false })} />

      {/* Always loaded, so an open emergency is counted on its tab whichever one is open. */}
      <div className="welfare-emergencies" hidden={section !== "emergencies"}>
        <Emergencies categories={categories} onOpenCount={setOpenEmergencies} />
      </div>

      {section === "cases" ? (
        <ListDetail
          crumbLevel={2}
          open={Boolean(open)}
          onBack={() => setOpen(null)}
          crumb={open?.reference}
          placeholder="Choose a case to see its outline."
          list={
            <RecordList
              label="Cases you can see"
              selectedId={open?.id}
              onOpen={(id) => void openCase(id)}
              empty="No cases you can see."
              items={cases.map((c) => ({
                id: c.id,
                // Told apart by reference and kind when the console sees only the outline.
                title: c.summary || `${c.reference} · ${c.category}`,
                facts: [c.reference, c.category, c.owner ? `Owner: ${c.owner}` : "No owner yet", c.confidential ? "Confidential" : null],
                status: c.status,
                flag: c.urgency !== "routine" ? { label: label(c.urgency), tone: c.urgency === "emergency" ? "danger" : "warning" } : null,
              }))}
            />
          }
          detail={open ? <CaseView c={open} history={history} historyHidden={historyHidden} perms={perms} act={act} dialog={dialog} onChange={() => void openCase(open.id)} /> : null}
        />
      ) : null}
      {section === "officer" && perms.officer ? <div className="property-module"><OfficerDesk /></div> : null}
      {section === "safeguarding" && perms.safeguarding ? <div className="property-module"><SafeguardingDesk /></div> : null}
    </div>
  );
}

type Dialog = (title: string, submitLabel: string, fields: FieldSpec[], send: (v: FormValues) => Promise<unknown>, opts?: { destructive?: boolean; intro?: string }) => void;

const NEEDS_REASON = ["declined", "ineligible", "reopened", "under_review"];

function CaseView({ c, history, historyHidden, perms, act, dialog, onChange }: {
  c: Case; history: Event[]; historyHidden: boolean; perms: WelfarePerms; act: (fn: () => Promise<unknown>) => void; dialog: Dialog; onChange: () => void;
}) {
  function move(s: string) {
    if (NEEDS_REASON.includes(s)) {
      dialog(`Move to ${label(s)}`, "Move case", [{ name: "reason", label: "Reason", type: "textarea", required: true }],
        (v) => call(`/cases/${c.id}/status/`, "POST", { status: s, reason: text(v, "reason") }), { destructive: s === "declined" || s === "ineligible" });
    } else if (s === "resolved") {
      dialog("Resolve the case", "Resolve", [{ name: "outcome", label: "Outcome", type: "textarea", required: true }],
        (v) => call(`/cases/${c.id}/status/`, "POST", { status: s, outcome: text(v, "outcome") }));
    } else {
      act(() => call(`/cases/${c.id}/status/`, "POST", { status: s }));
    }
  }
  const moves: MenuAction[] = c.can_manage ? (NEXT[c.status] || []).map((s) => ({
    label: `Move to ${label(s)}`, destructive: s === "declined" || s === "ineligible", onSelect: () => move(s),
  })) : [];
  const manage: MenuAction[] = [
    ...(c.can_assign ? [{ label: c.owner ? "Change the case owner" : "Assign a case owner", onSelect: () => dialog("Assign a case owner", "Assign owner", [
      { name: "username", label: "Case owner", type: "person", required: true, help: "A welfare officer." },
    ], (v) => call(`/cases/${c.id}/owner/`, "POST", { username: text(v, "username") })) }] : []),
    ...moves,
  ];
  const full = c.my_access === "full";

  return (
    <article className="welfare-case">
      <DetailHeader
        title={c.summary || `${c.reference} · ${c.category}`}
        subtitle={[c.reference, c.category, c.beneficiary ? `For ${c.beneficiary}` : null].filter(Boolean).join(" · ")}
        status={c.status}
        statusLabel={label(c.status)}
        menu={manage.length ? <ActionMenu label="Case actions" actions={manage} /> : null}
      />
      {c.via_emergency_access ? (
        <Notice tone="error">You are viewing this under emergency access. This is recorded and will be reviewed.</Notice>
      ) : null}
      {c.can_decide ? (
        <div className="decision-bar" aria-label="Approval decision">
          <span>This case is waiting for your decision.</span>
          <span className="cluster">
            <Button type="button" size="small" variant="secondary" onClick={() => dialog("Decline the case", "Decline", [{ name: "reason", label: "Why is it declined?", type: "textarea", required: true }],
              (v) => call(`/cases/${c.id}/status/`, "POST", { status: "declined", reason: text(v, "reason") }), { destructive: true })}>Decline</Button>
            <Button type="button" size="small" onClick={() => act(() => call(`/cases/${c.id}/status/`, "POST", { status: "approved" }))}>Approve case</Button>
          </span>
        </div>
      ) : null}

      <Split label="Case">
        <Part label="Overview">
          <dl className="facts">
            <div><dt>Owner</dt><dd>{c.owner || "No owner yet"}</dd></div>
            {c.reported_by ? <div><dt>Raised by</dt><dd>{c.reported_by}</dd></div> : null}
            <div><dt>Urgency</dt><dd>{label(c.urgency)}</dd></div>
            {c.consent ? <div><dt>Consent</dt><dd>{label(c.consent)}</dd></div> : null}
            {c.confidential ? <div><dt>Visibility</dt><dd>Confidential</dd></div> : null}
          </dl>

          {full ? (
            <section aria-label="Case details">
              {c.details ? <p className="prose" style={{ whiteSpace: "pre-wrap" }}>{c.details}</p> : null}
              {c.immediate_needs ? <p><strong>Needed now:</strong> {c.immediate_needs}</p> : null}
              {c.outcome ? <p><strong>Outcome:</strong> {c.outcome}</p> : null}
            </section>
          ) : null}
        </Part>

        {full ? (
          <Part label="Notes">
            <section aria-label="Notes">
              <div className="section-head">
                <h3>Notes</h3>
                {!c.via_emergency_access ? <Button type="button" variant="secondary" size="small" onClick={() => dialog("Add a note", "Add note", [
                  { name: "text", label: "Note", type: "textarea", required: true },
                  { name: "source", label: "Where it comes from", type: "select", required: true, defaultValue: "observation", options: [
                    { value: "observation", label: "Observation" },
                    { value: "reported", label: "Reported (not verified)" },
                    { value: "beneficiary", label: "Beneficiary's own account" },
                  ] },
                ], (v) => call(`/cases/${c.id}/notes/`, "POST", { text: text(v, "text"), source: text(v, "source") }))}>Add a note</Button> : null}
              </div>
              {(c.notes || []).length ? (
                <ul className="plain-list">
                  {(c.notes || []).map((n) => (
                    <li key={n.id}>
                      <span>
                        <span className="block">{n.text}</span>
                        <span className="muted small block">{[label(n.source), n.author, n.source_detail || null, n.internal ? "Internal" : null, n.corrects ? "Correction" : null].filter(Boolean).join(" · ")}</span>
                      </span>
                    </li>
                  ))}
                </ul>
              ) : <p className="empty-line">No notes yet.</p>}
            </section>
          </Part>
        ) : null}

        {full && !c.via_emergency_access ? (
          <Part label="Assistance">
            <div className="property-module">
              <AssistancePanel key={c.id} caseId={c.id} canManage={c.can_manage} emergency={c.urgency === "emergency"} onChange={onChange} />
            </div>
          </Part>
        ) : null}
        {full && !c.via_emergency_access ? (
          <Part label="Care and volunteers">
            <div className="property-module">
              <CaseStage3 caseId={c.id} officer={perms.officer} confidential={c.confidential} />
            </div>
          </Part>
        ) : null}

        {history.length || historyHidden ? <Part label="History">
          {history.length ? (
            <div>
              <ol className="timeline">
                {history.map((h, i) => (
                  <li key={i} className="timeline-item">
                    <span className="muted small">{formatDateTime(h.at)}</span>{" "}
                    {label(h.action)}{h.to ? ` to ${label(h.to)}` : ""}{h.actor ? ` · ${h.actor}` : ""}{h.reason ? ` · ${h.reason}` : ""}
                  </li>
                ))}
              </ol>
            </div>
          ) : historyHidden ? <p className="muted small">The case history is kept for the people on the case.</p> : null}
        </Part> : null}
        {/* Documents on this record; hidden when not allowed. */}
        <Part label="Documents">
          <RecordDocuments recordType="WelfareCase" recordId={c.id} />
        </Part>
      </Split>
    </article>
  );
}
