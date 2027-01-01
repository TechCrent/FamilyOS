import { useState, useEffect } from "react";
import { View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { CircleCheck, Hourglass, ListTodo, Plus, UserRound, Users } from "lucide-react-native";
import { Chips, Empty, ErrorNote, LinkButton, Meta, PrimaryButton, Row, Rows, OfflineNote, Screen, SecondaryButton, SectionHead, Segmented, Sheet, Skeleton, TextField, useToast } from "@/design/ui";
import { ChoiceSheet } from "@/design/ChoiceSheet";
import { clearParams } from "@/lib/usedParams";
import { errorText } from "@/lib/api";
import { formatDue, formatDueAt, priorityLabel, toDateParam } from "@/lib/format";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";
import { anyOf, doers, newSubtaskBody, PRIORITIES, statusLabel, type NewSubtask, type Task } from "@/lib/tasks";
import { usePaged } from "@/lib/usePaged";
import { taskStatus } from "@/design/HomeExtras";
import { useTheme } from "@/design/theme";
import { AreaBar, useAreaPage } from "@/design/AreaBar";
import { PagedList } from "@/design/PagedList";
import { useRefocus } from "@/lib/useRefocus";
import { useApi } from "@/lib/useApi";
import { TimeField } from "@/design/TimeField";
import { RepeatFields } from "@/design/RepeatFields";
import { NO_REPEAT, repeatBody, repeatProblem, type RepeatForm } from "@/lib/repeat";
import { DateField } from "@/design/DateField";
import { ISO_DATE } from "@/lib/dates";
import { useOpenDetail, withSplit } from "@/design/Split";
import TaskDetail from "@/app/task/[id]";
import { undoAction } from "@/lib/undo";

type Due = "none" | "today" | "tomorrow" | "week" | "pick";
const DUES: { id: Due; label: string }[] = [
  { id: "none", label: "No date" },
  { id: "today", label: "Today" },
  { id: "tomorrow", label: "Tomorrow" },
  { id: "week", label: "In a week" },
  { id: "pick", label: "Pick a date" },
];

function dueFrom(choice: Due, picked: string): string | undefined | null {
  const d = new Date();
  if (choice === "none") return undefined;
  if (choice === "today") return toDateParam(d);
  if (choice === "tomorrow") return toDateParam(new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1));
  if (choice === "week") return toDateParam(new Date(d.getFullYear(), d.getMonth(), d.getDate() + 7));
  return ISO_DATE.test(picked) ? picked : null; // null: not a valid date
}

const OPEN = "draft,proposed,awaiting_assignment,assigned,accepted,in_progress,on_hold,blocked,under_review,rejected";
const PAGES = ["mine", "family", "waiting", "done"] as const;
type Page = (typeof PAGES)[number];
const QUERY: Record<Page, string> = {
  mine: `mine=1&status=${OPEN}`,
  family: `status=${OPEN}`,
  // Waiting on someone else: a decision, a review, or a blocker.
  waiting: "status=proposed,awaiting_assignment,on_hold,blocked,under_review",
  done: "status=completed,verified,cancelled",
};
const TITLES: Record<Page, string> = { mine: "My tasks", family: "Family tasks", waiting: "Waiting", done: "Done" };
const EMPTY: Record<Page, string> = {
  mine: "Nothing on your list. Tap New task to add one.",
  family: "No open tasks you can see.",
  waiting: "Nothing is waiting on anyone.",
  done: "No finished tasks yet.",
};
type When = "" | "overdue" | "week";
const WHEN: { id: When; label: string }[] = [{ id: "", label: "Any date" }, { id: "overdue", label: "Overdue" }, { id: "week", label: "Due this week" }];

/**
 * D09 as an area: Mine, Family, Waiting and Done, 10 at a
 * time with page numbers, New task in the centre. Personal tasks stay private.
 */
