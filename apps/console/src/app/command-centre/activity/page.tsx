"use client";

/**
 * Activity: the family's log, as the administrator may read it.
 *
 * - Feed: what happened, searchable, with corrections linked to their originals (Batch 15, G5).
 * - Log: everything recorded that the console may see, newest first. The console's own
 *   changes are flagged, with any dispute against them. Private records' entries stay sealed.
 * - Disputes: members who disagree with a change, or with what an approver decided about money. Keep it with a reason, or
 *   change it.
 * - Full-log requests: members asking to read the whole log for 24 hours.
 */
import { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { asPage, withPage, type Page } from "@/lib/paging";
import { Pager } from "@/components/ui/Pager";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { DEPARTMENT_LABELS } from "@/components/shell/navigation";
import { Button } from "@/components/ui/Button";
import { ErrorText } from "@/components/ui/ErrorText";
import { LoadState } from "@/components/ui/LoadState";
import { PageHeader } from "@/components/ui/PageHeader";
import { PeopleField, usePeopleFilter } from "@/components/ui/PeopleFilter";
import { Status } from "@/components/ui/Status";
import { Tabs } from "@/components/ui/Tabs";
import { ActivityFeed } from "@/components/ActivityFeed";
import { askConfirm, askText } from "@/components/ui/ask";
import { MoneyDisputes } from "@/components/MoneyDisputes";
import { VoteLine, type Vote } from "@/components/VoteLine";
import { useToast } from "@/components/ui/Toast";
import { formatDate, formatRelative, formatTime, type StatusTone } from "@/lib/format";
import { DATE_MIN, dateMax } from "@/lib/dates";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { saveExport, type ExportFile } from "@/components/ApprovalRecords";

type Entry = {
  id: string;
  department: string;
  action: string;
  summary: string;
  actor: string | null;
  by_admin: boolean;
  disputes: string[];
  created_at: string;
};

type Dispute = {
  id: string;
  status: string;
  status_label: string;
  reason: string;
  answer: string;
  undo_note: string;
  raised_by: string;
  created_at: string;
  entry: { id: string; summary: string; department: string; created_at: string };
  vote: Vote;
  can_answer: boolean;
};

type FullLog = {
  id: string;
  status: string;
  status_label: string;
  reason: string;
  answer: string;
  requester: string;
  created_at: string;
  expires_at: string | null;
  open_now: boolean;
  vote: Vote;
  can_decide: boolean;
};

const TONE: Record<string, StatusTone> = {
  open: "warning", pending: "warning", vote: "info", upheld: "danger", kept: "neutral", undone: "success",
  dismissed: "neutral", refused: "neutral", granted: "success", rejected: "neutral",
};

function call<T>(path: string, init: { method?: string; body?: unknown } = {}) {
  return apiFetch<T>(path, {
    token: getToken(),
    familyGroupId: getFamilyGroupId(),
    method: init.method,
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
  });
}

function dayOf(iso: string) {
  const d = new Date(iso);
  if (d.toDateString() === new Date().toDateString()) return "Today";
  if (d.toDateString() === new Date(Date.now() - 86_400_000).toDateString()) return "Yesterday";
  return formatDate(d, { weekday: true });
}

const TABS = [
  { id: "feed", label: "Feed" },
  { id: "log", label: "Log" },
  { id: "disputes", label: "Disputes" },
  { id: "full-log", label: "Full-log requests" },
];

export default function ActivityPage() {
  return <Suspense fallback={null}><Activity /></Suspense>;
}

function Activity() {
  const wanted = useSearchParams().get("tab");  // a notice opens its own tab
  const [tab, setTab] = useState(TABS.some((t) => t.id === wanted) ? String(wanted) : "feed");
  const [counts, setCounts] = useState<{ disputes: number; money: number; fullLog: number }>({ disputes: 0, money: 0, fullLog: 0 });
  const countDisputes = useCallback((n: number) => setCounts((c) => ({ ...c, disputes: n })), []);
  const countMoney = useCallback((n: number) => setCounts((c) => ({ ...c, money: n })), []);
  const countFullLog = useCallback((n: number) => setCounts((c) => ({ ...c, fullLog: n })), []);
  const disputed = counts.disputes + counts.money;
  const tabs = TABS.map((t) =>
    t.id === "disputes" && disputed ? { ...t, label: `Disputes (${disputed})` }
      : t.id === "full-log" && counts.fullLog ? { ...t, label: `Full-log requests (${counts.fullLog})` } : t,
  );
  return (
    <div>
      <PageHeader
        title="Activity"
        intro="Everything recorded in the family that the console may see, newest first."
        note="The log can't be changed. Entries about private records stay sealed until access is granted."
      />
      <Tabs label="Activity" tabs={tabs} value={tab} onChange={setTab} />
      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        {tab === "feed" ? <ActivityFeed /> : null}
        {tab === "log" ? <Log /> : null}
        {tab === "disputes" ? <MoneyDisputes onCount={countMoney} /> : null}
        {tab === "disputes" ? <Disputes onCount={countDisputes} /> : null}
        {tab === "full-log" ? <FullLogRequests onCount={countFullLog} /> : null}
      </div>
    </div>
  );
}

function Log() {
  const [items, setItems] = useState<Page<Entry> | null>(null);
  const [page, setPage] = useState(1);
  const [department, setDepartment] = useState("");
  const [adminOnly, setAdminOnly] = useState(false);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [people, setPeople] = usePeopleFilter();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const params = new URLSearchParams();
    if (department) params.set("department", department);
    if (adminOnly) params.set("admin", "1");
    if (from) params.set("from", from);
    if (to) params.set("to", to);
    if (people.length) params.set("person", people.join(","));
    const q = params.toString() ? `?${params}` : "";
    // 10 at a time from the server, with page numbers.
    call<Page<Entry> | Entry[]>(withPage(`/audit/${q}`, page))
      .then((rows) => { setItems(asPage(rows, page)); setError(null); })
      .catch((err: Error) => setError(err.message));
  }, [department, adminOnly, from, to, people, page]);
  // A new filter starts again at page 1.
  const filterKey = [department, adminOnly, from, to, people.join(",")].join("|");
  const [seenFilter, setSeenFilter] = useState(filterKey);
  if (seenFilter !== filterKey) {
    setSeenFilter(filterKey);
    setPage(1);
  }

  const [exporting, setExporting] = useState<string | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);
  async function exportLog(file: "csv" | "pdf") {
    const params = new URLSearchParams({ from, to, file });
    if (department) params.set("department", department);
    if (adminOnly) params.set("admin", "1");
    if (people.length) params.set("person", people.join(","));
    setExporting(file);
    setExportError(null);
    try {
      saveExport(await call<ExportFile>(`/audit/export/?${params}`));
    } catch (err) {
      setExportError(err instanceof Error ? err.message : "Couldn't export the log.");
    } finally {
      setExporting(null);
    }
  }

  const groups = new Map<string, Entry[]>();
  for (const item of items?.results || []) groups.set(dayOf(item.created_at), [...(groups.get(dayOf(item.created_at)) || []), item]);

  return (
    <>
      <div className="filters">
        <PeopleField label="Done by" value={people} onChange={setPeople} />
        <SearchSelect aria-label="Department" value={department} onChange={(e) => setDepartment(e.target.value)}>
          <option value="">All departments</option>
          {Object.entries(DEPARTMENT_LABELS).map(([code, label]) => <option key={code} value={code}>{label}</option>)}
        </SearchSelect>
        <label className="inline-check">
          <input type="checkbox" checked={adminOnly} onChange={(e) => setAdminOnly(e.target.checked)} /> Admin changes only
        </label>
        <label className="ui-field inline">
          <span>From</span>
          <input type="date" min={DATE_MIN} max={dateMax()} value={from} onChange={(e) => setFrom(e.target.value)} />
        </label>
        <label className="ui-field inline">
          <span>To</span>
          <input type="date" min={DATE_MIN} max={dateMax()} value={to} onChange={(e) => setTo(e.target.value)} />
        </label>
      </div>
      <div className="filters">
        <Button variant="secondary" size="small" disabled={!from || !to || exporting !== null} onClick={() => void exportLog("csv")}>
          {exporting === "csv" ? "Exporting" : "Export CSV"}
        </Button>
        <Button variant="secondary" size="small" disabled={!from || !to || exporting !== null} onClick={() => void exportLog("pdf")}>
          {exporting === "pdf" ? "Exporting" : "Export PDF"}
        </Button>
        {!from || !to ? <span className="muted">Choose From and To dates to export that stretch of the log.</span> : null}
      </div>
      {exportError ? <ErrorText>{exportError}</ErrorText> : null}
      {error ? <ErrorText>{error}</ErrorText> : null}
      {!items && !error ? <LoadState label="Loading the log" /> : null}
      {items && items.count === 0 && !error ? <p className="empty-line">Nothing recorded that the console may see.</p> : null}
      {[...groups.entries()].map(([day, rows]) => (
        <section key={day} className="activity-day" aria-label={day}>
          <h2 className="inbox-day-title">{day}</h2>
          <ol className="timeline">
            {rows.map((item) => (
              <li key={item.id} className={item.disputes.some((d) => ["open", "vote", "upheld"].includes(d)) ? "timeline-item marked" : item.by_admin ? "timeline-item raised" : "timeline-item"}>
                <span className="timeline-body">
                  <span className="timeline-title">{item.summary}</span>
                  <span className="timeline-meta">
                    <time dateTime={item.created_at}>{formatTime(item.created_at)}</time>
                    {" · "}{item.actor || "System"}
                    {" · "}{DEPARTMENT_LABELS[item.department] || item.department}
                    {item.by_admin ? " · Admin change" : ""}
                    {item.disputes.length ? ` · Disputed (${item.disputes.join(", ")})` : ""}
                  </span>
                </span>
              </li>
            ))}
          </ol>
        </section>
      ))}
      <Pager page={items || undefined} onChange={setPage} label="Log pages" />
    </>
  );
}

