import { useEffect, useRef, useState } from "react";
import { View } from "react-native";
import { errorText } from "@/lib/api";
import type { ActionCard, AssistantTask } from "@/lib/assistant";
import { askedOf, runPlan } from "@/lib/cards";
import { useSession } from "@/lib/session";
import { ActionCardView } from "./ActionCardView";
import { useTheme } from "./theme";
import { EditPlan } from "./EditCard";
import { Body, Card, LinkButton, Meta, PrimaryButton, SecondaryButton, Tag, useToast } from "./ui";

/**
 * A request that takes several steps (stage 4). The plan is shown first and runs only after Start. Agreeing to the
 * plan is not agreeing to its steps: each step that changes anything shows its own card, and the task waits for it.
 * In Easy mode the server marks the plan and its steps to go ahead by themselves (lib/cards.ts, runPlan).
 * Cancel works at any point; what already ran stays done.
 */
export function TaskCardView({ task, onChange, onRemove }: {
  task: AssistantTask; onChange: (next: AssistantTask) => void; onRemove?: () => void;
}) {
  const { call, fingerprintSignature, whenUnlocked } = useSession();
  const toast = useToast();
  const { colors } = useTheme();
  const [busy, setBusy] = useState<"start" | "cancel" | "remove" | null>(null);
  const [editing, setEditing] = useState(false);
  const live = task.status === "running" || task.status === "waiting";
  const changed = useRef(onChange);
  changed.current = onChange;

  // While it runs, look again every few seconds; while it waits for a card, less often.
  useEffect(() => {
    if (!live) return;
    const timer = setInterval(() => {
      call<AssistantTask>(`/assistant/tasks/${task.id}/`).then((t) => changed.current(t)).catch(() => undefined);
    }, task.status === "running" ? 3000 : 10000);
    return () => clearInterval(timer);
  }, [call, live, task.id, task.status]);

  // Easy mode: opened again part-way, or a card was confirmed by hand, so it carries on by itself.
  const goesOn = live && task.steps.some((s) => s.cards.some((c) => c.status === "waiting" && (c.now || c.ask_now)));
  useEffect(() => {
    if (!goesOn) return;
    void runPlan({ call, sign: (c) => fingerprintSignature(...askedOf(c)), whenUnlocked }, task, (t) => changed.current(t), toast);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [goesOn, task.id]);

  async function act(what: "start" | "cancel") {
    setBusy(what);
    try {
      onChange(await whenUnlocked(() => call<AssistantTask>(`/assistant/tasks/${task.id}/${what}/`, { method: "POST", body: "{}" })));
    } catch (err) {
      toast(errorText(err, "That didn't work. Try again."));
    } finally {
      setBusy(null);
    }
  }

  async function remove() {
    setBusy("remove");
    try {
      await call(`/assistant/tasks/${task.id}/`, { method: "DELETE" });
      onRemove?.();
    } catch (err) {
      toast(errorText(err, "That didn't work. Try again."));
    } finally {
      setBusy(null);
    }
  }

  async function reload() {
    try {
      onChange(await call<AssistantTask>(`/assistant/tasks/${task.id}/`));
    } catch {
      // The next look will catch up.
    }
  }

  return (
    <Card style={{ padding: 18, borderWidth: 1, borderColor: task.can_start || live ? colors.accent : colors.border }}>
      <Meta>{task.status === "planned" ? "Plan" : "Task"}</Meta>
      <Body style={{ fontWeight: "600" }}>{task.goal}</Body>
      <View style={{ marginTop: 6, flexDirection: "row" }}><Tag label={task.status_label} /></View>
      <View style={{ marginTop: 10, gap: 10 }}>
        {task.steps.map((s) => (
          <View key={s.n} accessible accessibilityLabel={`Step ${s.n}: ${s.text}. ${s.status_label}. ${s.result}`}>
            <Body>{`${s.n}. ${s.text}`}</Body>
            {task.status !== "planned" ? <Meta>{s.status_label}</Meta> : null}
            {s.result ? <Body tone="secondary">{s.result}</Body> : null}
            {s.cards.map((c: ActionCard) => (
              <View key={c.id} style={{ marginTop: 8 }}>
                <ActionCardView card={c} onChange={() => void reload()} />
              </View>
            ))}
          </View>
        ))}
      </View>
      {task.stop_reason ? <Body style={{ marginTop: 10 }}>{task.stop_reason}</Body> : null}
      {task.status === "planned" && task.can_start && !task.now ? (
        <Meta style={{ marginTop: 10 }}>Nothing runs until you tap Start. Each step that changes anything asks you first.</Meta>
      ) : null}
      {task.can_start && !task.now ? (
        <>
        <View style={{ marginTop: 12, flexDirection: "row", gap: 10 }}>
          <View style={{ flex: 1 }}>
            <PrimaryButton label="Start" busy={busy === "start"} disabled={busy !== null} onPress={() => void act("start")} />
          </View>
          <View style={{ flex: 1 }}>
            <SecondaryButton label="Cancel" disabled={busy !== null} onPress={() => void act("cancel")} />
          </View>
        </View>
        <LinkButton label="Edit" onPress={() => { if (!busy) setEditing(true); }} />
        {editing ? <EditPlan task={task} onChange={onChange} onClose={() => setEditing(false)} /> : null}
        </>
      ) : task.can_cancel ? (
        <View style={{ marginTop: 12 }}>
          <SecondaryButton label="Cancel the task" disabled={busy !== null} onPress={() => void act("cancel")} />
        </View>
      ) : null}
      {task.status !== "planned" ? <Meta style={{ marginTop: 8 }}>{`Cost so far: $${Number(task.cost_usd).toFixed(4)}`}</Meta> : null}
      {onRemove && !live ? (
        <View style={{ marginTop: 4 }}><LinkButton label="Remove from history" danger onPress={() => void remove()} /></View>
      ) : null}
    </Card>
  );
}
