import { AskAboutThis } from "@/design/AskAboutThis";
import { useCallback, useEffect, useState } from "react";
import { RecordDocuments } from "@/design/RecordDocuments";
import { Text, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { ListTodo, MoreHorizontal, Users } from "lucide-react-native";
import {
  ActionSheet,
  Body,
  Card,
  CheckRow,
  Chips,
  Empty,
  ErrorNote,
  Facts,
  Meta,
  PrimaryButton,
  Row,
  Rows,
  Screen,
  SecondaryButton,
  LinkButton,
  SectionHead,
  Skeleton,
  StatusDot,
  TextField,
  Title,
  useToast,
} from "@/design/ui";
import { ReasonSheet } from "@/design/forms";
import { RepeatSheet } from "@/design/RepeatFields";
import { repeatBody, repeatSaid } from "@/lib/repeat";
import { ChoiceSheet, type ChoiceField } from "@/design/ChoiceSheet";
import { Sheet } from "@/design/ui";
import { FONT } from "@/design/fonts";
import { taskStatus } from "@/design/HomeExtras";
import { useTheme } from "@/design/theme";
import { errorText, loadError } from "@/lib/api";
import { RemindersOn } from "@/design/ReminderParts";
import { addEach } from "@/lib/addMany";
import { formatDate, formatDue, formatRelative, labelFor, priorityLabel, statusTone, formatDueAt } from "@/lib/format";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { actionsFor, anyOf, doers, REASON_PROMPT, ROLE, STATUS_GROUPS, statusLabel, subtaskProgress, type HouseholdChoice, type Task, type TaskAction, type TaskDetail } from "@/lib/tasks";
import { useRecordNav } from "@/lib/navigation";
import { useCloseDetail, useDetailParams, useOpenDetail } from "@/design/Split";

const FINISHED = ["completed", "verified", "cancelled"];

const KINDS = [
  { id: "comment", label: "Comment" },
  { id: "question", label: "Question" },
  { id: "progress", label: "Progress update" },
] as const;

/** One task: what to do next first, then its steps, people and conversation. */
export default function TaskScreen() {
  const { id } = useDetailParams<{ id: string }>();
  const closeDetail = useCloseDetail();
  const openTask = useOpenDetail("/task/[id]");
  const nav = useRecordNav("Task", id);
  const { call } = useSession();
  const { colors } = useTheme();
  const toast = useToast();
  const { nameOf: memberName, me, members } = useMemberNames();
  const [d, setD] = useState<TaskDetail | null>(null);
  const homes = useApi<HouseholdChoice[]>(d?.household ? "/tasks/households/" : null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [menu, setMenu] = useState(false);
  const [repeating, setRepeating] = useState(false);
  const [asking, setAsking] = useState<TaskAction | null>(null);
  const [declining, setDeclining] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [step, setStep] = useState("");
  const [comment, setComment] = useState("");
  const [kind, setKind] = useState<(typeof KINDS)[number]["id"]>("comment");
  const [form, setForm] = useState<{ title: string; intro?: string; submitLabel: string; destructive?: boolean; fields: ChoiceField[];
    run: (v: Record<string, string>) => Promise<void> } | null>(null);
  const [confirm, setConfirm] = useState<{ title: string; label: string; run: () => Promise<unknown>; done: string } | null>(null);
  const [history, setHistory] = useState<{ action: string; actor: string | null; reason: string; at: string }[] | null>(null);

  const base = `/tasks/${id}`;
  const load = useCallback(async () => {
    try {
      setD(await call<TaskDetail>(`${base}/`));
      setError(null);
    } catch (err) {
      setError(loadError(err, "Could not load the task"));
    }
  }, [base, call]);
  useEffect(() => {
    void load();
  }, [load]);

  /** Every write: run it, say so briefly, reload the record. Failures show above the content. */
  async function write(key: string, fn: () => Promise<unknown>, done?: string) {
    setBusy(key);
    setError(null);
    try {
      await fn();
      if (done) toast(done);
      await load();
    } catch (err) {
      // The server's reason stays on screen: the reload must not wipe it.
      const message = errorText(err);
      await load();
      setError(message);
    } finally {
      setBusy(null);
    }
  }

  const post = (path: string, body?: unknown, method = "POST") => call(path, { method, body: body === undefined ? undefined : JSON.stringify(body) });

  function act(a: TaskAction) {
    if (a.reason) setAsking(a);
    else void write(a.action, () => post(`${base}/actions/`, { action: a.action, reason: "" }), `${a.label}: done`);
  }

  if (!d) {
    return (
      <Screen back pin={nav} title=" ">
        {error ? <ErrorNote message={error} onRetry={() => void load()} /> : <Skeleton rows={4} />}
      </Screen>
    );
  }

  const nameOf = (u: string) => d.names?.[u] || memberName(u);
  const can = d.can || {};
  const on = doers(d);
  const people = d.household
    ? (homes.data?.find((h) => h.id === d.household?.id)?.people || []).filter((p) => p.username).map((p) => ({ id: p.username as string, label: p.name }))
    : (members.data || []).filter((m) => m.username).map((m) => ({ id: m.username as string, label: m.display_name }));
  /** Saves from a sheet: errors stay in the sheet, success says so and reloads. */
  const saveFrom = (fn: () => Promise<unknown>, done: string) => async () => {
    await fn();
    toast(done);
    await load();
  };
  const canAddSubtask = Boolean(can.structure) && !FINISHED.includes(d.status);
  const addSubtask = () => setForm({
    title: "Add a subtask", submitLabel: "Add",
    fields: [{ name: "title", label: "Title", required: true },
      { name: "assignee", label: "Who does it (optional)", kind: "choice" as const, options: people },
      { name: "due_date", label: "Due (optional)", kind: "date" as const }],
    run: (v) => saveFrom(() => post(`${base}/subtasks/`, { title: v.title, assignee: v.assignee || null, due_date: v.due_date || null }), "Subtask added.")(),
  });
  const manage: { label: string; destructive?: boolean; onPress: () => void }[] = [
    ...(can.edit ? [{
      label: "Edit details",
      onPress: () => setForm({
        title: "Edit the task", submitLabel: "Save",
        fields: [
          { name: "title", label: "Title", initial: d.title, required: true },
          { name: "description", label: "Description", initial: d.description || "", multiline: true },
          { name: "priority", label: "Priority", kind: "choice" as const, initial: d.priority || "normal",
            options: ["critical", "high", "normal", "low", "optional"].map((x) => ({ id: x, label: priorityLabel(x) })) },
          { name: "due_date", label: "Due", kind: "date" as const, initial: d.due_date || "" },
          { name: "requires_verification", label: "Checked before it counts as done", kind: "choice" as const,
            initial: d.requires_verification ? "yes" : "no", options: [{ id: "yes", label: "Yes" }, { id: "no", label: "No" }] },
        ],
        run: (v) => saveFrom(() => post(`${base}/`, { ...v, requires_verification: v.requires_verification === "yes", due_date: v.due_date || null }, "PATCH"), "Saved.")(),
      }),
    }] : []),
    ...(can.assign ? [{
      label: d.assignee ? "Change who it's for" : "Assign",
      onPress: () => setForm({
        title: "Who is it for?", intro: "Choose one or more. Any one of them can do it.", submitLabel: "Save",
        fields: [{ name: "assignees", label: "People", kind: "people" as const, required: true, options: people, initial: on.join(",") }],
        run: (v) => saveFrom(() => post(`${base}/assign/`, { assignees: v.assignees.split(",") }), "Assigned.")(),
      }),
    }] : []),
    ...(can.assign && d.assignee ? [{
      label: "Take it off them",
      onPress: () => setConfirm({ title: `Take the task off ${on.map(nameOf).join(" and ")}?`, label: "Unassign", done: "Unassigned.",
        run: () => post(`${base}/assign/`, { assignee: null }) }),
    }] : []),
    ...(can.handover ? [{
      label: "Hand it over",
      onPress: () => setForm({
        title: "Hand the task over", submitLabel: "Hand over",
        fields: [{ name: "username", label: "To", kind: "choice" as const, required: true, options: people.filter((x) => !on.includes(x.id)) },
          { name: "reason", label: "Why", required: true, multiline: true }],
        run: (v) => saveFrom(() => post(`${base}/handover/`, v), "Handed over.")(),
      }),
    }] : []),
    ...(can.structure ? [
      {
        label: "Add someone",
        onPress: () => setForm({
          title: "Add someone to the task", submitLabel: "Add",
          fields: [{ name: "username", label: "People", kind: "people" as const, required: true, options: people, taken: [...on, ...d.participants.map((p) => p.username)] },
            { name: "role", label: "As", kind: "choice" as const, required: true, initial: "support",
              options: Object.entries(ROLE).map(([k, label]) => ({ id: k, label })) }],
          run: (v) => saveFrom(() => addEach(v.username.split(","), (k) => people.find((x) => x.id === k)?.label || k, (username) => post(`${base}/participants/`, { username, role: v.role }), errorText), "Added.")(),
        }),
      },
      ...(canAddSubtask ? [{ label: "Add a subtask", onPress: addSubtask }] : []),
      {
        label: "Wait for another task",
        onPress: () => void (async () => {
          try {
            const r = await call<Task[] | { results: Task[] }>(`/tasks/?status=${STATUS_GROUPS.open}`);
            const list = (Array.isArray(r) ? r : r.results || []).filter((t) => t.id !== d.id && !d.dependencies.some((x) => x.title === t.title));
            setForm({
              title: "Wait for another task", intro: "This task can't be finished until the one you choose is done.", submitLabel: "Add",
              fields: [{ name: "depends_on_id", label: "Task", kind: "choice" as const, required: true, options: list.map((t) => ({ id: t.id, label: t.title })) }],
              run: (v) => saveFrom(() => post(`${base}/dependencies/`, v), "Added.")(),
            });
          } catch (err) {
            setError(errorText(err));
          }
        })(),
      },
      ...(d.series?.active ? [{
        label: "Stop repeating",
        onPress: () => setConfirm({ title: "Stop repeating this task?", label: "Stop repeating", done: "It won't repeat.",
          run: () => post(`/tasks/series/${d.series?.id}/`, { action: "stop" }) }),
      }] : d.due_date ? [{
        label: "Repeat",
        onPress: () => setRepeating(true),
      }] : []),
    ] : []),
    {
      label: "History",
      onPress: () => void call<{ action: string; actor: string | null; reason: string; at: string }[]>(`${base}/history/`)
        .then(setHistory).catch((err) => setError(errorText(err))),
    },
  ];
  const working = d.is_mine || d.can_manage;
  const done = d.checklist.filter((c) => c.done).length;
  const pending = d.participants.find((p) => p.is_me && p.response === "pending");
  const actions = actionsFor(d);
  const [primary, ...others] = actions.filter((a) => !a.destructive);
  const menuActions = [...others, ...actions.filter((a) => a.destructive)];
  const sheetActions = [
    ...others.map((a) => ({ label: a.label, onPress: () => act(a) })),
    ...manage,
    ...actions.filter((a) => a.destructive).map((a) => ({ label: a.label, destructive: true, onPress: () => act(a) })),
  ];

  return (
    <Screen name={d.title}
      back
      pin={nav}
      action={sheetActions.length ? { icon: MoreHorizontal, label: "More actions", onPress: () => setMenu(true) } : undefined}
      onRefresh={async () => {
        setRefreshing(true);
        await load();
        setRefreshing(false);
      }}
      refreshing={refreshing}
    >
      <Title size={25}>{d.title}</Title>
      <AskAboutThis area="tasks" type="Task" id={String(d.id)} />
      <View style={{ flexDirection: "row", alignItems: "center", gap: 12, marginTop: 8, flexWrap: "wrap" }}>
        <StatusDot {...taskStatus(d, colors)} />
        <Text style={{ color: d.overdue ? colors.danger : colors["text-muted"], fontFamily: d.overdue ? FONT.strong : FONT.body, fontSize: 14 }}>
          {FINISHED.includes(d.status) ? "" : d.due_date ? formatDueAt(d.due_date, d.due_time, d.overdue) : "No due date"}
        </Text>
      </View>

      {d.parent ? (
        <View style={{ alignItems: "flex-start", marginTop: 4, marginLeft: -2 }}>
          <LinkButton label={`Part of ${d.parent.title}`} onPress={() => openTask({ id: d.parent!.id })} />
        </View>
      ) : null}

      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}
      {d.blockers.length ? <View style={{ marginTop: 12 }}><ErrorNote message={d.blockers.join(" · ")} /></View> : null}

      {pending ? (
        <Card style={{ marginTop: 16 }}>
          <View style={{ padding: 16, gap: 12 }}>
            <Body>{`You've been asked to be ${(ROLE[pending.role] || pending.role).toLowerCase()} on this task.`}</Body>
            <View style={{ flexDirection: "row", gap: 10 }}>
              <View style={{ flex: 1 }}>
                <PrimaryButton label="Accept" busy={busy === "role"} onPress={() => void write("role", () => post(`${base}/participants/${pending.id}/`, { accept: true }), "Accepted")} />
              </View>
              <View style={{ flex: 1 }}>
                <SecondaryButton label="Decline" onPress={() => setDeclining(pending.id)} />
              </View>
            </View>
          </View>
        </Card>
      ) : null}

      {primary ? (
        <View style={{ marginTop: 18 }}>
          <PrimaryButton label={primary.label} busy={busy === primary.action} onPress={() => act(primary)} />
        </View>
      ) : null}

      {can.take ? (
        <View style={{ marginTop: primary ? 10 : 18 }}>
          <SecondaryButton label="I'll do it" disabled={busy === "take"} onPress={() => void write("take", () => post(`${base}/assign/`, { assignees: [me] }), "It's yours.")} />
        </View>
      ) : null}

      {d.description ? (
        <>
          <SectionHead title="Description" />
          <Body>{d.description}</Body>
        </>
      ) : null}

      <SectionHead title="Details" />
      <Facts
        items={[
          ["Accountable", d.accountable.map((u) => nameOf(u)).join(", ") || "Nobody named"],
          [on.length > 1 ? "For any of" : "For", on.map(nameOf).join(", ") || "Nobody yet"],
          ["Pass it on to", d.for_name],
          ["Household", d.household?.name],
          ["Done by", d.completed_by ? nameOf(d.completed_by) : null],
          ["Repeats", d.series?.active ? repeatSaid(d.series) : null],
          ["Due", d.due_date ? `${formatDate(d.due_date)}${d.due_time ? ` at ${d.due_time}` : ""}` : null],
          ["Project", d.project?.name],
        ]}
      />

      {d.due_date && !FINISHED.includes(d.status) ? (
        <RemindersOn record={{ type: "Task", id: d.id }} rings={Boolean(d.rings)} canRing={Boolean(d.due_time) && d.is_mine}
          times={d.due_time ? d.reminder_minutes : d.reminder_days.map((x) => x * 1440)} dated={!d.due_time} canChange={d.can_manage} onDone={() => void load()}
          save={(minutes) => call(`${base}/`, { method: "PATCH", body: JSON.stringify(d.due_time ? { reminder_minutes: minutes } : { reminder_days: minutes.map((m) => m / 1440) }) })} />
      ) : null}

      <SectionHead title="Checklist" aside={d.checklist.length ? `${done} of ${d.checklist.length}` : undefined} />
      {d.checklist.length || working ? (
        <Card>
          <View style={{ marginBottom: -1 }}>
            {d.checklist.map((c) => (
              <CheckRow
                done
                key={c.id}
                label={c.text}
                checked={c.done}
                disabled={!working || busy === c.id}
                meta={c.done && c.done_by ? nameOf(c.done_by) : null}
                onToggle={() => {
                  // Tick at once, then save; a failed save reloads the true state.
                  setD({ ...d, checklist: d.checklist.map((x) => (x.id === c.id ? { ...x, done: !c.done } : x)) });
                  void write(c.id, () => post(`/tasks/checklist/${c.id}/`, { done: !c.done }, "PATCH"));
                }}
              />
            ))}
          </View>
          {working ? (
            <View style={{ flexDirection: "row", gap: 8, alignItems: "flex-start", padding: 12, paddingBottom: 0 }}>
              <View style={{ flex: 1 }}>
                <TextField label="Add a step" value={step} onChangeText={setStep} placeholder="e.g. Call the agent" returnKeyType="done" />
              </View>
              <View style={{ marginTop: 26 }}>
                <SecondaryButton
                  label="Add"
                  disabled={!step.trim() || busy === "step"}
                  onPress={() => void write("step", async () => { await post(`${base}/checklist/`, { text: step.trim() }); setStep(""); })}
                />
              </View>
            </View>
          ) : null}
        </Card>
      ) : (
        <Empty>No steps.</Empty>
      )}

      {d.subtasks.length || d.hidden_subtasks || canAddSubtask ? (
        <SectionHead title="Subtasks" aside={subtaskProgress(d.subtasks) || undefined}
          action={canAddSubtask ? { label: "Add subtask", onPress: addSubtask } : undefined} />
      ) : null}
      {d.subtasks.length ? (
        <>
          <Rows>
            {d.subtasks.map((s) => (
              <Row
                key={s.id}
                icon={ListTodo}
                title={s.title}
                meta={[s.assignee ? nameOf(s.assignee) : "Unassigned", s.due_date ? formatDue(s.due_date) : null].filter(Boolean).join(" · ")}
                status={taskStatus(s, colors)}
                onPress={() => openTask({ id: s.id })}
              />
            ))}
          </Rows>
        </>
      ) : canAddSubtask && !d.hidden_subtasks ? <Empty>Nothing yet. Split a big task into smaller ones.</Empty> : null}
      {d.hidden_subtasks ? <Meta style={{ marginTop: 6 }}>{`${d.hidden_subtasks} more you can't see.`}</Meta> : null}

      {d.dependencies.length ? (
        <>
          <SectionHead title="Waits for" />
          <Rows>
            {d.dependencies.map((x) => (
              <Row key={x.id} title={x.title} status={x.done ? { ...taskStatus({ status: "completed" }, colors), label: "Done" } : taskStatus(x, colors)}
                onPress={can.structure ? () => setConfirm({ title: `Stop waiting for “${x.title}”?`, label: "Stop waiting", done: "No longer waits for it.",
                  run: () => post(`/tasks/dependencies/${x.id}/`, undefined, "DELETE") }) : undefined} />
            ))}
          </Rows>
        </>
      ) : null}

      {d.participants.length ? (
        <>
          <SectionHead title="People" />
          <Rows>
            {d.participants.map((p) => (
              <Row
                key={p.id}
                icon={Users}
                title={nameOf(p.username)}
                meta={ROLE[p.role] || labelFor(p.role)}
                status={{ label: `${labelFor(p.response)}${p.response_reason ? `: ${p.response_reason}` : ""}`, tone: statusTone(p.response) }}
                onPress={can.structure && !p.is_me ? () => setConfirm({ title: `Take ${nameOf(p.username)} off the task?`, label: "Remove", done: "Removed.",
                  run: () => post(`${base}/participants/${p.id}/`, undefined, "DELETE") }) : undefined}
              />
            ))}
          </Rows>
        </>
      ) : null}

      {can.comment ? <>
      <SectionHead title="Conversation" aside={d.comments.length || undefined} />
      {d.comments.length ? (
        <Card>
          {d.comments.map((c, i) => (
            <View key={c.id} style={{ padding: 16, gap: 4, borderBottomWidth: i < d.comments.length - 1 ? 1 : 0, borderBottomColor: colors.border }}>
              <View style={{ flexDirection: "row", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <Text style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 14 }}>{nameOf(c.author)}</Text>
                {c.kind !== "comment" ? <Meta>{labelFor(c.kind)}</Meta> : null}
                <Meta>{formatRelative(c.at)}</Meta>
              </View>
              <Body>{c.body}</Body>
            </View>
          ))}
        </Card>
      ) : (
        <Empty>No messages yet.</Empty>
      )}
      <View style={{ marginTop: 12 }}>
        <TextField label="Write to everyone on this task" value={comment} onChangeText={setComment} multiline style={{ minHeight: 80, textAlignVertical: "top" }} />
        <Chips label="Kind of message" value={kind} onChange={setKind} options={[...KINDS]} />
        <View style={{ marginTop: 12 }}>
          <PrimaryButton
            label="Send"
            disabled={!comment.trim()}
            busy={busy === "comment"}
            onPress={() => void write("comment", async () => { await post(`${base}/comments/`, { body: comment.trim(), kind }); setComment(""); }, "Sent")}
          />
        </View>
      </View>
      </> : null}

      <ActionSheet open={menu} title="Task actions" onClose={() => setMenu(false)} actions={sheetActions} />
      <RepeatSheet open={repeating} title="Repeat the task" first={d.due_date || ""} onClose={() => setRepeating(false)}
        onSave={(v) => saveFrom(() => post(`${base}/repeat/`, repeatBody(v)), "It will repeat.")()} />
      <ChoiceSheet open={Boolean(form)} title={form?.title || ""} intro={form?.intro} fields={form?.fields || []} submitLabel={form?.submitLabel || ""}
        destructive={form?.destructive} onSubmit={(v) => form?.run(v) ?? Promise.resolve()} onClose={() => setForm(null)} />
      <ActionSheet open={Boolean(confirm)} title={confirm?.title || ""} onClose={() => setConfirm(null)}
        actions={confirm ? [{ label: confirm.label, destructive: true, onPress: () => void write("confirm", confirm.run, confirm.done) }] : []} />
      <Sheet open={Boolean(history)} title="History" onClose={() => setHistory(null)}>
        {history?.length ? history.map((h, i) => (
          <View key={i} style={{ paddingVertical: 8, borderTopWidth: i ? 1 : 0, borderTopColor: colors.border }}>
            <Body>{`${labelFor(h.action)}${h.actor ? ` · ${nameOf(h.actor)}` : ""}`}</Body>
            <Meta>{`${formatRelative(h.at)}${h.reason ? ` · ${h.reason}` : ""}`}</Meta>
          </View>
        )) : <Empty>Nothing recorded yet.</Empty>}
      </Sheet>
      <ReasonSheet
        open={Boolean(asking)}
        title={asking?.label || ""}
        intro={d.title}
        prompt={asking ? REASON_PROMPT[asking.action] || "Reason" : ""}
        submitLabel={asking?.label || ""}
        destructive={asking?.destructive}
        onClose={() => setAsking(null)}
        onSubmit={async (reason) => {
          if (!asking) return;
          await post(`${base}/actions/`, { action: asking.action, reason });
          if (asking.action === "decline") {
            // They're no longer on it, so there's nothing to reload.
            toast(d.household ? "Given back" : "Declined");
            closeDetail();
            return;
          }
          toast(`${asking.label}: done`);
          await load();
          if (asking.action === "cancel") closeDetail();
        }}
      />
      <ReasonSheet
        open={Boolean(declining)}
        title="Decline the role"
        prompt="Why can't you take this on?"
        submitLabel="Decline"
        destructive
        onClose={() => setDeclining(null)}
        onSubmit={async (reason) => {
          await post(`${base}/participants/${declining}/`, { accept: false, reason });
          toast("Declined");
          void load(); // the sheet closes once it's saved, not after the whole task reloads
        }}
      />
      {/* Documents on this record; hidden when not allowed. */}
      <RecordDocuments recordType="Task" recordId={id} />
    </Screen>
  );
}