function Disputes({ onCount }: { onCount: (n: number) => void }) {
  const [rows, setRows] = useState<Dispute[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const toast = useToast();
  const load = useCallback(() => {
    call<Dispute[]>("/audit/disputes/")
      .then((r) => { setRows(r); onCount(r.filter((d) => d.can_answer).length); })
      .catch((err: Error) => setError(err.message));
  }, [onCount]);
  useEffect(() => { load(); }, [load]);

  async function answer(d: Dispute, decision: "keep" | "undo") {
    const reason = await askText(decision === "keep" ? "Why keep the change?" : "How was it undone?", {
      title: decision === "keep" ? "Keep the change" : "Undo the change",
    });
    if (!reason) return;
    try {
      await call(`/audit/disputes/${d.id}/answer/`, { method: "POST", body: { decision, reason } });
      toast(decision === "keep" ? "Kept. The member can still call a family vote." : "Recorded as undone.");
      load();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  if (error) return <ErrorText>{error}</ErrorText>;
  if (!rows) return <LoadState label="Loading disputes" />;
  if (!rows.length) return <p className="empty-line">No one has disputed a change made here.</p>;
  return (
    <ul className="record-cards">
      {rows.map((d) => (
        <li key={d.id} className="record-card">
          <div className="record-card-head">
            <strong>{d.entry.summary}</strong>
            <Status tone={TONE[d.status] || "neutral"}>{d.status_label}</Status>
          </div>
          <p className="muted small">
            {DEPARTMENT_LABELS[d.entry.department] || d.entry.department} · changed {formatRelative(d.entry.created_at)} · disputed by {d.raised_by} {formatRelative(d.created_at)}
          </p>
          <p>“{d.reason}”</p>
          {d.answer ? <p className="muted">Your answer: {d.answer}</p> : null}
          {d.undo_note && d.undo_note !== d.answer ? <p className="muted">Undone: {d.undo_note}</p> : null}
          <VoteLine vote={d.vote} />
          {d.status === "upheld" ? <p className="muted small">The family voted to undo this. Undo it, then record how.</p> : null}
          {d.can_answer ? (
            <div className="row-actions">
              {d.status === "open" ? <Button variant="secondary" size="small" onClick={() => void answer(d, "keep")}>Keep, with a reason</Button> : null}
              <Button size="small" onClick={() => void answer(d, "undo")}>Record as undone</Button>
            </div>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

function FullLogRequests({ onCount }: { onCount: (n: number) => void }) {
  const [rows, setRows] = useState<FullLog[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const toast = useToast();
  const load = useCallback(() => {
    call<FullLog[]>("/audit/full-log/requests/")
      .then((r) => { setRows(r); onCount(r.filter((x) => x.can_decide).length); })
      .catch((err: Error) => setError(err.message));
  }, [onCount]);
  useEffect(() => { load(); }, [load]);

  async function decide(row: FullLog, decision: "approve" | "refuse") {
    let answer = "";
    if (decision === "refuse") {
      const text = await askText("Why refuse? The member can still call a family vote.", { title: "Refuse the request", allowEmpty: true });
      if (text === null) return;
      answer = text;
    } else if (!(await askConfirm(`${row.requester} will be able to read the whole family log for 24 hours.`, { title: "Open the full log", confirmLabel: "Open it" }))) {
      return;
    }
    try {
      await call(`/audit/full-log/requests/${row.id}/decide/`, { method: "POST", body: { decision, answer } });
      toast(decision === "approve" ? "The full log is open to them for 24 hours." : "Refused.");
      load();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  if (error) return <ErrorText>{error}</ErrorText>;
  if (!rows) return <LoadState label="Loading requests" />;
  if (!rows.length) return <p className="empty-line">No one has asked to see the full log.</p>;
  return (
    <ul className="record-cards">
      {rows.map((r) => (
        <li key={r.id} className="record-card">
          <div className="record-card-head">
            <strong>{r.requester}</strong>
            <Status tone={TONE[r.status] || "neutral"}>{r.open_now ? "Open now" : r.status_label}</Status>
          </div>
          <p className="muted small">Asked {formatRelative(r.created_at)}{r.open_now && r.expires_at ? ` · open until ${formatDate(r.expires_at)} ${formatTime(r.expires_at)}` : ""}</p>
          <p>“{r.reason}”</p>
          {r.answer ? <p className="muted">Your answer: {r.answer}</p> : null}
          <VoteLine vote={r.vote} />
          {r.can_decide ? (
            <div className="row-actions">
              <Button size="small" onClick={() => void decide(r, "approve")}>Open for 24 hours</Button>
              <Button variant="secondary" size="small" onClick={() => void decide(r, "refuse")}>Refuse</Button>
            </div>
          ) : null}
        </li>
      ))}
    </ul>
  );
}
