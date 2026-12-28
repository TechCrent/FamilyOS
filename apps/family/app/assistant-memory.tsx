import { useState } from "react";
import { View } from "react-native";
import { Brain } from "lucide-react-native";
import {
  ActionSheet, Empty, ErrorNote, LinkButton, Meta, PrimaryButton, Rows, Row, Screen, SecondaryButton, SectionHead, Sheet,
  Skeleton, TextField, ToggleRow, useToast,
} from "@/design/ui";
import { errorText } from "@/lib/api";
import type { Memory, MemoryOverview } from "@/lib/assistant";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

/** Memory (stage 5): what FamilyAI remembers about you. Only you see it; you can change or delete any of it. */
export default function AssistantMemory() {
  const data = useApi<MemoryOverview>("/assistant/memory/");
  useRefocus(() => void data.reload());
  const { call } = useSession();
  const toast = useToast();
  const [editing, setEditing] = useState<Memory | "new" | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState<"off" | "all" | null>(null);

  async function run(fn: () => Promise<unknown>, done?: string) {
    setBusy(true);
    try {
      await fn();
      if (done) toast(done);
      void data.reload();
      return true;
    } catch (err) {
      toast(errorText(err, "That didn't work. Try again."));
      return false;
    } finally {
      setBusy(false);
    }
  }

  const setOn = (on: boolean, deleteAll = false) =>
    run(() => call("/assistant/memory/", { method: "PUT", body: JSON.stringify({ enabled: on, delete_all: deleteAll }) }));

  async function save() {
    const ok = await run(() => editing === "new"
      ? call("/assistant/memory/", { method: "POST", body: JSON.stringify({ text }) })
      : call(`/assistant/memory/${(editing as Memory).id}/`, { method: "PATCH", body: JSON.stringify({ text }) }));
    if (ok) setEditing(null);
  }

  const d = data.data;
  return (
    <Screen back title="FamilyAI memory" onRefresh={data.reload} refreshing={data.loading}
      lead="What you've told FamilyAI about yourself. Only you see it.">
      {data.loading && !d ? <Skeleton rows={3} /> : data.error ? <ErrorNote message={data.error} onRetry={data.reload} /> : d ? (
        <View>
          <ToggleRow label="Remember things I tell you" value={d.enabled} disabled={busy || !d.assistant_on}
            onChange={(on) => on ? void setOn(true) : setConfirm("off")} />
          {!d.assistant_on ? <Meta>Turn the assistant on first, on the FamilyAI page in More.</Meta> : null}
          <SectionHead title={`Remembered (${d.count} of ${d.limit})`}
            action={d.enabled ? { label: "Add", onPress: () => { setText(""); setEditing("new"); } } : undefined} />
          {d.memories.length ? (
            <Rows>
              {d.memories.map((m) => (
                <Row key={m.id} title={m.text} meta={`${m.kind_label} · ${m.origin_label}`}
                  onPress={() => { setText(m.text); setEditing(m); }} />
              ))}
            </Rows>
          ) : <Empty icon={Brain}>{d.enabled ? "Nothing yet. Tell it about yourself, or say \"remember that…\"." : "Memory is off."}</Empty>}
          {d.memories.length ? (
            <View style={{ marginTop: 16 }}><SecondaryButton label="Delete all memories" danger onPress={() => setConfirm("all")} /></View>
          ) : null}
          <Meta style={{ marginTop: 12 }}>It never keeps health details, codes or family records.</Meta>
        </View>
      ) : null}

      <Sheet open={editing !== null} title={editing === "new" ? "Add a memory" : "Change this memory"} onClose={() => setEditing(null)}>
        <TextField label="About you" value={text} onChangeText={setText} maxLength={200} autoFocus
          hint={'One short fact, like "Prefers morning appointments".'} />
        <View style={{ marginTop: 12, gap: 8 }}>
          <PrimaryButton label="Save" busy={busy} disabled={text.trim().length < 3} onPress={() => void save()} />
          {editing && editing !== "new" ? (
            <LinkButton label="Delete" danger onPress={() => void run(() => call(`/assistant/memory/${editing.id}/`, { method: "DELETE" }), "Deleted.").then((ok) => ok && setEditing(null))} />
          ) : null}
        </View>
      </Sheet>

      <ActionSheet open={Boolean(confirm)} title={confirm === "all" ? "Delete all memories?" : "Stop remembering?"}
        actions={confirm === "all"
          ? [{ label: "Delete all", destructive: true, onPress: () => void run(() => call("/assistant/memory/", { method: "DELETE" }), "All memories deleted.") }]
          : [{ label: "Stop and delete all", destructive: true, onPress: () => void setOn(false, true) },
             { label: "Stop, keep what's remembered", onPress: () => void setOn(false) }]}
        onClose={() => setConfirm(null)} />
    </Screen>
  );
}
