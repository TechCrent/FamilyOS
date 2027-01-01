import { useEffect, useState } from "react";
import { View } from "react-native";
import { Body, Dropdown, Meta, PrimaryButton, SecondaryButton, Sheet, TextField, ToggleRow, useToast } from "./ui";
import { DateField } from "./DateField";
import { useWhenOpen } from "./PlaceParts";
import { errorText } from "@/lib/api";
import { toDateParam } from "@/lib/format";
import { changeView, deleteView, placeActionIds, TARGET_TYPE, type PlaceActionId, type PlaceFields, type PlaceOptions, type PlaceThing, type Successors } from "@/lib/place";
import { useSession } from "@/lib/session";

export type AskKind = "delete" | "to_family" | "to_private";

const ASK: Record<AskKind, { title: (n: string) => string; button: string; reason: string; destructive?: boolean; done: string }> = {
  delete: { title: (n) => `Delete ${n}?`, button: "Delete", reason: "Why?", destructive: true, done: "Asked. You'll be told when it's answered." },
  to_family: { title: (n) => `Make ${n} a family record?`, button: "Ask to make it family", reason: "Why?", done: "Asked. It stays yours and usable meanwhile." },
  to_private: { title: (n) => `Make ${n} private?`, button: "Ask to make it private", reason: "Why?", done: "Asked. You'll be told when it's answered." },
};

