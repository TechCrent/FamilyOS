/**
 * "Which place is it for?": an optional choice on a form that records money, shown only when the server lists
 * places for the book (GET entities/<id>/places-to-mark/). One place takes all of it; "Split it" asks an amount for each.
 */
import { useEffect, useRef, useState } from "react";
import { View } from "react-native";
import { Body, CheckRow, Chips, LinkButton, Meta, PrimaryButton, Row, Rows, Sheet } from "./ui";
import { MoneyField } from "./MoneyField";
import { errorText } from "@/lib/api";
import { amountText } from "@/lib/amounts";
import {
  NO_MARKS, chooseOne, markKey, marksPayload, marksProblem, mayChangeMarks, offerMarks, pickFromRows, placeOptions, setAmount, startPick, startSplit, togglePlace,
  type MarkPick, type MarkPlace, type MarkRow,
} from "@/lib/marks";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

/** The places to choose from and the choice, for a form on a book (`base` is `/finance/entities/<id>`). Reset when the form opens. */
export function useMarks(base: string | null, open: boolean, preselect?: string | null) {
  const load = useApi<{ places?: MarkPlace[] }>(open && base ? `${base}/places-to-mark/` : null);
  const places = Array.isArray(load.data?.places) ? (load.data?.places as MarkPlace[]) : [];
  const [pick, setPick] = useState<MarkPick>(NO_MARKS);
  const placesKey = places.map(markKey).join(",");
  useEffect(() => {
    if (open) setPick(startPick(preselect, places));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, placesKey, preselect]);
  return { places, pick, setPick };
}

/** The choice on the form: nothing at all when the server named no places. */
export function MarksField({ places, pick, onChange, total, currency }: { places: MarkPlace[]; pick: MarkPick; onChange: (p: MarkPick) => void; total?: string; currency?: string }) {
  if (!offerMarks(places)) return null;
  const options = placeOptions(places);
  const problem = marksProblem(pick, total);
  return (
    <View style={{ marginBottom: 12 }}>
      <Meta style={{ marginBottom: 6 }}>Which place is it for?</Meta>
      {pick.split ? (
        <>
          {options.map((o) => {
            const on = pick.keys.includes(o.id);
            return (
              <View key={o.id}>
                <CheckRow label={o.label} checked={on} onToggle={() => onChange(togglePlace(pick, o.id))} />
                {on ? <MoneyField label={`Amount for ${o.label}${currency ? ` (${currency})` : ""}`} value={pick.amounts[o.id] || ""} onChangeText={(v) => onChange(setAmount(pick, o.id, v))} /> : null}
              </View>
            );
          })}
          {problem ? <Body tone="danger" style={{ marginBottom: 6 }}>{problem}</Body> : null}
          <LinkButton label="One place only" onPress={() => onChange(chooseOne(pick.keys[0] || ""))} />
        </>
      ) : (
        <>
          <Chips label="Which place is it for?" value={pick.keys[0] || ""} onChange={(key) => onChange(chooseOne(key))} options={[{ id: "", label: "None" }, ...options]} />
          {places.length > 1 && pick.keys.length ? <LinkButton label="Split it" onPress={() => onChange(startSplit(pick))} /> : null}
        </>
      )}
    </View>
  );
}

/** The places a record is for, and (when the server allows it) a way to change them. Nothing for a server that doesn't know marks. */
export function RecordPlaces({ base, txId, total, currency, direction, showAmounts }: { base: string; txId: string; total: string | null; currency: string; direction: "in" | "out" | "move"; showAmounts: boolean }) {
  const { call } = useSession();
  const load = useApi<{ marks?: MarkRow[]; can_change?: boolean }>(`${base}/transactions/${txId}/marks/`);
  const [changing, setChanging] = useState(false);
  const marks = load.data?.marks || [];
  const may = mayChangeMarks(load.data?.can_change, marks);
  const choices = useApi<{ places?: MarkPlace[] }>(changing ? `${base}/places-to-mark/` : null);
  const places = choices.data?.places || [];
  const [pick, setPick] = useState<MarkPick>(NO_MARKS);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const seeded = useRef(false);
  useEffect(() => {
    if (!changing) { seeded.current = false; return; }
    if (!seeded.current) { seeded.current = true; setPick(pickFromRows(marks, total)); setError(null); }
  }, [changing, marks, total]);
  if (!marks.length && !may) return null;
  const sign = direction === "in" ? "+" : direction === "out" ? "\u2212" : "";

  async function save() {
    const problem = marksProblem(pick, total);
    if (problem) return setError(problem);
    setBusy(true);
    setError(null);
    try {
      await call(`${base}/transactions/${txId}/marks/`, { method: "POST", body: JSON.stringify({ marks: marksPayload(pick) || [] }) });
      setChanging(false);
      await load.reload();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <View style={{ marginTop: 14 }}>
      <Meta style={{ marginBottom: 6 }}>Which place it is for</Meta>
      {marks.length ? (
        <Rows>
          {marks.map((m, i) => (
            <Row key={`${m.target_id || "x"}-${i}`} strong={false} title={m.name} arrow={false}
              aside={showAmounts && m.amount !== null ? `${sign}${amountText(m.amount, currency)}` : undefined} asideTone={showAmounts && m.amount !== null && sign ? direction : undefined} />
          ))}
        </Rows>
      ) : <Meta>None yet.</Meta>}
      {may ? <LinkButton label="Change" onPress={() => setChanging(true)} /> : null}
      <Sheet open={changing} title="Which place is it for?" onClose={() => setChanging(false)}>
        <View style={{ paddingBottom: 8 }}>
          {places.length ? <MarksField places={places} pick={pick} onChange={setPick} total={total || undefined} currency={currency} /> : <Meta style={{ marginBottom: 12 }}>There is no place to choose.</Meta>}
          {error ? <Body tone="danger" style={{ marginBottom: 8 }}>{error}</Body> : null}
          <PrimaryButton label="Save" onPress={() => void save()} busy={busy} />
        </View>
      </Sheet>
    </View>
  );
}
