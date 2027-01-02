"use client";

import { PeopleField, usePeopleFilter } from "@/components/ui/PeopleFilter";
import { useCallback, useEffect, useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { DetailHeader, DetailSection, Facts } from "@/components/ui/Detail";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { ListDetail, useOpenRecord } from "@/components/ui/ListDetail";
import { LoadState } from "@/components/ui/LoadState";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { ApprovalRecords } from "@/components/ApprovalRecords";
import { SectionNav } from "@/components/ui/SectionNav";
import { RecordList } from "@/components/ui/RecordList";
import { Status } from "@/components/ui/Status";
import { DEPARTMENT_LABELS } from "@/components/shell/navigation";
import { api, apiPost, errorMessage } from "@/lib/useApi";
import { getUsername } from "@/lib/session";
import { formatDateTime, formatMoney, labelFor, statusTone } from "@/lib/format";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { useEvery } from "@/lib/useEvery";
import Link from "next/link";
import { offersConditional, offeredDecisions } from "@/lib/place";
import { recordPage } from "@/lib/recordPages";
import { HandoversPanel } from "@/components/place/PlaceLists";
import { Part, Split } from "@/components/ui/Split";

type QueueItem = {
  id: string;
  title: string;
  department: string;
  status: string;
  requester: string;
};

type Detail = {
  id: string;
  title: string;
  summary: string;
  department: string;
  status: string;
  requester: string;
  status_label?: string;
  amount?: string | null;
  terms?: string | null;
  is_emergency?: boolean;
  emergency_justification?: string;
  review?: { due_at?: string | null; done: boolean; outcome?: string | null; note?: string | null; by?: string | null } | null;
  conditions?: { id: string; text: string; met: boolean; met_at?: string | null; met_by?: string | null; proof_note?: string }[];
  finance_change?: FinanceChange | null;
  decisions: { decision: string; actor: string; for?: string | null; reason: string }[];
  discussions: { visibility: string; body: string; author: string }[];
  you?: { asked: boolean; decide: boolean; deciding_for: { username: string; name: string }[]; can_review: boolean;
    /** What this person may answer now (approve, return, reject). Older servers don't send it: then all three are offered. */
    decisions?: string[] };
  /** The record this is about, when the viewer may open it. */
  record?: { type: string; id: string; label?: string; name?: string } | null;
};

type FinanceChange = {
  kind_label: string; target_label: string; name: string; reason: string; status_label: string; waiting_for: string[]; impact: string | null;
  rows: { label: string; before: string; after: string }[];
};

type Decision = "approve" | "reject" | "return" | "conditional";

const DECISION: Record<Decision, { label: string; title: string; prompt: string; required: boolean; destructive?: boolean; done: string }> = {
  approve: { label: "Approve", title: "Approve this request", prompt: "Note for the record", required: false, done: "Approved." },
  return: { label: "Return", title: "Return for changes", prompt: "What needs to change?", required: true, done: "Returned to the requester." },
  reject: { label: "Reject", title: "Reject this request", prompt: "Why is it rejected?", required: true, destructive: true, done: "Rejected." },
  conditional: { label: "Approve with conditions", title: "Approve with conditions", prompt: "Note for the record", required: false, done: "Approved with conditions." },
};

/** The form field naming whose vote it is, only when you are standing in for more than one person. */
function standInField(you: Detail["you"]): FieldSpec[] {
  const people = you && !you.decide ? you.deciding_for : [];
  if (people.length < 2) return [];
  return [{ name: "for", label: "Deciding for", type: "select", required: true, options: people.map((p) => ({ value: p.username, label: p.name })) }];
}

/** Who a stand-in decision is for. An approver deciding for themselves sends nothing. */
function onBehalfOf(you: Detail["you"], values: FormValues): string | undefined {
  if (!you || you.decide) return undefined;
  return you.deciding_for.length === 1 ? you.deciding_for[0].username : text(values, "for") || undefined;
}

/** The department that owns the rule, in words. D01 is the Approval Centre itself. */
function owner(code: string) {
  if (code === "D01") return "Command Centre";
  return DEPARTMENT_LABELS[code] || code;
}

export default function ApprovalsPage() {
  const [queue, setQueue] = useState<QueueItem[] | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [openId, setOpenId] = useOpenRecord();
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const me = getUsername();

  const loadQueue = useCallback(async () => {
    setQueue(await api<QueueItem[]>("/approvals/queue/"));
  }, []);

  useEffect(() => {
    void Promise.resolve().then(loadQueue).catch((failure) => setError(errorMessage(failure, "Could not load the queue")));
  }, [loadQueue]);
  useEvery(() => void loadQueue().catch(() => undefined));

  useEffect(() => {
    if (!openId) return;
    let live = true;
    api<Detail>(`/approvals/requests/${openId}/`)
      .then((d) => live && setDetail(d))
      .catch((failure) => live && setError(errorMessage(failure)));
    return () => {
      live = false;
    };
  }, [openId]);

  async function reload() {
    if (!openId) return;
    setDetail(await api<Detail>(`/approvals/requests/${openId}/`));
  }

  function decide(decision: Decision) {
    if (!openId || !detail) return;
    const spec = DECISION[decision];
    const you = detail.you;
    const conditional = decision === "conditional";
    void askForm({
      title: spec.title,
      intro: conditional ? "The request reads “Approved, conditions open” until the person who asked ticks each one off with proof." : detail.title,
      submitLabel: spec.label,
      destructive: spec.destructive,
      fields: [
        ...standInField(you),
        ...(conditional ? [{ name: "conditions", label: "Conditions, one per line", type: "textarea", required: true } as FieldSpec] : []),
        { name: "reason", label: spec.prompt, type: "textarea", required: spec.required },
      ],
      onSubmit: async (values) => {
        const body: Record<string, unknown> = { decision, reason: text(values, "reason"), on_behalf_of: onBehalfOf(you, values) };
        if (conditional) body.conditions = text(values, "conditions").split(/\n+/).map((x) => x.trim()).filter(Boolean);
        await apiPost(`/approvals/requests/${openId}/decide/`, body);
        setNotice(spec.done);
        setOpenId(null);
        setDetail(null);
        try {
          await loadQueue();
        } catch (failure) {
          setError(`Decided, but the queue could not refresh: ${errorMessage(failure)}`);
        }
      },
    });
  }

  function markMet(condition: { id: string; text: string }) {
    void askForm({
      title: "Mark a condition as met",
      intro: condition.text,
      submitLabel: "Mark as met",
      fields: [{ name: "note", label: "Proof: what was done?", type: "textarea", required: true }],
      onSubmit: async (values) => {
        await apiPost(`/approvals/requests/${openId}/conditions/${condition.id}/met/`, { note: text(values, "note") });
        setNotice("Marked as met.");
        await reload();
      },
    });
  }

  function reviewEmergency(outcome: "confirmed" | "concern") {
    void askForm({
      title: outcome === "confirmed" ? "Confirm it was right" : "Raise a concern",
      intro: detail?.title,
      submitLabel: outcome === "confirmed" ? "Confirm" : "Raise it",
      destructive: outcome === "concern",
      fields: outcome === "concern" ? [{ name: "note", label: "What is the concern?", type: "textarea", required: true }] : [],
      onSubmit: async (values) => {
        await apiPost(`/approvals/requests/${openId}/emergency-review/`, { outcome, note: outcome === "concern" ? text(values, "note") : "" });
        setNotice(outcome === "confirmed" ? "Confirmed." : "Concern raised. The family manager is told.");
        await reload();
      },
    });
  }

  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const section = params.get("section") === "family" ? "family" : "mine";
  const shown = openId && detail?.id === openId ? detail : null;
  const ownRequest = shown ? (shown.you ? shown.you.asked : shown.requester === me) : false;
  const canDecide = Boolean(shown?.you && (shown.you.decide || shown.you.deciding_for.length > 0));
  const standingIn = shown?.you && !shown.you.decide ? shown.you.deciding_for : [];
  const change = shown?.finance_change || null;
  const offered = offeredDecisions(["approve", "return", "reject"] as const, shown?.you || {});
  const recordHref = shown?.record ? recordPage(shown.record.type, shown.record.id) : null;

  return (
    <div>
      <PageHeader
        title="Approvals"
        intro="Requests waiting for your decision, and every request in the family."
        note="You decide your own request only where nobody else can. Rejecting or returning a request needs a reason, which the requester sees."
      />
      <SectionNav crumb={1}
        label="Approval sections"
        sections={[{ id: "mine", label: "Waiting for you" }, { id: "family", label: "Everyone's requests" }]}
        value={section}
        onChange={(id) => router.replace(id === "mine" ? pathname : `${pathname}?section=${id}`, { scroll: false })}
      />
      {section === "family" ? <FamilyRequests /> : null}
      {section === "mine" ? <HandoversPanel /> : null}
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {notice ? <Notice onDismiss={() => setNotice(null)}>{notice}</Notice> : null}

      {section === "mine" && !queue && !error ? <LoadState label="Loading the queue" /> : null}
      {section === "mine" && queue ? (
        <ListDetail
          crumbLevel={2}
          open={Boolean(openId)}
          onBack={() => setOpenId(null)}
          crumb={queue.find((item) => item.id === openId)?.title}
          placeholder="Choose a request to read it and decide."
          list={
            <RecordList
              label="Requests"
              selectedId={openId}
              onOpen={setOpenId}
              empty="Nothing is waiting for your decision."
              items={queue.map((item) => ({
                id: item.id,
                title: item.title,
                facts: [`Requested by ${item.requester}`, owner(item.department)],
                status: item.status,
              }))}
            />
          }
          detail={
            shown ? (
              <article aria-label="Request">
                <DetailHeader
                  title={shown.title}
                  subtitle={`Requested by ${shown.requester} · ${owner(shown.department)}`}
                  status={shown.status}
                />
                <Split label="Request">
                  <Part label="Request">
                    {change ? <FinanceChangeBlock change={change} /> : <p className="prose request-summary">{shown.summary || "No summary was given."}</p>}
                    <Facts
                      items={[
                        ["Amount", shown.amount ? formatMoney(shown.amount) : null],
                        ["Terms", shown.terms],
                        ["Why it is an emergency", shown.is_emergency ? shown.emergency_justification : null],
                      ]}
                    />
                    {shown.review ? (
                      <p className="muted">
                        {shown.review.done
                          ? `Emergency approval reviewed by ${shown.review.by}: ${shown.review.outcome === "confirmed" ? "confirmed" : `concern raised (${shown.review.note})`}.`
                          : `Emergency approval: another approver reviews it by ${shown.review.due_at ? formatDateTime(shown.review.due_at) : "7 days after"}.`}
                      </p>
                    ) : null}

                    {recordHref && shown.record ? <p><Link href={recordHref}>{`Open ${shown.record.name || shown.record.label || "the record"}`}</Link></p> : null}
                    <div className="decision-bar">
                      {ownRequest ? (
                        <p className="muted">You asked for this, so someone else decides it.</p>
                      ) : canDecide ? (
                        <>
                          {standingIn.length ? <p className="muted">{`You are standing in for ${standingIn.map((p) => p.name).join(", ")}.`}</p> : null}
                          {offered.includes("approve") ? <Button type="button" onClick={() => decide("approve")}>Approve</Button> : null}
                          {/* A money change is a plain yes or no: it is carried out the moment everyone agrees. */}
                          {change || !offered.includes("approve") || !offersConditional(shown.you || {}) ? null : <Button type="button" variant="secondary" onClick={() => decide("conditional")}>Approve with conditions</Button>}
                          {offered.includes("return") ? <Button type="button" variant="secondary" onClick={() => decide("return")}>Return for changes</Button> : null}
                          {offered.includes("reject") ? <Button type="button" variant="destructive" onClick={() => decide("reject")}>Reject</Button> : null}
                          {!offered.length ? <p className="muted">There is nothing for you to answer here.</p> : null}
                        </>
                      ) : shown.you?.can_review ? (
                        <>
                          <Button type="button" onClick={() => reviewEmergency("confirmed")}>Confirm it was right</Button>
                          <Button type="button" variant="destructive" onClick={() => reviewEmergency("concern")}>Raise a concern</Button>
                        </>
                      ) : null}
                    </div>
                  </Part>

                  <Part label="Decisions so far" count={shown.decisions.length}>
                    <DetailSection title="Decisions so far" isEmpty={!shown.decisions.length} empty="No decisions recorded yet.">
                      <ol className="timeline">
                        {shown.decisions.map((d, index) => (
                          <li key={`${d.actor}-${index}`} className="timeline-item">
                            <span className="timeline-body">
                              <span className="timeline-title">
                                <Status tone={statusTone(d.decision)}>{labelFor(d.decision)}</Status> by {d.actor}{d.for ? ` for ${d.for}` : ""}
                              </span>
                              {d.reason ? <span className="timeline-meta">{d.reason}</span> : null}
                            </span>
                          </li>
                        ))}
                      </ol>
                    </DetailSection>
                  </Part>

                  {shown.conditions?.length ? (
                    <Part label="Conditions" count={shown.conditions.length}>
                      <DetailSection title="Conditions">
                        <ol className="timeline">
                          {shown.conditions.map((c) => (
                            <li key={c.id} className="timeline-item">
                              <span className="timeline-body">
                                <span className="timeline-title">
                                  <Status tone={c.met ? "success" : "warning"}>{c.met ? "Met" : "Open"}</Status> {c.text}
                                </span>
                                {c.met ? (
                                  <span className="timeline-meta">
                                    {`${c.met_by || "Someone"}${c.met_at ? `, ${formatDateTime(c.met_at)}` : ""}${c.proof_note ? ` · ${c.proof_note}` : ""}`}
                                  </span>
                                ) : ownRequest && shown.status === "conditionally_approved" ? (
                                  <Button type="button" variant="secondary" onClick={() => markMet(c)}>Mark as met</Button>
                                ) : null}
                              </span>
                            </li>
                          ))}
                        </ol>
                      </DetailSection>
                    </Part>
                  ) : null}

                  <Part label="Discussion" count={shown.discussions.length}>
                    <DetailSection title="Discussion you can see" isEmpty={!shown.discussions.length} empty="No discussion yet.">
                      <ol className="thread">
                        {shown.discussions.map((d, index) => (
                          <li key={`${d.author}-${index}`}>
                            <div className="thread-meta">
                              <strong>{d.author}</strong>
                              <span className="badge">{labelFor(d.visibility)}</span>
                            </div>
                            <p className="thread-body">{d.body}</p>
                          </li>
                        ))}
                      </ol>
                    </DetailSection>
                  </Part>
                </Split>
              </article>
            ) : openId ? (
              <LoadState label="Loading the request" />
            ) : null
          }
        />
      ) : null}
    </div>
  );
}


/** What a request to delete or correct a money record would do: before and after, why, and who still has to answer. */
function FinanceChangeBlock({ change }: { change: FinanceChange }) {
  return (
    <DetailSection title={`${change.kind_label} ${change.target_label.toLowerCase()}: ${change.name}`}>
      {change.impact ? <p className="muted">{change.impact}</p> : null}
      <Facts
        items={[
          ...change.rows.map((r): [string, string] => [r.label, `${r.before} to ${r.after}`]),
          ["Why", change.reason],
          ["Status", change.waiting_for.length ? `Waiting for ${change.waiting_for.join(" and ")}` : change.status_label],
        ]}
      />
    </DetailSection>
  );
}

type FamilyRequest = {
  id: string; title: string; title_hidden: boolean; department: string; status: string; requester: string | null;
  deciders: string[]; created_at: string; waiting_days: number; is_emergency: boolean;
};

const OPEN_STATUSES = ["submitted", "in_review", "clarification"];

/** Every approval request in the family. Read-only: decisions happen in "Waiting for you". */
function FamilyRequests() {
  const [rows, setRows] = useState<FamilyRequest[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [people, setPeople] = usePeopleFilter();
  const [department, setDepartment] = useState("");
  const [status, setStatus] = useState("");
  const [waiting, setWaiting] = useState("");
  const query = useMemo(() => {
    const q = new URLSearchParams();
    if (people.length) q.set("person", people.join(","));
    if (department) q.set("department", department);
    if (status) q.set("status", status === "open" ? OPEN_STATUSES.join(",") : status);
    if (waiting) q.set("waiting_days", waiting);
    return q.toString() ? `?${q}` : "";
  }, [people, department, status, waiting]);

  useEffect(() => {
    let live = true;
    api<FamilyRequest[]>(`/approvals/family/${query}`)
      .then((r) => live && (setRows(r), setError(null)))
      .catch((failure) => live && setError(errorMessage(failure, "Could not load the family's requests")));
    return () => {
      live = false;
    };
  }, [query]);

  return (
    <section aria-label="Everyone's requests">
      <ApprovalRecords />
      <div className="filters" role="group" aria-label="Filter requests">
        <div className="filters-people">
          <PeopleField label="People" value={people} onChange={setPeople} />
        </div>
        <SearchSelect aria-label="Department" value={department} onChange={(e) => setDepartment(e.target.value)}>
          <option value="">Any department</option>
          {Object.entries(DEPARTMENT_LABELS).map(([code, name]) => <option key={code} value={code}>{name}</option>)}
        </SearchSelect>
        <SearchSelect aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">Any status</option>
          <option value="open">Still open</option>
          <option value="approved">Approved</option>
          <option value="rejected">Rejected</option>
          <option value="returned">Returned</option>
          <option value="withdrawn">Withdrawn</option>
        </SearchSelect>
        <SearchSelect aria-label="Waiting" value={waiting} onChange={(e) => setWaiting(e.target.value)}>
          <option value="">Waiting any time</option>
          <option value="3">Open for more than 3 days</option>
          <option value="7">Open for more than a week</option>
          <option value="30">Open for more than a month</option>
        </SearchSelect>
        {rows ? <span className="filters-count muted">{rows.length} {rows.length === 1 ? "request" : "requests"}</span> : null}
      </div>
      {error ? <Notice tone="error">{error}</Notice> : null}
      {!rows && !error ? <LoadState label="Loading the family's requests" /> : null}
      {rows ? (
        rows.length ? (
          <ul className="plain-list">
            {rows.map((r) => (
              <li key={r.id}>
                <span>
                  <strong>{r.title}</strong>{r.title_hidden ? <span className="muted small"> (about a private record)</span> : null}
                  <span className="muted small block">
                    {[
                      DEPARTMENT_LABELS[r.department] || r.department,
                      r.requester ? `Asked by ${r.requester}` : null,
                      r.deciders.length ? `Decided by ${r.deciders.join(", ")}` : "No decider assigned",
                      OPEN_STATUSES.includes(r.status) ? `waiting ${r.waiting_days} ${r.waiting_days === 1 ? "day" : "days"}` : null,
                    ].filter(Boolean).join(" · ")}
                  </span>
                </span>
                <Status tone={statusTone(r.status)}>{labelFor(r.status)}</Status>
              </li>
            ))}
          </ul>
        ) : <p className="empty-line">No requests match these filters.</p>
      ) : null}
    </section>
  );
}
