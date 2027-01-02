"use client";

import { useCallback, useEffect, useState } from "react";
import { RecordDocuments } from "@/components/RecordDocuments";
import { askConfirm, askForm } from "@/components/ui/ask";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { DetailHeader, DetailSection, Facts } from "@/components/ui/Detail";
import { list, optional, text, type FormValues } from "@/components/ui/FormDialog";
import { addEach, usePersonNames } from "@/lib/addMany";
import { ListDetail, useOpenRecord } from "@/components/ui/ListDetail";
import { LoadState } from "@/components/ui/LoadState";
import { NewButton } from "@/components/ui/NewButton";
import { Notice } from "@/components/ui/Notice";
import { RecordList } from "@/components/ui/RecordList";
import { Status } from "@/components/ui/Status";
import { api, apiPost, errorMessage } from "@/lib/useApi";
import { taskTone } from "@/lib/taskTone";
import { formatDate, formatDateTime, formatDue, labelFor, priorityLabel, statusTone } from "@/lib/format";
import { repeatFields, repeatFromValues, repeatLine, repeatProblem, TASK_MAX_EVERY } from "@/lib/repeatFields";
import { beforeLabel, choices, said } from "@/lib/reminderTimes";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { Part, Split } from "@/components/ui/Split";

export type Runner = (fn: () => Promise<unknown>, done?: string) => Promise<void>;

type Participant = { id: string; username: string; role: string; response: string; response_reason: string; is_me: boolean };
type Detail = {
  id: string;
  title: string;
  status: string;
  assignee: string | null;
  /** Everyone it's for: any one of them can do it. */
  assignees: string[];
  household?: { id: string; name: string } | null;
  for_name?: string | null;
  completed_by: string | null;
  due_date: string | null;
  due_time?: string | null;
  overdue: boolean;
  can_manage: boolean;
  is_mine: boolean;
  is_reviewer: boolean;
  is_verifier: boolean;
  requires_verification: boolean;
  accountable: string[];
  participants: Participant[];
  checklist: { id: string; text: string; done: boolean; done_by: string | null }[];
  subtasks: { id: string; title: string; status: string; assignee: string | null; due_date: string | null; overdue?: boolean }[];
  hidden_subtasks?: number;
  parent?: { id: string; title: string } | null;
  dependencies: { id: string; title: string; status: string; done: boolean }[];
  blockers: string[];
  comments: { id: string; author: string; kind: string; body: string; at: string }[];
  series: { id: string; frequency: string; interval: number; weekdays?: number[]; until: string | null; active: boolean } | null;
  reminder_days: number[];
  reminder_minutes: number[];
  reminders_snoozed_until: string | null;
  project: { id: string; name: string } | null;
  description?: string;
  priority?: string;
  can?: Record<string, boolean>;
  names?: Record<string, string>;
};
type Lite = { id: string; title: string };

export type ActionSubject = { id: string; title: string; status: string; is_mine: boolean; can_manage: boolean; requires_verification: boolean; can?: Record<string, boolean> };

const ROLE: Record<string, string> = { support: "Helping", reviewer: "Reviewer", verifier: "Verifier", watcher: "Kept informed" };
const ROLE_OPTIONS = [
  { value: "support", label: "Helping (supporting the assignee)" },
  { value: "reviewer", label: "Reviewer" },
  { value: "verifier", label: "Verifier" },
  { value: "watcher", label: "Keep informed" },
];
const FINISHED = ["completed", "verified", "cancelled", "archived"];

/**
 * One task beside the list. The first allowed action is the primary button and the rest sit
 * in the menu; every write goes through `run`, which refreshes the list and this record.
 */