function TasksScreen() {
  const openTask = useOpenDetail("/task/[id]");
  const { colors } = useTheme();
  const { call } = useSession();
  const toast = useToast();
  const { nameOf, members } = useMemberNames();
  const [page, setPage] = useAreaPage<Page>("tasks", PAGES);
  const [onlyPriority, setOnlyPriority] = useState("");
  const [when, setWhen] = useState<When>("");
  const week = toDateParam(new Date(Date.now() + 7 * 864e5));
  const filters = [onlyPriority ? `priority=${onlyPriority}` : "", when === "overdue" ? "overdue=1" : when === "week" ? `due_to=${week}` : ""].filter(Boolean).join("&");
  const list = usePaged<Task>(`/tasks/?${QUERY[page]}${filters ? `&${filters}` : ""}`, undefined, { offline: true });
  const { refresh } = list;

  useRefocus(() => void list.reload());
  // New task sheet.
  const [creating, setCreating] = useState(false);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [owner, setOwner] = useState<"personal" | "family">("personal");
  const [priority, setPriority] = useState<string>("normal");
  const [due, setDue] = useState<Due>("none");
  const [dueTime, setDueTime] = useState("");
  const [repeat, setRepeat] = useState<RepeatForm>(NO_REPEAT);
  const [picked, setPicked] = useState("");
  const [forWhom, setForWhom] = useState<string[]>([]);
  // A family task from someone who doesn't manage family tasks is a proposal, and isn't assigned until accepted.
  const me = useApi<{ permissions: string[] }>("/authz/me/");
  const proposal = owner === "family" && !(me.data?.permissions || []).includes("d09.tasks.manage_collective");
  const [choosing, setChoosing] = useState(false);
  const [subtasks, setSubtasks] = useState<NewSubtask[]>([]);
  /** The subtask being written: its place in the list, or -1 for a new one. */
  const [editing, setEditing] = useState<number | null>(null);
  const edited = editing === null ? undefined : subtasks[editing];
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  // A quick action (Home, search) opens this form straight away (Batch 8.1).
  const { new: askedNew } = useLocalSearchParams<{ new?: string }>();
  useEffect(() => {
    if (!askedNew) return;
    startNew();
    // Used once: a revisit doesn't reopen it, and the next quick action does.
    clearParams({ new: undefined });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [askedNew]);

  function startNew() {
    setTitle("");
    setDescription("");
    setOwner("personal");
    setPriority("normal");
    setDue("none");
    setDueTime("");
    setRepeat(NO_REPEAT);
    setPicked("");
    setForWhom([]);
    setSubtasks([]);
    setFormError(null);
    setCreating(true);
  }

  async function create() {
    if (!title.trim()) {
      setFormError("Give the task a title.");
      return;
    }
    const due_date = dueFrom(due, picked);
    if (due_date === null) {
      setFormError("Write the date as day/month/year, e.g. 24/12/2026.");
      return;
    }
    const time = dueTime.trim();
    if (time && (!due_date || !/^([01]?\d|2[0-3]):[0-5]\d$/.test(time))) {
      setFormError(due_date ? "Write the time as hours and minutes, e.g. 14:30." : "Choose a due date before a time.");
      return;
    }
    // A repeat is counted from the due date.
    const rule = due_date && !proposal ? repeatBody(repeat) : undefined;
    const unclear = rule ? repeatProblem(repeat, due_date || "") : null;
    if (unclear) {
      setFormError(unclear);
      return;
    }
    setBusy(true);
    setFormError(null);
    try {
      // Same payload as the console's New task form.
      const made = await call<{ id: string; undo?: string }>("/tasks/", {
        method: "POST",
        body: JSON.stringify({ title: title.trim(), description: description.trim() || undefined, owner_type: owner, assignees: proposal || !forWhom.length ? undefined : forWhom, priority, due_date, due_time: time || undefined, repeat: rule, subtasks: proposal || !subtasks.length ? undefined : newSubtaskBody(subtasks), requires_verification: false }),
      });
      setCreating(false);
      toast("Task created", undoAction(call, made?.undo, () => { void refresh(); router.navigate("/tasks"); }, toast));
      void refresh();
      if (made?.id) openTask({ id: made.id });
    } catch (err) {
      setFormError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const people = (members.data || []).filter((m) => m.username).map((m) => ({ id: m.username as string, label: m.display_name }));

  return (
    <Screen
      back
      title={TITLES[page]}
      onRefresh={refresh}
      refreshing={list.refreshing}
      footer={
        <AreaBar
          value={page}
          onChange={setPage}
          pages={[
            { id: "mine", label: "Mine", icon: UserRound },
            { id: "family", label: "Family", icon: Users },
            { id: "waiting", label: "Waiting", icon: Hourglass },
            { id: "done", label: "Done", icon: CircleCheck },
          ]}
          action={{ label: "New task", icon: Plus, onPress: startNew }}
        />
      }
    >
      <OfflineNote at={list.offlineAt} />
      <View style={{ marginTop: 4, gap: 8 }}>
        <Chips inlineLabel label="When" value={when} onChange={setWhen} options={WHEN} />
        <Chips inlineLabel label="Priority" value={onlyPriority} onChange={setOnlyPriority} options={[{ id: "", label: "Any priority" }, ...PRIORITIES.map((p) => ({ id: p, label: priorityLabel(p) }))]} />
      </View>
      <View style={{ marginTop: 12 }}>
        <PagedList load={list} empty={onlyPriority || when ? "No tasks match. Try another filter." : EMPTY[page]} emptyIcon={ListTodo}>
          {(rows) => (
            <Rows>
              {rows.map((t) => (
                <Row
                  key={t.id}
                  icon={ListTodo}
                  title={t.title}
                  meta={[t.parent_id ? "Subtask" : null, page === "done" ? null : t.due_date ? formatDueAt(t.due_date, t.due_time, t.overdue) : "No due date", page !== "mine" || doers(t).length > 1 ? anyOf(doers(t).map(nameOf)) : null, t.subtasks_total ? `${t.subtasks_done} of ${t.subtasks_total} subtasks done` : null].filter(Boolean).join(" · ")}
                  metaDanger={t.overdue}
                  status={taskStatus(t, colors)}
                  onPress={() => openTask({ id: t.id })}
                />
              ))}
            </Rows>
          )}
        </PagedList>
      </View>
      <Sheet open={creating} title="New task" onClose={() => setCreating(false)}>
        <Meta style={{ marginBottom: 12 }}>A task is work someone has to finish. For something people attend, add an event in Calendar.</Meta>
        <TextField label="Title" value={title} onChangeText={setTitle} placeholder="What needs doing?" autoFocus error={formError} />
        <TextField label="Description (optional)" value={description} onChangeText={setDescription} placeholder="Anything they need to know" multiline style={{ minHeight: 80, textAlignVertical: "top" }} />
        <Meta style={{ marginBottom: 6 }}>Owned by</Meta>
        <Segmented label="Owned by" value={owner} onChange={setOwner} options={[{ id: "personal", label: "Me" }, { id: "family", label: "The family" }]} />
        {owner === "personal" ? <Meta style={{ marginTop: 6 }}>Only you can see it, and anyone you add.</Meta> : null}
        {owner === "family" ? <Meta style={{ marginTop: 6 }}>A proposal unless you manage family tasks.</Meta> : null}
        <Meta style={{ marginTop: 16, marginBottom: 2 }}>Due</Meta>
        <Chips label="Due" value={due} onChange={setDue} options={DUES} />
        {due === "pick" ? <View style={{ marginTop: 8 }}><DateField label="Date" value={picked} onChange={setPicked} /></View> : null}
        {due !== "none" ? (
          <View style={{ marginTop: 8 }}>
            <TimeField label="Time (optional)" value={dueTime} onChange={setDueTime} hint="Overdue from this time on the day." optional />
          </View>
        ) : null}
        {due !== "none" && !proposal ? (
          <View style={{ marginTop: 8 }}>
            <RepeatFields value={repeat} onChange={setRepeat} first={dueFrom(due, picked) || ""} />
          </View>
        ) : null}
        <Meta style={{ marginTop: 16, marginBottom: 2 }}>Priority</Meta>
        <Chips label="Priority" value={priority} onChange={setPriority} options={PRIORITIES.map((p) => ({ id: p, label: priorityLabel(p) }))} />
        {proposal ? <View style={{ marginTop: 16 }} /> : (
          <View style={{ marginTop: 16, marginBottom: 16 }}>
            <Row title="For" meta={forWhom.length ? anyOf(forWhom.map(nameOf)) : "Nobody yet (optional)"} onPress={() => setChoosing(true)} />
            <SectionHead title="Subtasks (optional)" aside={subtasks.length || undefined} />
            {subtasks.length ? (
              <Rows>
                {subtasks.map((s, i) => (
                  <Row key={i} icon={ListTodo} title={s.title} onPress={() => setEditing(i)}
                    meta={[s.assignee ? nameOf(s.assignee) : "Nobody yet", s.due_date ? formatDue(s.due_date) : null].filter(Boolean).join(" · ")} />
                ))}
              </Rows>
            ) : null}
            <View style={{ marginTop: subtasks.length ? 10 : 4 }}><SecondaryButton label="Add a subtask" onPress={() => setEditing(-1)} /></View>
          </View>
        )}
        <PrimaryButton label="Create task" onPress={create} busy={busy} />
      </Sheet>
      <ChoiceSheet open={choosing} title="Who is it for?" intro="Choose one or more. Any one of them can do it." submitLabel="Done"
        fields={[{ name: "people", label: "People", kind: "people", options: people, initial: forWhom.join(",") }]}
        onSubmit={async (v) => setForWhom(v.people.split(",").filter(Boolean))} onClose={() => setChoosing(false)} />
      <ChoiceSheet open={editing !== null} title={edited ? "Change the subtask" : "Add a subtask"} submitLabel={edited ? "Save" : "Add"}
        fields={[
          { name: "title", label: "Title", required: true, initial: edited?.title },
          { name: "assignee", label: "Who does it (optional)", kind: "choice", options: people, initial: edited?.assignee },
          { name: "due_date", label: "Due (optional)", kind: "date", initial: edited?.due_date },
        ]}
        extra={edited ? <LinkButton label="Remove this subtask" onPress={() => { setSubtasks((rows) => rows.filter((_, i) => i !== editing)); setEditing(null); }} /> : undefined}
        onSubmit={async (v) => {
          const row = { title: v.title, assignee: v.assignee || "", due_date: v.due_date || "" };
          setSubtasks((rows) => (edited ? rows.map((r, i) => (i === editing ? row : r)) : [...rows, row]));
        }}
        onClose={() => setEditing(null)} />
    </Screen>
  );
}

export default withSplit(TasksScreen, TaskDetail, "/task/[id]", "Choose a task to see it here.");
