import { useCallback, useEffect, useState } from "react";
import { Text, View } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { Users } from "lucide-react-native";
import { ActionSheet, Body, Card, Empty, ErrorNote, Facts, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, SectionHead, Skeleton, StatusDot, TextField, Title, useToast, type SheetAction } from "@/design/ui";
import { ChoiceSheet, type ChoiceField } from "@/design/ChoiceSheet";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { errorText, loadError } from "@/lib/api";
import { formatDateTime, labelFor, statusTone } from "@/lib/format";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";
import { OPEN, priorityTone, type Incident } from "@/lib/welfare";

/** One emergency: what happened, who is responding, and the updates so far. */
export default function IncidentScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { call } = useSession();
  const { colors } = useTheme();
  const toast = useToast();
  const { nameOf, members } = useMemberNames();
  const [i, setI] = useState<Incident | null>(null);
  const [menu, setMenu] = useState<SheetAction[] | null>(null);
  const [form, setForm] = useState<{ title: string; fields: ChoiceField[]; submitLabel: string; run: (v: Record<string, string>) => Promise<void> } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [update, setUpdate] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    try {
      setI(await call<Incident>(`/welfare/incidents/${id}/`));
      setError(null);
    } catch (err) {
      setError(loadError(err, "Could not load the emergency"));
    }
  }, [call, id]);
  useEffect(() => {
    void load();
  }, [load]);

  async function act(key: string, path: string, body: unknown, done: string) {
    setBusy(key);
    setError(null);
    try {
      await call(path, { method: "POST", body: JSON.stringify(body) });
      toast(done);
      await load();
      return true;
    } catch (err) {
      setError(errorText(err));
      return false;
    } finally {
      setBusy(null);
    }
  }

  if (!i) return <Screen back title=" ">{error ? <ErrorNote message={error} onRetry={() => void load()} /> : <Skeleton rows={3} />}</Screen>;

  const open = OPEN.includes(i.status);
  const incidentId = i.id;
  const sheet = (title: string, submitLabel: string, fields: ChoiceField[], path: string, body: (v: Record<string, string>) => object, done: string) =>
    setForm({ title, submitLabel, fields, run: async (v) => {
      await call(`/welfare/incidents/${incidentId}/${path}/`, { method: "POST", body: JSON.stringify(body(v)) });
      toast(done);
      await load();
    } });
  // For the coordinator and welfare officers. The server checks each one.
  const coordinate: SheetAction[] = i.can_coordinate ? [
    ...(open ? ["responding", "stabilised", "recovery"].filter((s) => s !== i.status).map((s) => ({
      label: `Move to ${labelFor(s).toLowerCase()}`, onPress: () => void act("move", `/welfare/incidents/${incidentId}/status/`, { status: s }, "Updated."),
    })) : []),
    ...(open ? [{ label: "Assign a responder", onPress: () => sheet("Assign a responder", "Assign", [
      { name: "username", label: "Responder", kind: "choice" as const, required: true,
        options: (members.data || []).filter((m) => m.username).map((m) => ({ id: m.username as string, label: m.display_name })) },
      { name: "role", label: "What they should do", required: true },
    ], "assign", (v) => ({ username: v.username, role: v.role }), "Assigned; they've been alerted and given a task.") }] : []),
    ...(open ? [{ label: "Resolve", onPress: () => sheet("Resolve the emergency", "Resolve", [
      { name: "confirmation", label: "How was it resolved, and who confirmed it?", required: true, multiline: true },
    ], "resolve", (v) => ({ confirmation: v.confirmation }), "Resolved.") }] : []),
    ...(i.status === "resolved" ? [{ label: "Close", onPress: () => sheet("Close the emergency", "Close", [
      { name: "reason", label: "Closing note", required: true, multiline: true },
    ], "close", (v) => ({ reason: v.reason }), "Closed.") }] : []),
    ...(!open ? [{ label: "Reopen", destructive: true, onPress: () => sheet("Reopen the emergency", "Reopen", [
      { name: "reason", label: "Why reopen it?", required: true, multiline: true },
    ], "reopen", (v) => ({ reason: v.reason }), "Reopened.") }] : []),
  ] : [];

  return (
    <Screen name={labelFor(i.kind)}
      back
      onRefresh={async () => {
        setRefreshing(true);
        await load();
        setRefreshing(false);
      }}
      refreshing={refreshing}
    >
      <Title size={25}>{labelFor(i.kind)}</Title>
      <View style={{ flexDirection: "row", gap: 12, marginTop: 8, flexWrap: "wrap", alignItems: "center" }}>
        <StatusDot label={labelFor(i.priority)} tone={priorityTone(i.priority)} />
        <StatusDot label={labelFor(i.status)} tone={statusTone(i.status)} />
        {i.immediate_danger ? <StatusDot label="Someone in danger" tone="danger" /> : null}
      </View>
      <Meta style={{ marginTop: 6 }}>{`${i.reference} · reported by ${nameOf(i.reporter)} · ${formatDateTime(i.created_at)}`}</Meta>
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}

      {i.can_acknowledge && !i.acknowledged_by ? (
        <View style={{ marginTop: 16 }}>
          <PrimaryButton label="Acknowledge, I'm on it" busy={busy === "ack"} onPress={() => void act("ack", `/welfare/incidents/${i.id}/acknowledge/`, {}, "Acknowledged. You're coordinating until you hand over.")} />
        </View>
      ) : null}

      <SectionHead title="What we know" />
      <Facts
        items={[
          ["Where", i.location || null],
          ["What's going on", i.description || null],
          ["Done so far", i.action_taken || null],
          ["Help needed", i.help_needed || null],
          ["Affected", i.affected.length ? i.affected.map((p) => p.name).join(", ") : null],
          ["Coordinating", i.coordinator ? nameOf(i.coordinator) : i.acknowledged_by ? nameOf(i.acknowledged_by) : "Nobody yet"],
          ["Resolution", i.resolution || null],
        ]}
      />

      {i.responders.length ? (
        <>
          <SectionHead title="Responders" aside={i.responders.length} />
          <Rows>
            {i.responders.map((r) => (
              <Row key={r.username} icon={Users} title={nameOf(r.username)} meta={labelFor(r.role)} />
            ))}
          </Rows>
        </>
      ) : null}

      <SectionHead title="Updates" aside={i.updates.length || undefined} />
      {i.updates.length ? (
        <Card>
          {i.updates.map((u, n) => (
            <View key={`${u.at}-${n}`} style={{ padding: 16, gap: 4, borderBottomWidth: n < i.updates.length - 1 ? 1 : 0, borderBottomColor: colors.border }}>
              <View style={{ flexDirection: "row", gap: 8, flexWrap: "wrap" }}>
                <Text style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 14 }}>{nameOf(u.by)}</Text>
                <Meta>{formatDateTime(u.at)}</Meta>
              </View>
              <Body>{u.text}</Body>
            </View>
          ))}
        </Card>
      ) : (
        <Empty>No updates yet.</Empty>
      )}
      {open ? (
        <View style={{ marginTop: 12 }}>
          <TextField label="Post an update" value={update} onChangeText={setUpdate} multiline style={{ minHeight: 72, textAlignVertical: "top" }} />
          <PrimaryButton
            label="Post update"
            disabled={!update.trim()}
            busy={busy === "update"}
            onPress={async () => {
              if (await act("update", `/welfare/incidents/${i.id}/update/`, { text: update.trim() }, "Update posted")) setUpdate("");
            }}
          />
        </View>
      ) : null}
      {coordinate.length ? (
        <View style={{ marginTop: 14 }}>
          <SecondaryButton label="Coordinate" onPress={() => setMenu(coordinate)} />
        </View>
      ) : null}
      <ActionSheet open={Boolean(menu)} title="Coordinate" actions={menu || []} onClose={() => setMenu(null)} />
      <ChoiceSheet open={Boolean(form)} title={form?.title || ""} fields={form?.fields || []} submitLabel={form?.submitLabel || ""}
        onSubmit={(v) => form?.run(v) ?? Promise.resolve()} onClose={() => setForm(null)} />
    </Screen>
  );
}