/** Delete, make family or make private: the server's own words, what blocks it, who else decides, then the request. */
export function PlaceAskSheet({ kind, thing, id, name, onClose, onDone }: { kind: AskKind | null; thing: PlaceThing; id: string; name: string; onClose: () => void; onDone: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const [reason, setReason] = useState("");
  const [adult, setAdult] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const open = kind !== null;
  const { data, problem } = useWhenOpen<PlaceOptions>(open, () => call(`/places/requests/options/?kind=${kind}&target_type=${TARGET_TYPE[thing]}&target_id=${id}`));
  useEffect(() => { if (open) { setReason(""); setAdult(""); setError(null); } }, [open, kind]);
  if (!kind) return null;
  const spec = ASK[kind];
  const v = kind === "delete" || kind === "to_private" ? deleteView(data) : changeView(data);
  const alone = v.ready && v.alone === "now";
  async function send() {
    if (!kind) return;
    if (!alone && !reason.trim()) return setError("Please give a reason.");
    if (v.ready && v.pickAdult && !adult) return setError("Choose who else decides.");
    setBusy(true);
    setError(null);
    try {
      const approver = v.ready ? (v.pickAdult ? adult : v.soleAdult) : null;
      await call("/places/requests/", { method: "POST", body: JSON.stringify({ kind, target_type: TARGET_TYPE[thing], target_id: id, reason: reason.trim(), ...(approver ? { approver_id: approver } : {}) }) });
      toast(alone ? "Done." : spec.done);
      onClose();
      onDone();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet open title={spec.title(name)} onClose={onClose}>
      {problem ? <Body>{problem}</Body> : !v.ready ? <Body tone="secondary">One moment.</Body> : v.blocked ? (
        <View style={{ gap: 8, paddingBottom: 8 }}>
          <Body>{kind === "delete" ? "Not yet. Settle these first." : "Not yet."}</Body>
          {v.problems.map((p) => <Body key={p} tone="secondary">{p}</Body>)}
          <SecondaryButton label="Close" onPress={onClose} />
        </View>
      ) : (
        <View style={{ paddingBottom: 8 }}>
          {v.words ? <Body tone="secondary" style={{ marginBottom: 12 }}>{v.words}</Body> : null}
          {v.pickAdult ? (
            <>
              <Meta style={{ marginBottom: 6 }}>Who else decides?</Meta>
              <Dropdown label="Who else decides?" value={adult} onChange={setAdult} options={v.adults.map((a) => ({ id: a.id, label: a.name }))} />
              <View style={{ height: 12 }} />
            </>
          ) : null}
          <TextField label={alone ? "Note (optional)" : spec.reason} value={reason} onChangeText={setReason} multiline style={{ minHeight: 80, textAlignVertical: "top" }} error={error} />
          {spec.destructive ? <SecondaryButton danger label={alone ? "Delete it" : spec.button} onPress={send} disabled={busy} /> : <PrimaryButton label={spec.button} onPress={send} busy={busy} />}
        </View>
      )}
    </Sheet>
  );
}

/** Name who takes over: in order, each asked. One list for this one, or for everything private. */
export function SuccessorsSheet({ open, thing, id, name, onClose }: { open: boolean; thing: PlaceThing; id: string; name: string; onClose: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const [ids, setIds] = useState<string[]>([]);
  const [forAll, setForAll] = useState(false);
  const [add, setAdd] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { data, problem } = useWhenOpen<Successors>(open, () => call(`/places/successors/?target_type=${TARGET_TYPE[thing]}&target_id=${id}`));
  useEffect(() => {
    if (data) { setIds(data.rows.slice().sort((a, b) => a.position - b.position).map((r) => r.person_id)); setForAll(data.for_all); setAdd(""); setError(null); }
  }, [data]);
  const names = new Map([...(data?.choices || []).map((c) => [c.person_id, c.name] as const), ...(data?.rows || []).map((r) => [r.person_id, r.name] as const)]);
  const left = (data?.choices || []).filter((c) => !ids.includes(c.person_id));
  async function save() {
    setBusy(true);
    setError(null);
    try {
      await call("/places/successors/", { method: "PUT", body: JSON.stringify({ person_ids: ids, ...(forAll ? {} : { target_type: TARGET_TYPE[thing], target_id: id }) }) });
      toast("Saved. Each person is asked.");
      onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet open={open} title="Who takes over?" onClose={onClose}>
      {problem ? <Body>{problem}</Body> : !data ? <Body tone="secondary">One moment.</Body> : (
        <View style={{ gap: 10, paddingBottom: 8 }}>
          <Body tone="secondary">If you can't look after {name}, the first person who says yes does. They are asked now.</Body>
          {ids.map((p, i) => {
            const row = data.rows.find((r) => r.person_id === p);
            return (
              <View key={p} style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
                <View style={{ flex: 1 }}><Body>{`${i + 1}. ${names.get(p) || "Someone"}`}</Body>{row?.answer_label ? <Meta>{row.answer_label}</Meta> : null}</View>
                <SecondaryButton label="Remove" onPress={() => setIds(ids.filter((x) => x !== p))} />
              </View>
            );
          })}
          {left.length ? <Dropdown label="Add someone" value={add} placeholder="Add someone" onChange={(p) => { setIds([...ids, p]); setAdd(""); }} options={left.map((c) => ({ id: c.person_id, label: c.name }))} /> : null}
          <ToggleRow label="Use this for everything private of mine" value={forAll} onChange={setForAll} />
          {error ? <Body tone="danger">{error}</Body> : null}
          <PrimaryButton label="Save" onPress={save} busy={busy} />
        </View>
      )}
    </Sheet>
  );
}

/** A household has moved out of a property: the day it ended. */
export function MovedOutSheet({ open, id, households, onClose, onDone }: { open: boolean; id: string; households?: { id: string; name: string }[]; onClose: () => void; onDone: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const [household, setHousehold] = useState("");
  const [day, setDay] = useState(toDateParam(new Date()));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { if (open) { setHousehold(households?.length === 1 ? households[0].id : ""); setDay(toDateParam(new Date())); setError(null); } }, [open, households]);
  async function send() {
    if (households?.length && !household) return setError("Choose who moved out.");
    setBusy(true);
    setError(null);
    try {
      await call(`/properties/${id}/actions/moved_out/`, { method: "POST", body: JSON.stringify({ ended_on: day, ...(household ? { household_id: household } : {}) }) });
      toast("Moved out.");
      onClose();
      onDone();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet open={open} title="Someone moved out" onClose={onClose}>
      <View style={{ paddingBottom: 8 }}>
        <Body tone="secondary" style={{ marginBottom: 12 }}>This ends their link to the property. Nothing else is deleted.</Body>
        {households?.length ? <><Meta style={{ marginBottom: 6 }}>Who moved out?</Meta><Dropdown label="Who moved out?" value={household} onChange={setHousehold} options={households.map((h) => ({ id: h.id, label: h.name }))} /><View style={{ height: 12 }} /></> : null}
        <DateField label="Moved out on" value={day} onChange={setDay} error={error} max={toDateParam(new Date())} />
        <PrimaryButton label="Save" onPress={send} busy={busy} />
      </View>
    </Sheet>
  );
}

const LABEL: Record<PlaceActionId, string> = {
  edit: "Edit", make_family: "Make it family", make_private: "Make it private", successor: "Who takes over", moved_out: "Someone moved out", delete: "Delete",
};

/**
 * The actions that are not needed every day, on the record's "More" page: edit, make family, make private, who takes over,
 * moved out, delete. A button shows only when the server's `can` list names it.
 */
export function PlaceMore({ x, thing, id, name, onEdit, onMovedOut, reload }: {
  x: PlaceFields; thing: PlaceThing; id: string; name: string; onEdit?: () => void; onMovedOut?: () => void; reload: () => void;
}) {
  const [ask, setAsk] = useState<AskKind | null>(null);
  const [successors, setSuccessors] = useState(false);
  const ids = placeActionIds(x, { edit: Boolean(onEdit), movedOut: Boolean(onMovedOut) });
  const run: Record<PlaceActionId, () => void> = {
    edit: () => onEdit?.(), make_family: () => setAsk("to_family"), make_private: () => setAsk("to_private"), successor: () => setSuccessors(true),
    moved_out: () => onMovedOut?.(), delete: () => setAsk("delete"),
  };
  if (!ids.length) return null;
  return (
    <>
      <View style={{ gap: 10, marginTop: 4 }}>
        {ids.map((a) => <SecondaryButton key={a} label={LABEL[a]} danger={a === "delete"} onPress={run[a]} />)}
      </View>
      <PlaceAskSheet kind={ask} thing={thing} id={id} name={name} onClose={() => setAsk(null)} onDone={reload} />
      <SuccessorsSheet open={successors} thing={thing} id={id} name={name} onClose={() => setSuccessors(false)} />
    </>
  );
}
