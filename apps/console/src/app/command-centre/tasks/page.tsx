"use client";

import { PeopleField, usePeopleFilter } from "@/components/ui/PeopleFilter";
import { useCallback, useEffect, useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { askForm } from "@/components/ui/ask";
import { isDialogSubmitting, list, optional, text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { ListDetail, useOpenRecord } from "@/components/ui/ListDetail";
import { LoadState } from "@/components/ui/LoadState";
import { householdBody, householdWhoField, type HouseholdChoice } from "@/lib/householdTasks";
import { NewButton } from "@/components/ui/NewButton";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { RecordList } from "@/components/ui/RecordList";
import { taskTone } from "@/lib/taskTone";
import { useMembers } from "@/components/ui/PersonPicker";
import { SectionNav } from "@/components/ui/SectionNav";
import { api, apiPost, errorMessage } from "@/lib/useApi";
import { formatDue, priorityLabel } from "@/lib/format";
import { repeatFields, repeatFromValues, repeatProblem, TASK_MAX_EVERY } from "@/lib/repeatFields";
import { subtaskBodies, SubtasksField } from "./subtasks";
import { ProjectsSection, TaskDetail, type ActionSubject, type Runner } from "./detail";
import { SearchSelect } from "@/components/ui/SearchSelect";

export type Task = {
  id: string;
  title: string;
  kind: string;
  status: string;
  priority: string;
  due_date: string | null;
  due_time?: string | null;
  owner_type: string;
  household?: { id: string; name: string } | null;
  for_name?: string | null;
  assignee: string | null;
  /** Everyone it's for: any one of them can do it. The first is `assignee`. */
  assignees: string[];
  created_by: string;
  requires_verification: boolean;
  completion_claimed_by: string | null;
  category: { id: string; name: string } | null;
  can_manage: boolean;
  is_mine: boolean;
  overdue: boolean;
  parent_id: string | null;
  subtasks_done?: number;
  subtasks_total?: number;
  project: { id: string; name: string } | null;
  series_id: string | null;
};

type Category = { id: string; name: string };

export const STATUS_LABELS: Record<string, string> = {
  draft: "Draft",
  proposed: "Proposed",
  awaiting_assignment: "Awaiting assignment",
  assigned: "Assigned",
  accepted: "Accepted",
  in_progress: "In progress",
  on_hold: "On hold",
  blocked: "Blocked",
  under_review: "Under review",
  completed: "Completed",
  verified: "Verified",
  rejected: "Completion rejected",
  cancelled: "Cancelled",
};

const PRIORITIES = ["critical", "high", "normal", "low", "optional"];

const SECTIONS = [
  { id: "tasks", label: "Tasks" },
  { id: "projects", label: "Projects" },
];

export type TaskAction = { action: string; label: string; reason?: boolean; destructive?: boolean };

const ORDER: TaskAction[] = [
  { action: "accept", label: "Accept" },
  { action: "start", label: "Start" },
  { action: "submit", label: "Mark done" },
  { action: "approve", label: "Approve the work" },
  { action: "reject", label: "Send back", reason: true },
  { action: "verify", label: "Verify" },
  { action: "publish", label: "Publish" },
  { action: "propose", label: "Propose it" },
  { action: "hold", label: "Put on hold" },
  { action: "block", label: "Report a blocker", reason: true },
  { action: "reopen", label: "Reopen", reason: true },
  { action: "archive", label: "Archive" },
  { action: "restore", label: "Restore" },
  { action: "decline", label: "Decline", reason: true, destructive: true },
  { action: "cancel", label: "Cancel task", reason: true, destructive: true },
];

// The task detail carries the server's own answer (`can`); list rows fall back to the mirror below.
export function actionsFor(t: ActionSubject): TaskAction[] {
  if (t.can) {
    const can = t.can;
    return ORDER.filter((a) => can[a.action]).map((a) =>
      a.action === "submit" ? { ...a, label: t.requires_verification ? "Submit for review" : "Mark done" } : a);
  }
  const out: TaskAction[] = [];
  if (t.is_mine) {
    if (t.status === "assigned") out.push({ action: "accept", label: "Accept" });
    if (["assigned", "accepted", "on_hold", "blocked", "rejected"].includes(t.status)) out.push({ action: "start", label: "Start" });
    if (["accepted", "in_progress"].includes(t.status))
      out.push({ action: "submit", label: t.requires_verification ? "Submit for review" : "Mark done" });
    if (t.status === "assigned") out.push({ action: "decline", label: "Decline", reason: true, destructive: true });
    if (["accepted", "in_progress", "on_hold"].includes(t.status)) out.push({ action: "block", label: "Report a blocker", reason: true });
  }
  if (t.can_manage) {
    if (["draft", "proposed"].includes(t.status)) out.push({ action: "publish", label: "Publish" });
    if (t.status === "under_review") {
      out.push({ action: "approve", label: "Approve the work" });
      out.push({ action: "reject", label: "Send back", reason: true });
    }
    if (t.status === "completed") out.push({ action: "verify", label: "Verify" });
    if (["completed", "verified"].includes(t.status)) out.push({ action: "reopen", label: "Reopen", reason: true });
    if (!["completed", "verified", "cancelled"].includes(t.status))
      out.push({ action: "cancel", label: "Cancel task", reason: true, destructive: true });
  }
  return out;
}

const REASON_PROMPT: Record<string, string> = {
  decline: "Why can't you take this on?",
  block: "What is blocking it?",
  reject: "What needs redoing?",
  reopen: "Why reopen it?",
  cancel: "Why cancel it?",
};

export default function TasksPage() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const section = params.get("section") === "projects" ? "projects" : "tasks";
  const [openId, setOpenId] = useOpenRecord();
  const [tasks, setTasks] = useState<Task[] | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [projects, setProjects] = useState<{ id: string; title: string }[]>([]);
  // The administrator view: people, then the tab's own filters.
  const [people, setPeople] = usePeopleFilter();
  const [role, setRole] = useState("");
  const [status, setStatus] = useState("");
  const [due, setDue] = useState("");
  const [overdue, setOverdue] = useState(false);
  const [category, setCategory] = useState("");
  const [project, setProject] = useState("");
  const [priority, setPriority] = useState("");
  const [ownerType, setOwnerType] = useState("");
  // The households whose tasks this person may see: they are part of the family, so they sit under it in "New task" and in the filter.
  const [homes, setHomes] = useState<HouseholdChoice[]>([]);
  const { members } = useMembers();
  const nameOf = useCallback(
    (username: string | null) => (username ? members.find((m) => m.username === username)?.display_name || username : ""),
    [members],
  );
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const query = useMemo(() => {
    const q = new URLSearchParams();
    if (people.length) q.set("person", people.join(","));
    if (people.length && role) q.set("role", role);
    if (status) q.set("status", status);
    if (overdue) q.set("overdue", "1");
    if (due) {
      const today = new Date();
      const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
      const until = new Date(today);
      until.setDate(today.getDate() + (due === "week" ? 7 : 31));
      q.set("due_from", iso(today));
      q.set("due_to", iso(until));
    }
    if (category) q.set("category", category);
    if (project) q.set("project", project);
    if (priority) q.set("priority", priority);
    if (ownerType === "family_all") q.set("owner_type", "family,household");
    else if (ownerType.startsWith("hh:")) { q.set("owner_type", "household"); q.set("household", ownerType.slice(3)); }
    else if (ownerType) q.set("owner_type", ownerType);
    return q.toString() ? `?${q}` : "";
  }, [people, role, status, overdue, due, category, project, priority, ownerType]);
  const filtered = Boolean(people.length || status || overdue || due || category || project || priority || ownerType);
  function clearFilters() {
    setPeople([]);
    setRole("");
    setStatus("");
    setDue("");
    setOverdue(false);
    setCategory("");
    setProject("");
    setPriority("");
    setOwnerType("");
  }

  const load = useCallback(async () => {
    const [t, c, p] = await Promise.all([
      api<Task[]>(`/tasks/${query}`),
      api<Category[]>("/tasks/categories/"),
      api<{ id: string; name: string }[]>("/tasks/projects/"),
    ]);
    setTasks(t);
    setCategories(c);
    api<HouseholdChoice[]>("/tasks/households/").then(setHomes).catch(() => undefined);
    setProjects(p.map((x) => ({ id: x.id, title: x.name })));
  }, [query]);

  useEffect(() => {
    let live = true;
    void Promise.resolve().then(load).catch((failure) => live && setError(errorMessage(failure, "Could not load tasks")));
    return () => {
      live = false;
    };
  }, [load]);

  const run: Runner = useCallback(
    async (fn, done) => {
      const fromDialog = isDialogSubmitting();
      setError(null);
      setNotice(null);
      try {
        await fn();
      } catch (failure) {
        if (fromDialog) throw failure;
        setError(errorMessage(failure));
        return;
      }
      if (done) setNotice(done);
      try {
        await load();
      } catch (failure) {
        setError(`Saved, but the list could not refresh: ${errorMessage(failure)}`);
      }
    },
    [load],
  );

  function chooseSection(id: string) {
    router.replace(id === "tasks" ? pathname : `${pathname}?section=${id}`, { scroll: false });
  }

  async function newTask() {
    const homeList = homes.length ? homes : await api<HouseholdChoice[]>("/tasks/households/").catch(() => [] as HouseholdChoice[]);
    const whole = (v: FormValues) => !homeList.length || text(v, "whose") === "family";
    void askForm({
      title: "New task",
      submitLabel: "Create task",
      intro: "A task is work someone has to finish. For something people attend, add an event in Calendar. Choose more than one person if any one of them can do it.",
      fields: [
        ...(homeList.length ? [{ name: "whose", label: "Whose in the family", type: "select", required: true, defaultValue: "family", options: [{ value: "family", label: "The whole family" }, ...homeList.map((h) => ({ value: h.id, label: h.name }))] } satisfies FieldSpec] : []),
        { name: "title", label: "Title", type: "text", required: true },
        { name: "description", label: "Description (optional)", type: "textarea", placeholder: "Anything they need to know" },
        { name: "assignees", label: "For", type: "people", valueKey: "username", when: whole },
        ...homeList.map((h) => householdWhoField(h, `who_${h.id}`, (v) => text(v, "whose") === h.id)),
        { name: "priority", label: "Priority", type: "select", required: true, defaultValue: "normal", options: PRIORITIES.map((p) => ({ value: p, label: priorityLabel(p) })), when: whole },
        { name: "due_date", label: "Due", type: "date" },
        { name: "due_time", label: "Due time (optional)", type: "time", help: "Overdue from this time on the day.", when: whole },
        ...repeatFields({ optional: true, max: TASK_MAX_EVERY }),
        { name: "category_id", label: "Category", type: "select", placeholder: "None", options: categories.map((c) => ({ value: c.id, label: c.name })), when: whole },
        { name: "requires_verification", label: "Completion must be reviewed by someone else", type: "checkbox" },
        { name: "subtasks", label: "Subtasks (optional)", type: "custom", render: (value, onChange) => <SubtasksField value={value} onChange={onChange} />, when: whole },
      ],
      onSubmit: (v: FormValues) => {
        const problem = repeatProblem(v, { max: TASK_MAX_EVERY, start: optional(v, "due_date") });
        if (problem) throw new Error(problem);
        const repeat = repeatFromValues(v);
        const home = homeList.find((h) => h.id === text(v, "whose"));
        if (home) return run(() => apiPost("/tasks/", householdBody(home, v, `who_${home.id}`)), "Task created.");
        return run(
          () =>
            apiPost("/tasks/", {
              title: text(v, "title"),
              description: optional(v, "description") || undefined,
              owner_type: "family",
              assignees: list(v, "assignees"),
              priority: text(v, "priority"),
              due_date: optional(v, "due_date") || undefined,
              due_time: (optional(v, "due_date") && optional(v, "due_time")) || undefined,
              category_id: optional(v, "category_id") || undefined,
              requires_verification: Boolean(v.requires_verification),
              subtasks: subtaskBodies(text(v, "subtasks")),
              ...(repeat ? { repeat } : {}),
            }),
          "Task created.",
        );
      },
    });
  }

  async function act(task: ActionSubject, a: TaskAction) {
    let reason = "";
    if (a.reason) {
      const values = await askForm({
        title: `${a.label}: ${task.title}`,
        submitLabel: a.label,
        destructive: a.destructive,
        fields: [{ name: "reason", label: REASON_PROMPT[a.action] || "Reason", type: "textarea", required: true }],
      });
      if (!values) return;
      reason = text(values, "reason");
    }
    await run(() => apiPost(`/tasks/${task.id}/actions/`, { action: a.action, reason }), `${a.label}: done.`);
  }

  // A deep link or a subtask may open a task the current filter hides; the detail loads it by id.
  const open = openId;
  const lite = (tasks || []).map((t) => ({ id: t.id, title: t.title }));

  return (
    <div>
      <PageHeader
        title="Tasks"
        intro="Every family task, for anyone in the family. Personal tasks stay private unless their owner grants you read-only access. New tasks here belong to the family."
        action={section === "tasks" ? <NewButton onClick={() => void newTask()}>New task</NewButton> : null}
      />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {notice ? <Notice onDismiss={() => setNotice(null)}>{notice}</Notice> : null}

      <SectionNav crumb={1} label="Task sections" sections={SECTIONS} value={section} onChange={chooseSection} />

      {section === "projects" ? (
        <ProjectsSection onChanged={() => void load()} />
      ) : (
        <>
          <div className="filters" role="group" aria-label="Filter tasks">
            <div className="filters-people">
              <PeopleField label="People" value={people} onChange={setPeople} />
            </div>
            {people.length ? (
              <label className="ui-field inline">
                <span className="sr-only">How they are involved</span>
                <SearchSelect value={role} onChange={(event) => setRole(event.target.value)} aria-label="How they are involved">
                  <option value="">Any involvement</option>
                  <option value="assigned">Assigned to them</option>
                  <option value="created">Created by them</option>
                  <option value="owner">Owned by them</option>
                  <option value="involved">They are involved</option>
                </SearchSelect>
              </label>
            ) : null}
            <label className="ui-field inline">
              <span className="sr-only">Status</span>
              <SearchSelect value={status} onChange={(event) => setStatus(event.target.value)} aria-label="Status">
                <option value="">Any status</option>
                {Object.entries(STATUS_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </SearchSelect>
            </label>
            <label className="ui-field inline">
              <span className="sr-only">Due</span>
              <SearchSelect value={due} onChange={(event) => setDue(event.target.value)} aria-label="Due">
                <option value="">Any due date</option>
                <option value="week">Due in the next 7 days</option>
                <option value="month">Due in the next 31 days</option>
              </SearchSelect>
            </label>
            <label className="ui-field inline">
              <span className="sr-only">Category</span>
              <SearchSelect value={category} onChange={(event) => setCategory(event.target.value)} aria-label="Category">
                <option value="">Any category</option>
                {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </SearchSelect>
            </label>
            <label className="ui-field inline">
              <span className="sr-only">Project</span>
              <SearchSelect value={project} onChange={(event) => setProject(event.target.value)} aria-label="Project">
                <option value="">Any project</option>
                {projects.map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}
              </SearchSelect>
            </label>
            <label className="ui-field inline">
              <span className="sr-only">Priority</span>
              <SearchSelect value={priority} onChange={(event) => setPriority(event.target.value)} aria-label="Priority">
                <option value="">Any priority</option>
                {PRIORITIES.map((p) => <option key={p} value={p}>{priorityLabel(p)}</option>)}
              </SearchSelect>
            </label>
            <label className="ui-field inline">
              <span className="sr-only">Whose task</span>
              <SearchSelect value={ownerType} onChange={(event) => setOwnerType(event.target.value)} aria-label="Whose task">
                <option value="">Anyone&apos;s</option>
                <option value="family_all">The family&apos;s, households too</option>
                <option value="family">The whole family&apos;s only</option>
                <option value="household">Any household&apos;s</option>
                {homes.map((h) => <option key={h.id} value={`hh:${h.id}`}>A household: {h.name}</option>)}
                <option value="personal">Personal (with access)</option>
                <option value="property">A property&apos;s</option>
                <option value="business">A business&apos;s (with access)</option>
              </SearchSelect>
            </label>
            <label className="check">
              <input type="checkbox" checked={overdue} onChange={(event) => setOverdue(event.target.checked)} />
              <span>Overdue only</span>
            </label>
            {filtered ? <button type="button" className="link small" onClick={clearFilters}>Clear filters</button> : null}
            {tasks ? <span className="filters-count muted">{tasks.length} {tasks.length === 1 ? "task" : "tasks"}</span> : null}
          </div>

          {!tasks && !error ? <LoadState label="Loading tasks" /> : null}
          {tasks ? (
            <ListDetail
              crumbLevel={2}
              open={Boolean(open)}
              onBack={() => setOpenId(null)}
              crumb={tasks.find((t) => t.id === openId)?.title}
              placeholder="Choose a task to see its people, checklist and conversation."
              list={
                <RecordList
                  label="Tasks"
                  selectedId={openId}
                  onOpen={setOpenId}
                  empty={filtered ? "No tasks match these filters." : "No family tasks yet."}
                  items={tasks.map((t) => ({
                    id: t.id,
                    title: t.title,
                    facts: [
                      t.due_date ? `${t.overdue && t.due_time && formatDue(t.due_date) === "Due today" ? `Overdue since ${t.due_time}` : formatDue(t.due_date)}${t.due_time && !t.overdue ? ` at ${t.due_time}` : ""}` : "No due date",
                      t.assignees.length ? `For ${t.assignees.map(nameOf).join(" or ")}` : "Unassigned",
                      t.priority !== "normal" ? `${priorityLabel(t.priority)} priority` : null,
                      t.household?.name,
                      t.for_name ? `Pass it on to ${t.for_name}` : null,
                      t.project?.name,
                      t.series_id ? "Repeats" : null,
                      t.parent_id ? "Subtask" : null,
                      t.subtasks_total ? `${t.subtasks_done} of ${t.subtasks_total} subtasks done` : null,
                    ],
                    status: t.status,
                    statusLabel: STATUS_LABELS[t.status],
                    statusTone: taskTone(t),
                    flag: t.overdue && !["completed", "verified", "cancelled"].includes(t.status) ? { label: "Overdue", tone: "danger" } : null,
                  }))}
                />
              }
              detail={
                open ? (
                  <TaskDetail
                    key={open}
                    id={open}
                    actionsFor={actionsFor}
                    onAct={(subject, a) => void act(subject, a)}
                    others={lite}
                    projects={projects}
                    run={run}
                    onOpen={(id) => setOpenId(id)}
                  />
                ) : null
              }
            />
          ) : null}
        </>
      )}
    </div>
  );
}
