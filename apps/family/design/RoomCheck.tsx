/** Checking a room against its list, and the checks made before. */
import { useEffect, useState } from "react";
import { View } from "react-native";
import { ClipboardCheck } from "lucide-react-native";
import { Body, Chips, ErrorNote, Meta, PrimaryButton, Row, Rows, SectionHead, Sheet, Skeleton, TextField } from "./ui";
import { Pager } from "./Pager";
import { errorText } from "@/lib/api";
import { formatDate, labelFor } from "@/lib/format";
import { checkRows, checkWords, itemTitle, type CheckStart, type RoomCheck } from "@/lib/propertyItems";
import type { Part } from "@/lib/propertyParts";
import { useApi } from "@/lib/useApi";
import { usePaged } from "@/lib/usePaged";

const FOUND = [{ id: "good", label: "Good" }, { id: "worn", label: "Worn" }, { id: "broken", label: "Broken" }, { id: "missing", label: "Missing" }];

export function RoomCheckSheet({ open, propertyId, part, onClose, onSend }: { open: boolean; propertyId: string; part: Part; onClose: () => void; onSend: (rows: object[], note: string) => Promise<void> }) {
  const load = useApi<CheckStart>(open ? `/properties/${propertyId}/room-checks/start/?component=${part.id}` : null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open) { setAnswers({}); setNote(""); setError(null); }
  }, [open]);
  const things = load.data?.items || [];
  const left = things.filter((t) => !answers[t.item_id]).length;
  async function save() {
    if (left) return setError(left === 1 ? "One thing isn't answered yet." : `${left} things aren't answered yet.`);
    setBusy(true);
    setError(null);
    try {
      await onSend(checkRows(Object.fromEntries(things.map((t) => [t.item_id, answers[t.item_id]]))), note.trim());
      onClose();
    } catch (err) {
      setError(errorText(err));
      await load.reload();
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet open={open} title={`Check ${part.name}`} onClose={onClose}>
      {load.error && !load.data ? <ErrorNote message={load.error} onRetry={() => void load.reload()} /> : null}
      {!load.data && !load.error ? <Skeleton rows={3} /> : null}
      {load.data && !things.length ? <Body>Nothing is listed in this room itself. Open a room inside it to check that one.</Body> : null}
      {things.map((t) => (
        <View key={t.item_id} style={{ marginBottom: 16 }}>
          <Body style={{ marginBottom: 6 }}>{itemTitle(t)}</Body>
          <Chips label={t.name} value={answers[t.item_id] || ""} options={FOUND} onChange={(v) => { setAnswers((a) => ({ ...a, [t.item_id]: v })); setError(null); }} />
        </View>
      ))}
      {things.length ? <TextField label="Note" hint="Optional." value={note} onChangeText={setNote} multiline /> : null}
      {error ? <Body tone="danger" style={{ marginBottom: 8 }}>{error}</Body> : null}
      {things.length ? <PrimaryButton label="Save the check" busy={busy} onPress={() => void save()} /> : null}
    </Sheet>
  );
}

export function RoomChecks({ propertyId, part }: { propertyId: string; part: Part | null }) {
  const load = usePaged<RoomCheck>(`/properties/${propertyId}/room-checks/${part ? `?component=${part.id}` : ""}`);
  const [one, setOne] = useState<RoomCheck | null>(null);
  if (!load.data?.count) return null;
  return (
    <View style={{ marginTop: 16 }}>
      <SectionHead title="Room checks" aside={load.data.count} />
      <Rows>
        {load.data.results.map((c) => <Row key={c.id} icon={ClipboardCheck} strong={false} title={part ? checkWords(c) : `${c.component.name}: ${checkWords(c)}`} meta={[formatDate(c.checked_on), c.checked_by].filter(Boolean).join(" · ")} onPress={() => setOne(c)} />)}
      </Rows>
      <Pager page={load.data} onChange={load.setPage} keepScroll />
      <Sheet open={Boolean(one)} title={one ? `${one.component.name}, ${formatDate(one.checked_on)}` : ""} onClose={() => setOne(null)}>
        {one?.note ? <Body style={{ marginBottom: 12 }}>{one.note}</Body> : null}
        {one?.rows.map((r) => (
          <View key={r.item_id} style={{ flexDirection: "row", justifyContent: "space-between", paddingVertical: 6 }}>
            <Body>{itemTitle({ name: r.name, quantity: r.expected })}</Body><Meta>{labelFor(r.condition)}</Meta>
          </View>
        ))}
      </Sheet>
    </View>
  );
}
