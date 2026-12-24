"use client";

import { PeopleField, usePeopleFilter } from "@/components/ui/PeopleFilter";
import { useCallback, useEffect, useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { DetailHeader, DetailSection } from "@/components/ui/Detail";
import { text } from "@/components/ui/FormDialog";
import { ListDetail, useOpenRecord } from "@/components/ui/ListDetail";
import { LoadState } from "@/components/ui/LoadState";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { ApprovalRecords } from "@/components/ApprovalRecords";
import { PersonPicker } from "@/components/ui/PersonPicker";
import { SectionNav } from "@/components/ui/SectionNav";
import { RecordList } from "@/components/ui/RecordList";
import { Status } from "@/components/ui/Status";
import { DEPARTMENT_LABELS } from "@/components/shell/navigation";
import { api, apiPost, errorMessage } from "@/lib/useApi";
import { getUsername } from "@/lib/session";
import { labelFor, statusTone } from "@/lib/format";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { useEvery } from "@/lib/useEvery";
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
  decisions: { decision: string; actor: string; for?: string | null; reason: string }[];
  discussions: { visibility: string; body: string; author: string }[];
};

type Decision = "approve" | "reject" | "return";

const DECISION: Record<Decision, { label: string; title: string; prompt: string; required: boolean; destructive?: boolean; done: string }> = {
  approve: { label: "Approve", title: "Approve this request", prompt: "Note for the record", required: false, done: "Approved." },
  return: { label: "Return", title: "Return for changes", prompt: "What needs to change?", required: true, done: "Returned to the requester." },
  reject: { label: "Reject", title: "Reject this request", prompt: "Why is it rejected?", required: true, destructive: true, done: "Rejected." },
};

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

  function decide(decision: Decision) {
    if (!openId || !detail) return;
    const spec = DECISION[decision];
    void askForm({
      title: spec.title,
      intro: detail.title,
      submitLabel: spec.label,
      destructive: spec.destructive,
      fields: [{ name: "reason", label: spec.prompt, type: "textarea", required: spec.required }],
      onSubmit: async (values) => {
        await apiPost(`/approvals/requests/${openId}/decide/`, { decision, reason: text(values, "reason") });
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

  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const section = params.get("section") === "family" ? "family" : "mine";
  const shown = openId && detail?.id === openId ? detail : null;
  const ownRequest = shown ? shown.requester === me : false;

  return (
    <div>
      <PageHeader
        title="Approvals"
        intro="Requests waiting for your decision, and every request in the family."
        note="You decide your own request only where nobody else can. Rejecting or returning a request needs a reason, which the requester sees."
      />
      <SectionNav
        label="Approval sections"
        sections={[{ id: "mine", label: "Waiting for you" }, { id: "family", label: "Everyone's requests" }]}
        value={section}
        onChange={(id) => router.replace(id === "mine" ? pathname : `${pathname}?section=${id}`, { scroll: false })}
      />
      {section === "family" ? <FamilyRequests /> : null}
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {notice ? <Notice onDismiss={() => setNotice(null)}>{notice}</Notice> : null}

      {section === "mine" && !queue && !error ? <LoadState label="Loading the queue" /> : null}
      {section === "mine" && queue ? (
        <ListDetail
          open={Boolean(openId)}
          onBack={() => setOpenId(null)}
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
                    <p className="prose request-summary">{shown.summary || "No summary was given."}</p>

                    <div className="decision-bar">
                      {ownRequest ? (
                        <p className="muted">You asked for this, so someone else decides it.</p>
                      ) : (
                        <>
                          <Button type="button" onClick={() => decide("approve")}>Approve</Button>
                          <Button type="button" variant="secondary" onClick={() => decide("return")}>Return for changes</Button>
                          <Button type="button" variant="destructive" onClick={() => decide("reject")}>Reject</Button>
                        </>
                      )}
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
