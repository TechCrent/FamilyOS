"use client";

/**
 * The activity feed (Batch 15, G5): what happened in the family that the console may see, searchable by words.
 * A change or a withdrawal never edits the original. Both stay, tagged, and either one shows the pair.
 */
import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "@/lib/api";
import { pageOf } from "@/lib/paging";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { DEPARTMENT_LABELS } from "@/components/shell/navigation";
import { ErrorText } from "@/components/ui/ErrorText";
import { Pager } from "@/components/ui/Pager";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { Status } from "@/components/ui/Status";
import { formatRelative, type StatusTone } from "@/lib/format";

export type ActivityItem = {
  id: string;
  department: string;
  title: string;
  summary: string;
  occurred_at: string;
  actor?: string | null;
  actor_username?: string | null;
  correction?: "" | "corrected" | "withdrawn";
  corrects_id?: string | null;
  corrected_later?: { id: string; kind: "corrected" | "withdrawn" } | null;
};

/** The tag a row shows: what this event did to an earlier one, or what happened to it later. */
export function correctionStatus(item: ActivityItem): { label: string; tone: StatusTone } | null {
  if (item.corrected_later) return { label: item.corrected_later.kind === "withdrawn" ? "Withdrawn later" : "Changed later", tone: "warning" };
  if (item.correction === "withdrawn") return { label: "Withdrawn", tone: "warning" };
  if (item.correction === "corrected") return { label: "Correction", tone: "info" };
  return null;
}

export function ActivityFeed() {
  const [typed, setTyped] = useState("");
  const [words, setWords] = useState("");
  const [department, setDepartment] = useState("");
  const [items, setItems] = useState<ActivityItem[] | null>(null);
  const [pair, setPair] = useState<string[] | null>(null);
  const [page, setPage] = useState(1);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const t = setTimeout(() => setWords(typed.trim()), 350);
    return () => clearTimeout(t);
  }, [typed]);

  useEffect(() => {
    const token = getToken();
    if (!token) return;
    const params = new URLSearchParams({ limit: "200" });
    if (words) params.set("q", words);
    if (department) params.set("department", department);
    let live = true;
    apiFetch<ActivityItem[]>(`/activity/feed/?${params.toString()}`, { token, familyGroupId: getFamilyGroupId() })
      .then((rows) => { if (live) { setItems(rows); setPage(1); setError(null); } })
      .catch((err: Error) => live && setError(err.message));
    return () => { live = false; };
  }, [words, department]);

  const rows = useMemo(() => (pair ? (items || []).filter((r) => pair.includes(r.id)) : items || []), [items, pair]);
  const shown = pageOf(rows, page);

  return (
    <>
      {pair ? (
        <div className="filters">
          <p className="muted" style={{ margin: 0 }}>The original and its change, side by side.</p>
          <button className="ui-btn secondary small" type="button" onClick={() => { setPair(null); setPage(1); }}>All activity</button>
        </div>
      ) : (
        <div className="filters">
          <input type="search" aria-label="Search activity" placeholder="Words in what happened" value={typed}
            onChange={(e) => setTyped(e.target.value)} />
          <SearchSelect aria-label="Department" value={department} onChange={(e) => setDepartment(e.target.value)}>
            <option value="">All departments</option>
            {Object.entries(DEPARTMENT_LABELS).map(([code, label]) => <option key={code} value={code}>{label}</option>)}
          </SearchSelect>
        </div>
      )}
      {error ? <ErrorText>{error}</ErrorText> : null}
      {items && !rows.length ? <p className="empty-line">{words ? `Nothing matches “${words}”.` : "No activity yet."}</p> : null}
      <ol className="timeline">
        {shown.results.map((item) => {
          const tag = correctionStatus(item);
          const other = item.corrected_later?.id || item.corrects_id;
          const facts = [item.actor || item.actor_username, DEPARTMENT_LABELS[item.department], formatRelative(item.occurred_at)].filter(Boolean).join(" · ");
          const body = (
            <>
              <span className="timeline-title">{item.summary || item.title} {tag ? <Status tone={tag.tone}>{tag.label}</Status> : null}</span>
              <span className="timeline-meta">{facts}</span>
            </>
          );
          return (
            <li key={item.id} className="timeline-item">
              {other && !pair ? (
                <button type="button" className="timeline-body" aria-label={`${item.title}: show with its ${item.corrected_later ? "later change" : "original"}`}
                  onClick={() => { setPair([item.id, other]); setPage(1); }}>{body}</button>
              ) : <span className="timeline-body">{body}</span>}
            </li>
          );
        })}
      </ol>
      <Pager page={items ? shown : undefined} onChange={setPage} label="Activity pages" />
    </>
  );
}
