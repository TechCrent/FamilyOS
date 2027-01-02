/** Room templates: a short list of what a room should have, put into one room or many at once. */
import { useEffect, useState } from "react";
import { View } from "react-native";
import { ListChecks } from "lucide-react-native";
import { ActionSheet, Body, CheckRow, Empty, ErrorNote, Meta, PrimaryButton, Row, Rows, SecondaryButton, Sheet, Skeleton, useToast, type SheetAction } from "./ui";
import { FormSheet, ReasonSheet } from "./forms";
import { errorText } from "@/lib/api";
import { keepKinds, templateRows, templateText, templateWords, type Template } from "@/lib/propertyItems";
import { roomsUnder, type Part } from "@/lib/propertyParts";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type Step = "list" | "form" | "use" | "remove";

export function RoomTemplates({ open, propertyId, part, all, onClose, onUsed }: { open: boolean; propertyId: string; part: Part | null; all: Part[]; onClose: () => void; onUsed: () => Promise<void> }) {
  const { call } = useSession();
  const toast = useToast();
  const base = `/properties/${propertyId}/room-templates/`;
  const load = useApi<{ templates: Template[]; can: { change: boolean } }>(open ? base : null);
  const [step, setStep] = useState<Step>("list");
  const [one, setOne] = useState<Template | null>(null);
  const [menu, setMenu] = useState<Template | null>(null);
  useEffect(() => {
    if (open) { setStep("list"); setOne(null); setMenu(null); }
  }, [open]);
  const back = () => { setStep("list"); setOne(null); };
  const change = Boolean(load.data?.can.change);
  const actions: SheetAction[] = menu ? [
    { label: "Put it in rooms", onPress: () => { setOne(menu); setStep("use"); } },
    ...(change ? [
      { label: "Edit", onPress: () => { setOne(menu); setStep("form"); } },
      { label: "Delete the template", destructive: true, onPress: () => { setOne(menu); setStep("remove"); } },
    ] : []),
  ] : [];
  return (
    <>
      <Sheet open={open && step === "list" && !menu} title="Room templates" onClose={onClose}>
        {load.error && !load.data ? <ErrorNote message={load.error} onRetry={() => void load.reload()} /> : null}
        {!load.data && !load.error ? <Skeleton rows={2} /> : null}
        {load.data?.templates.length ? (
          <Rows>{load.data.templates.map((t) => <Row key={t.id} icon={ListChecks} title={t.name} meta={templateWords(t.rows)} onPress={() => setMenu(t)} />)}</Rows>
        ) : load.data ? <Empty icon={ListChecks}>A template lists what a room should have, so many rooms can be filled at once.</Empty> : null}
        {change ? <View style={{ marginTop: 12 }}><SecondaryButton label="New template" onPress={() => { setOne(null); setStep("form"); }} /></View> : null}
      </Sheet>
      <ActionSheet open={open && Boolean(menu)} title={menu?.name || ""} actions={actions} onClose={() => setMenu(null)} />
      <FormSheet open={open && step === "form"} title={one ? `Edit ${one.name}` : "New template"} submitLabel="Save"
        fields={[
          { name: "name", label: "Name", hint: "Such as Double room.", required: true, initial: one?.name || "" },
          { name: "rows", label: "What is in it", hint: "One thing on each line, with its number first: 2 Lamp", required: true, multiline: true, initial: one ? templateText(one.rows) : "", check: (v) => templateRows(v).problem },
        ]}
        onSubmit={async (v) => {
          await call(one ? `${base}${one.id}/` : base, { method: one ? "PATCH" : "POST", body: JSON.stringify({ name: v.name, rows: keepKinds(templateRows(v.rows).rows, one?.rows || []) }) });
          toast("Saved.");
          await load.reload();
        }}
        onClose={back} />
      <ReasonSheet open={open && step === "remove"} title={`Delete ${one?.name || ""}?`} intro="The furniture already in rooms stays." submitLabel="Delete" destructive
        onSubmit={async () => { await call(`${base}${one!.id}/`, { method: "DELETE" }); toast("Deleted."); await load.reload(); }} onClose={back} />
      <UseSheet open={open && step === "use"} template={one} rooms={roomsUnder(all, part?.id || null)} onClose={back}
        onSend={async (ids) => {
          const out = await call<{ items_added: number }>(`${base}${one!.id}/use/`, { method: "POST", body: JSON.stringify({ component_ids: ids }) });
          toast(out.items_added ? `${out.items_added} added.` : "These rooms already have everything.");
          await onUsed();
        }} />
    </>
  );
}

const MOST_ROOMS = 60;

function UseSheet({ open, template, rooms, onClose, onSend }: { open: boolean; template: Template | null; rooms: { value: string; label: string }[]; onClose: () => void; onSend: (ids: string[]) => Promise<void> }) {
  const [picked, setPicked] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open) { setPicked(rooms.length === 1 ? [rooms[0].value] : []); setError(null); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
  const everyone = rooms.slice(0, MOST_ROOMS).map((r) => r.value);
  async function go() {
    if (!picked.length) return setError("Choose at least one room.");
    if (picked.length > MOST_ROOMS) return setError(`Choose up to ${MOST_ROOMS} rooms at once.`);
    setBusy(true);
    setError(null);
    try {
      await onSend(picked);
      onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet open={open} title={`Put ${template?.name || ""} in…`} onClose={onClose}>
      <Meta style={{ marginBottom: 8 }}>Only what a room is missing is added.</Meta>
      {rooms.length > 1 ? <CheckRow label={rooms.length > MOST_ROOMS ? `The first ${MOST_ROOMS}` : "All of them"} checked={picked.length === everyone.length} onToggle={() => setPicked(picked.length === everyone.length ? [] : everyone)} /> : null}
      {rooms.map((r) => <CheckRow key={r.value} label={r.label} checked={picked.includes(r.value)} onToggle={() => setPicked((p) => (p.includes(r.value) ? p.filter((x) => x !== r.value) : [...p, r.value]))} />)}
      {!rooms.length ? <Body>There are no rooms here yet.</Body> : null}
      {error ? <Body tone="danger" style={{ marginVertical: 8 }}>{error}</Body> : null}
      {rooms.length ? <View style={{ marginTop: 12 }}><PrimaryButton label="Add" busy={busy} onPress={() => void go()} /></View> : null}
    </Sheet>
  );
}
