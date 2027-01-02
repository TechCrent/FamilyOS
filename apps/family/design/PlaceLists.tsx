import { useCallback, useEffect, useState } from "react";
import { View } from "react-native";
import { Body, Card, ErrorNote, Meta, PrimaryButton, SecondaryButton, SectionHead, useToast } from "./ui";
import { ChoiceSheet } from "./ChoiceSheet";
import { ReasonSheet } from "./forms";
import { errorText } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { daysToRestore, openAsks, successorAskLine, type DeletedRow, type Handover, type SuccessorAsk } from "@/lib/place";
import { LocalPages } from "./PagedList";
import { useSession } from "@/lib/session";

/** Loads a list from the places endpoints. An older server has none of them: the list is simply empty. */
function usePlaceList<T>(path: string): { rows: T[]; problem: string | null; reload: () => Promise<void> } {
  const { call } = useSession();
  const [rows, setRows] = useState<T[]>([]);
  const [problem, setProblem] = useState<string | null>(null);
  const reload = useCallback(async () => {
    try {
      const out = await call<T[] | { results?: T[] }>(path);
      setRows(Array.isArray(out) ? out : out?.results || []);
      setProblem(null);
    } catch (err) {
      const status = (err as { status?: number }).status;
      setRows([]);
      setProblem(status === 404 || status === 403 ? null : errorText(err));
    }
  }, [call, path]);
  useEffect(() => { void reload(); }, [reload]);
  return { rows, problem, reload };
}

const KIND_WORD: Record<string, string> = { business: "Business", property: "Property", deal: "Deal", investment: "Investment" };

/** "Recently deleted" for businesses and properties, next to the one for money. Restore stays open for 30 days. */
export function DeletedPlaces({ onChanged }: { onChanged?: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const { rows, problem, reload } = usePlaceList<DeletedRow>("/places/deleted/");
  const [asking, setAsking] = useState<DeletedRow | null>(null);
  if (!rows.length) return problem ? <ErrorNote message={problem} onRetry={() => void reload()} /> : null;
  return (
    <>
      <SectionHead title="Recently deleted businesses and properties" aside={rows.length} />
      <LocalPages rows={rows} keepScroll>{(page) => (
        <Card>
          {page.map((r) => (
            <View key={r.id} style={{ padding: 16, gap: 6 }}>
              <Body>{`${KIND_WORD[r.target_type] || "Record"}: ${r.name}`}</Body>
              <Meta>{`Deleted ${formatDate(r.deleted_at)}. ${daysToRestore(r.restorable_until)} days left to bring it back.`}</Meta>
              <PrimaryButton label="Restore" onPress={() => setAsking(r)} />
            </View>
          ))}
        </Card>
      )}</LocalPages>
      <ReasonSheet open={Boolean(asking)} title="Bring it back?" intro={asking?.name} prompt="Note (optional)" required={false} submitLabel="Restore"
        onClose={() => setAsking(null)}
        onSubmit={async () => {
          if (!asking) return;
          try {
            await call(`/places/deleted/${asking.id}/restore/`, { method: "POST", body: "{}" });
            toast("Restored");
          } catch (err) {
            toast(errorText(err));
          }
          setAsking(null);
          await reload();
          onChanged?.();
        }} />
    </>
  );
}

/** People who named me to take over: "Someone named you", with Yes and No. */
export function SuccessorsAsked() {
  const { call } = useSession();
  const toast = useToast();
  const { rows, reload } = usePlaceList<SuccessorAsk>("/places/successors/asked/");
  const open = openAsks(rows);
  if (!open.length) return null;
  const answer = async (r: SuccessorAsk, yes: boolean) => {
    try {
      await call(`/places/successors/${r.id}/answer/`, { method: "POST", body: JSON.stringify({ yes }) });
      toast(yes ? "Thank you. You are named." : "Answered.");
    } catch (err) {
      toast(errorText(err));
    }
    await reload();
  };
  return (
    <>
      <SectionHead title="Someone named you" aside={open.length} />
      <LocalPages rows={open} keepScroll>{(page) => (
        <Card>
          {page.map((r) => (
            <View key={r.id} style={{ padding: 16, gap: 8 }}>
              <Body>{successorAskLine(r)}</Body>
              <PrimaryButton label="Yes" onPress={() => void answer(r, true)} />
              <SecondaryButton label="No" onPress={() => void answer(r, false)} />
            </View>
          ))}
        </Card>
      )}</LocalPages>
    </>
  );
}

/** Handovers offered to me, or that I must choose for. Accept or decline, or choose the person. */
export function HandoversOffered() {
  const { call } = useSession();
  const toast = useToast();
  const { rows, reload } = usePlaceList<Handover>("/places/handovers/");
  const [choosing, setChoosing] = useState<Handover | null>(null);
  if (!rows.length) return null;
  const post = async (h: Handover, what: string, body: object, done: string) => {
    try {
      await call(`/places/handovers/${h.id}/${what}/`, { method: "POST", body: JSON.stringify(body) });
      toast(done);
    } catch (err) {
      toast(errorText(err));
    }
    await reload();
  };
  return (
    <>
      <SectionHead title="Handovers" aside={rows.length} />
      <LocalPages rows={rows} keepScroll>{(page) => (
        <Card>
          {page.map((h) => (
            <View key={h.id} style={{ padding: 16, gap: 8 }}>
              <Body>{h.name}</Body>
              <Meta>{[h.label, h.cause_label, `from ${h.from}`, h.caretaker ? "To look after it for now" : null, h.offer_ends_at ? `Answer by ${formatDate(h.offer_ends_at)}` : null, h.status_label].filter(Boolean).join(" · ")}</Meta>
              {h.can_choose ? (
                <PrimaryButton label={h.my_choice ? "Change who you chose" : "Choose who takes over"} onPress={() => setChoosing(h)} />
              ) : !h.can_accept ? null : (
                <>
                  <PrimaryButton label="Accept" onPress={() => void post(h, "accept", {}, "Accepted.")} />
                  <SecondaryButton label="Decline" onPress={() => void post(h, "decline", {}, "Declined.")} />
                </>
              )}
            </View>
          ))}
        </Card>
      )}</LocalPages>
      <ChoiceSheet open={Boolean(choosing)} title="Who takes over?" intro={choosing?.name} submitLabel="Choose"
        fields={[{ name: "person", label: "Who", required: true, kind: "choice", options: (choosing?.choices || []).map((c) => ({ id: c.person_id, label: c.name })) }]}
        onClose={() => setChoosing(null)}
        onSubmit={async (v) => {
          if (!choosing) return;
          await call(`/places/handovers/${choosing.id}/choose/`, { method: "POST", body: JSON.stringify({ person_id: v.person }) });
          toast("Chosen. They are asked.");
          await reload();
        }} />
    </>
  );
}