export function TaskDetail<A extends { action: string; label: string; destructive?: boolean }>({
  id,
  actionsFor,
  onAct,
  others,
  projects,
  run,
  onOpen,
}: {
  id: string;
  actionsFor: (subject: ActionSubject) => A[];
  onAct: (subject: ActionSubject, action: A) => void;
  others: Lite[];
  projects: Lite[];
  run: Runner;
  onOpen: (id: string) => void;
}) {
  const [d, setD] = useState<Detail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState({ item: "", comment: "" });
  const [commentKind, setCommentKind] = useState("comment");
  const personName = usePersonNames("username");

  const load = useCallback(async () => {
    try {
      setD(await api<Detail>(`/tasks/${id}/`));
    } catch (failure) {
      setError(errorMessage(failure, "Could not load the task"));
    }
  }, [id]);

  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  /** A write from inside the record: the page runner refreshes the list; this reloads the record. */
  async function write(fn: () => Promise<unknown>, done?: string, reset?: Partial<typeof draft>) {
    // `run` reads the dialog flag before its first await, so dialog errors still reach the dialog.
    await run(fn, done);
    if (reset) setDraft((cur) => ({ ...cur, ...reset }));
    await load();
  }

  if (!d) return error ? <p className="ui-error" role="alert">{error}</p> : <LoadState label="Loading the task" />;

  const base = `/tasks/${d.id}`;
  const done = d.checklist.filter((c) => c.done).length;
  const counted = d.subtasks.filter((s) => s.status !== "cancelled");
  const finished = counted.filter((s) => s.status === "completed" || s.status === "verified").length;
  const working = d.is_mine || d.can_manage;
  const pending = d.participants.find((p) => p.is_me && p.response === "pending");
  const actions = actionsFor(d);
  const [primary, ...rest] = actions.filter((a) => !a.destructive);
  const destructive = actions.filter((a) => a.destructive);
  const can = d.can || {};
  const nameOf = (u: string | null | undefined) => (u ? d.names?.[u] || u : "");
  const structure = d.can ? Boolean(can.structure) : d.can_manage;

  function editTask() {
    void askForm({
      title: "Edit the task",
      submitLabel: "Save",
      fields: [
        { name: "title", label: "Title", type: "text", required: true, defaultValue: d!.title },
        { name: "description", label: "Description", type: "textarea", defaultValue: d!.description || "" },
        { name: "priority", label: "Priority", type: "select", defaultValue: d!.priority || "normal",
          options: ["critical", "high", "normal", "low", "optional"].map((x) => ({ value: x, label: priorityLabel(x) })) },
        { name: "due_date", label: "Due", type: "date", defaultValue: d!.due_date || "" },
        { name: "requires_verification", label: "Checked before it counts as done", type: "checkbox", defaultValue: d!.requires_verification },
      ],
      onSubmit: (v: FormValues) => write(() => apiPost(`${base}/`, {
        title: text(v, "title"), description: text(v, "description"), priority: text(v, "priority"),
        due_date: text(v, "due_date") || null, requires_verification: Boolean(v.requires_verification),
      }, "PATCH"), "Saved."),
    });
  }

  function assignTask() {
    void askForm({
      title: "Who is it for?",
      intro: "Choose one or more. Any one of them can do it.",
      submitLabel: "Save",
      fields: [{ name: "assignees", label: "People", type: "people", valueKey: "username", required: true, defaultValue: d!.assignees, help: d!.household ? `Someone who lives or works in ${d!.household.name}.` : undefined }],
      onSubmit: (v: FormValues) => write(() => apiPost(`${base}/assign/`, { assignees: list(v, "assignees") }), "Assigned."),
    });
  }

  async function removeDependency(id: string, title: string) {
    if (await askConfirm(`It will no longer wait for “${title}”.`, { title: "Stop waiting for this task?", confirmLabel: "Stop waiting", destructive: true })) {
      await write(() => apiPost(`/tasks/dependencies/${id}/`, undefined, "DELETE"), "It no longer waits for that task.");
    }
  }

  async function takeOff() {
    const names = d!.assignees.map(nameOf).join(" and ");
    if (await askConfirm("Nobody will be doing it until you choose someone again.", { title: `Take the task off ${names}?`, confirmLabel: "Take it off", destructive: true })) {
      await write(() => apiPost(`${base}/assign/`, { assignee: null }), "Taken off them.");
    }
  }

  function addPerson() {
    void askForm({
      title: "Add someone to this task",
      submitLabel: "Add",
      fields: [
        { name: "usernames", label: "People", type: "people", valueKey: "username", required: true, taken: [...(d?.assignees || []), ...(d?.participants || []).map((p) => p.username)] },
        { name: "role", label: "Their part", type: "select", required: true, defaultValue: "support", options: ROLE_OPTIONS },
      ],
      onSubmit: (v: FormValues) => write(() => addEach("usernames", list(v, "usernames"), personName, (username) => apiPost(`${base}/participants/`, { username, role: text(v, "role") })), "Added."),
    });
  }

  function handOver() {
    void askForm({
      title: "Hand this task over",
      intro: "They become the person doing it. Who owns it does not change.",
      submitLabel: "Hand over",
      fields: [
        { name: "username", label: "Hand to", type: "person", valueKey: "username", required: true, taken: d!.assignees },
        { name: "reason", label: "Why", type: "textarea", required: true },
      ],
      onSubmit: (v: FormValues) => write(() => apiPost(`${base}/handover/`, { username: text(v, "username"), reason: text(v, "reason") }), "Handed over."),
    });
  }

  function addSubtask() {
    void askForm({
      title: "Add a subtask",
      submitLabel: "Add",
      fields: [
        { name: "title", label: "Title", type: "text", required: true },
        { name: "assignee", label: "Who does it (optional)", type: "person", valueKey: "username" },
        { name: "due_date", label: "Due (optional)", type: "date" },
      ],
      onSubmit: (v: FormValues) => write(() => apiPost(`${base}/subtasks/`, {
        title: text(v, "title"), assignee: text(v, "assignee") || null, due_date: text(v, "due_date") || null,
      }), "Subtask added."),
    });
  }

  function addDependency() {
    void askForm({
      title: "This task waits for",
      submitLabel: "Add",
      fields: [
        {
          name: "depends_on_id", label: "Can't start until this is done", type: "select", required: true,
          options: others.filter((o) => o.id !== d!.id).map((o) => ({ value: o.id, label: o.title })),
        },
      ],
      onSubmit: (v: FormValues) => write(() => apiPost(`${base}/dependencies/`, { depends_on_id: text(v, "depends_on_id") })),
    });
  }

  function setRepeat() {
    void askForm({
      title: "Repeat this task",
      submitLabel: "Repeat",
      fields: repeatFields({ max: TASK_MAX_EVERY, untilMin: d?.due_date || undefined }),
      onSubmit: (v: FormValues) => {
        const problem = repeatProblem(v, { max: TASK_MAX_EVERY, start: d?.due_date });
        if (problem) throw new Error(problem);
        return write(() => apiPost(`${base}/repeat/`, repeatFromValues(v) || {}), "It now repeats.");
      },
    });
  }

  function setReminders() {
    const dated = !d!.due_time;
    const now = dated ? d!.reminder_days.map((x) => x * 1440) : d!.reminder_minutes;
    const times = choices(now, dated);
    void askForm({
      title: "Reminders",
      submitLabel: "Save",
      fields: times.map((m) => ({ name: `m${m}`, label: beforeLabel(m, dated), type: "checkbox" as const, defaultValue: now.includes(m) })),
      onSubmit: (v: FormValues) => {
        const chosen = times.filter((m) => v[`m${m}`] === true);
        return write(() => apiPost(`${base}/`, dated ? { reminder_days: chosen.map((m) => m / 1440) } : { reminder_minutes: chosen }, "PATCH"), "Reminders saved.");
      },
    });
  }

  function snooze() {
    void askForm({
      title: "Snooze reminders",
      submitLabel: "Snooze",
      fields: [{ name: "until", label: "Until", type: "date", required: true }],
      onSubmit: (v: FormValues) => write(() => apiPost(`${base}/snooze/`, { until: text(v, "until") }), "Reminders snoozed."),
    });
  }

  function declineRole(participantId: string) {
    void askForm({
      title: "Decline",
      submitLabel: "Decline",
      fields: [{ name: "reason", label: "Why can't you take this on?", type: "textarea", required: true }],
      onSubmit: (v: FormValues) => write(() => apiPost(`${base}/participants/${participantId}/`, { accept: false, reason: text(v, "reason") })),
    });
  }

  const subject: ActionSubject = d;
  const menu = [
    ...rest.map((a) => ({ label: a.label, onSelect: () => onAct(subject, a) })),
    { label: "Edit details", onSelect: editTask, hidden: !can.edit },
    { label: d.assignee ? "Change who it's for" : "Assign", onSelect: assignTask, hidden: !can.assign },
    { label: "Take it off them", onSelect: () => void takeOff(), hidden: !can.assign || !d.assignees.length, destructive: true },
    { label: "Hand over", onSelect: handOver, hidden: d.can ? !can.handover : !(d.is_mine && !FINISHED.includes(d.status)) },
    { label: "Add someone", onSelect: addPerson, hidden: !structure },
    { label: d.series ? "Stop repeating" : "Repeat", hidden: !structure || (!d.series && (!d.due_date || d.status === "proposed")) || (d.series ? !d.series.active : false),
      onSelect: () => (d.series ? void write(() => apiPost(`/tasks/series/${d.series!.id}/`, { action: "stop" }), "It no longer repeats.") : setRepeat()) },
    { label: "Reminders", onSelect: setReminders, hidden: !d.can_manage },
    { label: "Snooze reminders", onSelect: snooze, hidden: !((d.is_mine || d.can_manage) && d.due_date) },
    ...destructive.map((a) => ({ label: a.label, destructive: true, onSelect: () => onAct(subject, a) })),
  ];

  return (
    <article aria-label="Task details">
      <DetailHeader
        title={d.title}
        subtitle={d.due_date ? `${formatDue(d.due_date)}${d.due_time ? ` at ${d.due_time}` : ""}` : "No due date"}
        status={d.status}
        tone={taskTone(d)}
        primary={primary ? <Button type="button" onClick={() => onAct(subject, primary)}>{primary.label}</Button> : null}
        menu={<ActionMenu actions={menu} />}
      />
      {error ? <p className="ui-error" role="alert">{error}</p> : null}
      {d.blockers.length ? <Notice tone="error">{d.blockers.join(" · ")}</Notice> : null}

      {pending ? (
        <div className="inline-ask">
          <p>You&apos;ve been asked to be <strong>{(ROLE[pending.role] || pending.role).toLowerCase()}</strong> on this task.</p>
          <div className="cluster">
            <Button type="button" size="small" onClick={() => void write(() => apiPost(`${base}/participants/${pending.id}/`, { accept: true }), "Accepted.")}>Accept</Button>
            <Button type="button" size="small" variant="secondary" onClick={() => declineRole(pending.id)}>Decline</Button>
          </div>
        </div>
      ) : null}

      <Split label="Task">
        <Part label="Details">
          {d.description ? (
            <DetailSection title="Description" isEmpty={false} empty="">
              <p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{d.description}</p>
            </DetailSection>
          ) : null}
          <Facts
            items={[
              ["Household", d.household?.name || null],
              ["Pass it on to", d.for_name || null],
              ["Accountable", d.accountable.map(nameOf).join(", ") || "Nobody named"],
              [d.assignees.length > 1 ? "For any of" : "For", d.assignees.map(nameOf).join(", ") || "Nobody yet"],
              ["Done by", nameOf(d.completed_by) || null],
              ["Due", d.due_date ? `${formatDate(d.due_date)}${d.due_time ? ` at ${d.due_time}` : ""}` : null],
              ["Project", d.project?.name],
              ["Part of", d.parent ? <button key="parent" type="button" className="link" onClick={() => onOpen(d.parent!.id)}>{d.parent.title}</button> : null],
              ["Repeats", d.series ? `${repeatLine(d.series)}${d.series.active ? "" : " (stopped)"}` : null],
              ["Reminders", d.can_manage || d.is_mine ? (said(d.due_time ? d.reminder_minutes : d.reminder_days.map((x) => x * 1440), !d.due_time)) : null],
              ["Snoozed until", d.reminders_snoozed_until ? formatDate(d.reminders_snoozed_until) : null],
            ]}
          />

          <DetailSection
            title={d.checklist.length ? `Checklist · ${done} of ${d.checklist.length}` : "Checklist"}
            isEmpty={!d.checklist.length && !working}
            empty="No steps."
          >
            {d.checklist.length ? (
              <ul className="check-list">
                {d.checklist.map((c) => (
                  <li key={c.id}>
                    <label className="check">
                      <input
                        type="checkbox"
                        checked={c.done}
                        disabled={!working}
                        onChange={(e) => {
                          // Tick at once, then save; a failed save reloads the true state.
                          const ticked = e.target.checked;
                          setD({ ...d, checklist: d.checklist.map((x) => (x.id === c.id ? { ...x, done: ticked } : x)) });
                          void write(() => apiPost(`/tasks/checklist/${c.id}/`, { done: ticked }, "PATCH"));
                        }}
                      />
                      <span className={c.done ? "done" : undefined}>{c.text}</span>
                    </label>
                    {c.done_by ? <span className="muted small">{nameOf(c.done_by)}</span> : null}
                  </li>
                ))}
              </ul>
            ) : null}
            {working ? (
              <form className="inline-add" onSubmit={(e) => { e.preventDefault(); void write(() => apiPost(`${base}/checklist/`, { text: draft.item }), undefined, { item: "" }); }}>
                <input aria-label="New checklist step" value={draft.item} onChange={(e) => setDraft({ ...draft, item: e.target.value })} placeholder="Add a step" required />
                <Button type="submit" variant="secondary" size="small">Add</Button>
              </form>
            ) : null}
          </DetailSection>
        </Part>

        <Part label="People" count={d.participants.length}>
          <DetailSection
            title="People"
            isEmpty={!d.participants.length}
            empty="Nobody else is on this task."
            action={d.can_manage ? <Button type="button" variant="quiet" size="small" onClick={addPerson}>Add</Button> : null}
          >
            <ul className="plain-list">
              {d.participants.map((p) => (
                <li key={p.id}>
                  <span>
                    <strong>{nameOf(p.username)}</strong> <span className="muted small">{ROLE[p.role] || labelFor(p.role)}</span>
                  </span>
                  <span className="cluster">
                    <Status tone={statusTone(p.response)}>{labelFor(p.response)}{p.response_reason ? `: ${p.response_reason}` : ""}</Status>
                    {d.can_manage ? (
                      <Button type="button" size="small" variant="quiet" onClick={() => void write(() => apiPost(`${base}/participants/${p.id}/`, undefined, "DELETE"), "Removed.")}>Remove</Button>
                    ) : null}
                  </span>
                </li>
              ))}
            </ul>
          </DetailSection>
        </Part>

        <Part label="Subtasks" count={d.subtasks.length}>
          <DetailSection
            title={counted.length ? `Subtasks · ${finished} of ${counted.length} done` : "Subtasks"}
            isEmpty={!d.subtasks.length && !d.hidden_subtasks}
            empty="No subtasks."
            action={structure && !FINISHED.includes(d.status) ? <Button type="button" variant="quiet" size="small" onClick={addSubtask}>Add</Button> : null}
          >
            {d.subtasks.length ? (
              <ul className="plain-list">
                {d.subtasks.map((s) => (
                  <li key={s.id}>
                    <button type="button" className="link" onClick={() => onOpen(s.id)}>{s.title}</button>
                    <span className="cluster">
                      <span className="muted small">{s.assignee ? nameOf(s.assignee) : "Unassigned"}{s.due_date ? ` · ${formatDue(s.due_date)}` : ""}</span>
                      <Status tone={taskTone(s)} asOnHome>{labelFor(s.status)}</Status>
                    </span>
                  </li>
                ))}
              </ul>
            ) : null}
            {d.hidden_subtasks ? <p className="muted small">{d.hidden_subtasks} more you can&apos;t see.</p> : null}
          </DetailSection>

          <DetailSection
            title="Waits for"
            isEmpty={!d.dependencies.length}
            empty="It doesn't wait for anything."
            action={structure ? <Button type="button" variant="quiet" size="small" onClick={addDependency}>Add</Button> : null}
          >
            <ul className="plain-list">
              {d.dependencies.map((x) => (
                <li key={x.id}>
                  <span>{x.title}</span>
                  <span className="cluster">
                    <Status tone={x.done ? "success" : taskTone(x)} asOnHome>{x.done ? "Done" : labelFor(x.status)}</Status>
                    {structure ? (
                      <Button type="button" size="small" variant="quiet" onClick={() => void removeDependency(x.id, x.title)}>Remove</Button>
                    ) : null}
                  </span>
                </li>
              ))}
            </ul>
          </DetailSection>

          {d.can_manage ? (
            <DetailSection title="Project">
              <label className="ui-field inline">
                <span className="sr-only">Project</span>
                <SearchSelect aria-label="Project" value={d.project?.id ?? ""} onChange={(e) => void write(() => apiPost(`${base}/project/`, { project_id: e.target.value || null }), "Project updated.")}>
                  <option value="">No project</option>
                  {projects.map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}
                </SearchSelect>
              </label>
            </DetailSection>
          ) : null}
        </Part>

        {can.comment ? <Part label="Comments" count={d.comments.length}>
          <DetailSection title="Conversation">
            {d.comments.length ? (
              <ol className="thread">
                {d.comments.map((c) => (
                  <li key={c.id}>
                    <div className="thread-meta">
                      <strong>{nameOf(c.author)}</strong>
                      {c.kind !== "comment" ? <span className="badge">{labelFor(c.kind)}</span> : null}
                      <time className="muted small" dateTime={c.at}>{formatDateTime(c.at)}</time>
                    </div>
                    <p className="thread-body">{c.body}</p>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="empty-line">No messages yet.</p>
            )}
            <form className="composer" onSubmit={(e) => { e.preventDefault(); void write(() => apiPost(`${base}/comments/`, { body: draft.comment, kind: commentKind }), undefined, { comment: "" }); }}>
              <textarea aria-label="Message" rows={2} value={draft.comment} onChange={(e) => setDraft({ ...draft, comment: e.target.value })} placeholder="Write to everyone on this task" required />
              <div className="composer-bar">
                <SearchSelect aria-label="Kind of message" value={commentKind} onChange={(e) => setCommentKind(e.target.value)}>
                  <option value="comment">Comment</option>
                  <option value="question">Question</option>
                  <option value="progress">Progress update</option>
                </SearchSelect>
                <Button type="submit" size="small">Send</Button>
              </div>
            </form>
          </DetailSection>
        </Part> : null}
        {/* Documents on this record; hidden when not allowed. */}
        <Part label="Documents">
          <RecordDocuments recordType="Task" recordId={d.id} />
        </Part>
      </Split>
    </article>
  );
}

type Project = { id: string; name: string; objective: string; status: string; manager: string; members: string[]; target_date: string | null; total: number; done: number; percent: number; overdue: number; can_manage: boolean };
type Load = { person: string; open: number; overdue: number; critical: number };

export function ProjectsSection({ onChanged }: { onChanged: () => void }) {
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [workload, setWorkload] = useState<Load[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [openId, setOpenId] = useOpenRecord("project");

  const load = useCallback(async () => {
    try {
      setProjects(await api<Project[]>("/tasks/projects/"));
    } catch (failure) {
      setError(errorMessage(failure, "Could not load projects"));
    }
    try {
      setWorkload(await api<Load[]>("/tasks/workload/"));
    } catch {
      setWorkload(null); // only for people who manage family tasks
    }
  }, []);

  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  function newProject() {
    void askForm({
      title: "New project",
      submitLabel: "Start project",
      fields: [
        { name: "name", label: "Name", type: "text", required: true },
        { name: "objective", label: "Objective", type: "textarea" },
        { name: "members", label: "Members", type: "people", valueKey: "username" },
        { name: "target_date", label: "Target date", type: "date" },
      ],
      onSubmit: async (v: FormValues) => {
        await apiPost("/tasks/projects/", {
          name: text(v, "name"),
          objective: text(v, "objective"),
          members: list(v, "members"),
          target_date: optional(v, "target_date"),
        });
        await load();
        onChanged();
      },
    });
  }

  const open = projects?.find((p) => p.id === openId) || null;

  /** Changes to a project, for its manager or owner. */
  async function saveProject(id: string, body: Record<string, unknown>, done: string) {
    setError(null);
    await apiPost(`/tasks/projects/${id}/`, body, "PATCH");
    setNotice(done);
    await load();
    onChanged();
  }

  function editProject(p: Project) {
    void askForm({
      title: "Edit the project",
      submitLabel: "Save",
      fields: [
        { name: "name", label: "Name", type: "text", required: true, defaultValue: p.name },
        { name: "objective", label: "Objective", type: "textarea", defaultValue: p.objective },
        { name: "target_date", label: "Target date", type: "date", defaultValue: p.target_date || "" },
      ],
      onSubmit: (v: FormValues) => saveProject(p.id, { name: text(v, "name"), objective: text(v, "objective"), target_date: optional(v, "target_date") }, "Project saved."),
    });
  }

  function closeProject(p: Project, status: "completed" | "cancelled") {
    void askConfirm(status === "completed" ? "Mark the project finished?" : "Its tasks stay; the project is closed as cancelled.",
      { title: status === "completed" ? "Close the project" : "Cancel the project", confirmLabel: status === "completed" ? "Close it" : "Cancel project", destructive: status === "cancelled" })
      .then((ok) => (ok ? saveProject(p.id, { status }, status === "completed" ? "Project closed." : "Project cancelled.") : undefined))
      .catch((failure) => setError(errorMessage(failure, "Could not save")));
  }

  return (
    <section aria-label="Projects">
      <div className="section-head end">
        <h2 className="sr-only">Projects</h2>
        <NewButton onClick={newProject}>New project</NewButton>
      </div>
      {error ? <p role="alert" className="ui-error">{error}</p> : null}
      {notice ? <Notice onDismiss={() => setNotice(null)}>{notice}</Notice> : null}
      {!projects && !error ? <LoadState label="Loading projects" /> : null}
      {projects ? (
        <ListDetail
          crumbLevel={2}
          open={Boolean(open)}
          onBack={() => setOpenId(null)}
          crumb={projects.find((x) => x.id === openId)?.name}
          placeholder="Choose a project to see its progress and people."
          list={
            <RecordList
              label="Projects"
              selectedId={openId}
              onOpen={setOpenId}
              empty="No projects yet."
              items={projects.map((p) => ({
                id: p.id,
                title: p.name,
                facts: [`${p.done} of ${p.total} done`, p.target_date ? `Target ${formatDate(p.target_date)}` : null],
                status: p.status,
                flag: p.overdue ? { label: `${p.overdue} past due`, tone: "warning" } : null,
              }))}
            />
          }
          detail={
            open ? (
              <article>
                <DetailHeader title={open.name} subtitle={open.objective || undefined} status={open.status}
                  menu={open.can_manage ? <ActionMenu actions={[
                    { label: "Edit", onSelect: () => editProject(open) },
                    { label: "Close as finished", onSelect: () => closeProject(open, "completed"), hidden: ["completed", "cancelled"].includes(open.status) },
                    { label: "Reopen", onSelect: () => void saveProject(open.id, { status: "active" }, "Project reopened.").catch((f) => setError(errorMessage(f, "Could not save"))), hidden: !["completed", "cancelled"].includes(open.status) },
                    { label: "Cancel the project", destructive: true, onSelect: () => closeProject(open, "cancelled"), hidden: ["completed", "cancelled"].includes(open.status) },
                  ]} /> : null} />
                <div className="progress-block">
                  <div className="progress-figure">
                    <span className="progress-value num">{open.percent}%</span>
                    <span className="muted small">{open.done} of {open.total} tasks done{open.overdue ? ` · ${open.overdue} past due` : ""}</span>
                  </div>
                  <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={open.percent} aria-label="Done">
                    <span style={{ width: `${open.percent}%` }} />
                  </div>
                </div>
                <Facts
                  items={[
                    ["Manager", open.manager],
                    ["Members", open.members.join(", ") || "Nobody yet"],
                    ["Target", open.target_date ? formatDate(open.target_date) : null],
                  ]}
                />
              </article>
            ) : null
          }
        />
      ) : null}

      {workload ? (
        <section className="section-card workload">
          <div className="section-head">
            <h2>Who has what</h2>
          </div>
          <p className="muted small section-lead">Family tasks only. For planning; open work isn&apos;t a judgement of anyone.</p>
          <div className="ui-table-wrap">
            <table className="ui-table">
              <thead>
                <tr>
                  <th scope="col">Person</th>
                  <th scope="col" className="num">Open</th>
                  <th scope="col" className="num">Past due</th>
                  <th scope="col" className="num">Critical</th>
                </tr>
              </thead>
              <tbody>
                {workload.map((w) => (
                  <tr key={w.person}>
                    <td>{w.person}</td>
                    <td className="num">{w.open}</td>
                    <td className="num">{w.overdue || ""}</td>
                    <td className="num">{w.critical || ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}
    </section>
  );
}
