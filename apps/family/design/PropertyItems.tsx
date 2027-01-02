/** Furniture and equipment: the whole property's, or what is inside one building, floor or room. Buttons come from the server. */
import { useEffect, useState } from "react";
import { View } from "react-native";
import { Armchair, Refrigerator } from "lucide-react-native";
import { ActionSheet, Body, Chips, Dropdown, Empty, ErrorNote, LinkButton, Meta, PrimaryButton, Row, Rows, SecondaryButton, SectionHead, Sheet, Skeleton, TextField, useToast, type SheetAction } from "./ui";
import { DateField } from "./DateField";
import { EyeButton, useHiddenAmounts } from "./HiddenAmounts";
import { MoneyField } from "./MoneyField";
import { Pager } from "./Pager";
import { FormSheet, ReasonSheet } from "./forms";
import { RoomChecks, RoomCheckSheet } from "./RoomCheck";
import { RoomTemplates } from "./RoomTemplates";
import { errorText } from "@/lib/api";
import { formatDate, formatMoney, labelFor } from "@/lib/format";
import { EMPTY_ITEM, itemForm, itemMeta, itemPayload, itemProblem, itemTitle, itemsPage, itemsQuery, quantityProblem, type HomeAppliance, type Item, type ItemForm, type ItemList, type OwnerKind } from "@/lib/propertyItems";
import { partNames, type Part } from "@/lib/propertyParts";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type Send = (path: string, method: string, body: object, done: string) => Promise<void>;
type Open = "add" | "edit" | "move" | "gone" | "bring" | "check" | "templates" | null;

export function PropertyItems({ propertyId, part, all, currency }: { propertyId: string; part: Part | null; all: Part[]; currency: string }) {
  const { call } = useSession();
  const toast = useToast();
  const [q, setQ] = useState("");
  const [condition, setCondition] = useState("");
  const [gone, setGone] = useState(false);
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<Open>(null);
  const [item, setItem] = useState<Item | null>(null);
  const [round, setRound] = useState(0);
  const where = part?.id || null;
  useEffect(() => setPage(1), [q, condition, gone, where]);
  const base = `/properties/${propertyId}/`;
  const load = useApi<ItemList>(`${base}items/${itemsQuery({ part: where, q, condition, gone }, page)}`);
  const homes = useApi<{ appliances: HomeAppliance[] }>(`${base}items/appliances/`);
  const list = load.data;
  const waiting = (homes.data?.appliances || []).filter((a) => !a.brought && !a.elsewhere);
  const filtered = Boolean(q || condition || gone);

  const send: Send = async (path, method, body, done) => {
    await call(`${base}${path}`, { method, body: JSON.stringify(body) });
    toast(done);
    setItem(null);
    setRound((n) => n + 1);
    await Promise.all([load.reload(), homes.reload()]);
  };
  if (!list && load.error) return <ErrorNote message={load.error} onRetry={() => void load.reload()} />;
  if (!list) return <Skeleton rows={3} />;
  if (!list.total && !filtered && !list.can.add && !waiting.length) return null;
  const more: SheetAction[] = [
    ...(waiting.length ? [{ label: "Bring a household appliance", onPress: () => setOpen("bring") }] : []),
  ];
  return (
    <View style={{ marginTop: 16 }}>
      <SectionHead title="Furniture and equipment" aside={list.total || undefined} action={list.can.add ? { label: "Add", onPress: () => { setItem(null); setOpen("add"); } } : undefined} />
      {list.total > 5 || filtered ? (
        <>
          <TextField label="Search" value={q} onChangeText={setQ} />
          <Chips label="Condition" value={gone ? "gone" : condition} options={[{ id: "", label: "All" }, ...list.conditions.filter((c) => c !== "good").map((c) => ({ id: c, label: labelFor(c) })), { id: "gone", label: "With gone" }]}
            onChange={(v) => { setGone(v === "gone"); setCondition(v === "gone" ? "" : v); }} />
          <View style={{ height: 12 }} />
        </>
      ) : null}
      {list.items.length ? (
        <Rows>
          {list.items.map((i) => <Row key={i.id} icon={i.appliance_id ? Refrigerator : Armchair} strong={false} title={itemTitle(i)} meta={itemMeta(i, where)} onPress={() => { setItem(i); setOpen(null); }} />)}
        </Rows>
      ) : <Empty icon={Armchair}>{filtered ? "Nothing matches." : "Nothing here yet."}</Empty>}
      <Pager page={itemsPage(list)} onChange={setPage} keepScroll />
      <View style={{ gap: 8, marginTop: 12 }}>
        {part && list.can.check && list.total ? <SecondaryButton label={`Check ${part.name}`} onPress={() => setOpen("check")} /> : null}
        {more.map((a) => <SecondaryButton key={a.label} label={a.label} onPress={a.onPress} />)}
        {list.can.add || list.can.templates ? <LinkButton label="Room templates" onPress={() => setOpen("templates")} /> : null}
      </View>
      <RoomChecks key={round} propertyId={propertyId} part={part} />

      <ItemSheet item={open === null ? item : null} currency={currency} onClose={() => setItem(null)} onPick={setOpen} />
      <ItemFormSheet open={open === "add" || open === "edit"} item={open === "edit" ? item : null} list={list} parts={all} where={where} currency={currency} onClose={() => setOpen(null)}
        onSend={async (f, room) => open === "edit" && item
          ? send(`items/${item.id}/`, "PATCH", itemPayload(f, item), "Saved.")
          : send("items/", "POST", { ...itemPayload(f), component_id: room }, "Added.")} />
      {item ? <MoveItemSheet open={open === "move"} item={item} parts={all} onClose={() => setOpen(null)} onSend={(to, n) => send(`items/${item.id}/move/`, "POST", { component_id: to, quantity: n }, "Moved.")} /> : null}
      {item ? (
        <FormSheet open={open === "gone"} title={`${item.name} is gone`} submitLabel="Take it off the list" destructive
          fields={[
            ...(item.quantity > 1 ? [{ name: "quantity", label: "How many?", required: true, initial: String(item.quantity), keyboard: "numbers-and-punctuation" as const, check: (v: string) => quantityProblem(v, item.quantity) }] : []),
            { name: "reason", label: "What happened to it?", hint: "Sold, broken, given away…", required: true },
          ]}
          onSubmit={(v) => send(`items/${item.id}/gone/`, "POST", { reason: v.reason, ...(v.quantity ? { quantity: Number(v.quantity) } : {}) }, "Done.")}
          onClose={() => setOpen(null)} />
      ) : null}
      <ActionSheet open={open === "bring"} title="Which appliance?" onClose={() => setOpen(null)}
        actions={waiting.map((a) => ({ label: `${a.name} (${a.household.name})`, onPress: () => void send("items/bring/", "POST", { appliance_id: a.id, component_id: where }, "Added.").catch((e) => toast(errorText(e))) }))} />
      {part ? <RoomCheckSheet open={open === "check"} propertyId={propertyId} part={part} onClose={() => setOpen(null)} onSend={(rows, note) => send("room-checks/", "POST", { component_id: part.id, rows, note }, "Check saved.")} /> : null}
      <RoomTemplates open={open === "templates"} propertyId={propertyId} part={part} all={all} onClose={() => setOpen(null)} onUsed={async () => { await load.reload(); }} />
    </View>
  );
}

function ItemSheet({ item, currency, onClose, onPick }: { item: Item | null; currency: string; onClose: () => void; onPick: (o: Open) => void }) {
  const { shown, toggle, mask } = useHiddenAmounts();
  if (!item) return null;
  const facts: [string, string | null][] = [
    ["Where", item.component?.name || "Not in a room"], ["Kind", labelFor(item.category)], ["Condition", labelFor(item.condition)], ["Belongs to", item.owner.label],
    ["Number or code", item.code], ["Bought", item.bought_on ? formatDate(item.bought_on) : null], ["Warranty until", item.warranty_until ? formatDate(item.warranty_until) : null],
    ["Notes", item.notes], ["Gone", item.gone_on ? `${formatDate(item.gone_on)}: ${item.gone_reason}` : null],
  ];
  return (
    <Sheet open title={itemTitle(item)} onClose={onClose}>
      <View style={{ gap: 8, marginBottom: 16 }}>
        {facts.filter(([, v]) => v).map(([k, v]) => <View key={k}><Meta>{k}</Meta><Body>{v}</Body></View>)}
        {item.value_shown && item.value ? (
          <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
            <View><Meta>Worth</Meta><Body>{mask(formatMoney(item.value, currency))}</Body></View>
            <EyeButton shown={shown} onToggle={toggle} />
          </View>
        ) : null}
      </View>
      <View style={{ gap: 8 }}>
        {item.can.change ? <SecondaryButton label="Edit" onPress={() => onPick("edit")} /> : null}
        {item.can.move ? <SecondaryButton label="Move" onPress={() => onPick("move")} /> : null}
        {item.can.gone ? <SecondaryButton danger label="It is gone" onPress={() => onPick("gone")} /> : null}
      </View>
    </Sheet>
  );
}

const OWNERS: { id: OwnerKind; label: string }[] = [{ id: "property", label: "The property" }, { id: "person", label: "Me" }, { id: "other", label: "Someone else" }];

function ItemFormSheet({ open, item, list, parts, where, currency, onClose, onSend }: {
  open: boolean; item: Item | null; list: ItemList; parts: Part[]; where: string | null; currency: string; onClose: () => void; onSend: (f: ItemForm, room: string | null) => Promise<void>;
}) {
  const [f, setF] = useState<ItemForm>(EMPTY_ITEM);
  const [room, setRoom] = useState("");
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    setF(item ? itemForm(item) : EMPTY_ITEM);
    setRoom(where || "");
    setMore(false);
    setError(null);
    // Only when it opens: a reload behind it must not wipe what was typed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
  const set = (change: Partial<ItemForm>) => { setF((x) => ({ ...x, ...change })); setError(null); };
  const appliance = Boolean(item?.appliance_id);
  const owners = item && !OWNERS.some((o) => o.id === item.owner.kind) ? [{ id: item.owner.kind, label: item.owner.label }, ...OWNERS] : OWNERS;
  async function save() {
    const problem = itemProblem(f);
    if (problem) return setError(problem);
    setBusy(true);
    setError(null);
    try {
      await onSend(f, room || null);
      onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet open={open} title={item ? `Edit ${item.name}` : "Add furniture or equipment"} onClose={onClose}>
      {appliance ? null : (
        <>
          <TextField label="What is it?" value={f.name} onChangeText={(name) => set({ name })} />
          <TextField label="How many?" value={f.quantity} onChangeText={(quantity) => set({ quantity })} keyboardType="number-pad" />
          <Meta style={{ marginBottom: 6 }}>Kind</Meta>
          <Dropdown label="Kind" value={f.category} options={list.categories.map((c) => ({ id: c, label: labelFor(c) }))} onChange={(category) => set({ category })} />
          <View style={{ height: 12 }} />
        </>
      )}
      {!item && parts.length ? (
        <>
          <Meta style={{ marginBottom: 6 }}>Where</Meta>
          <Dropdown label="Where" value={room} placeholder="Not in a room" options={[{ id: "", label: "Not in a room" }, ...partNames(parts).map((p) => ({ id: p.value, label: p.label }))]} onChange={setRoom} />
          <View style={{ height: 12 }} />
        </>
      ) : null}
      <Chips label="Condition" value={f.condition} options={list.conditions.filter((c) => item || c !== "missing").map((c) => ({ id: c, label: labelFor(c) }))} onChange={(condition) => set({ condition })} />
      <View style={{ height: 12 }} />
      {!appliance && (!item || item.can.owner) ? (
        <>
          <Chips label="Whose is it?" value={f.owner} options={owners} onChange={(owner) => set({ owner })} />
          <View style={{ height: 12 }} />
          {f.owner === "other" ? <TextField label="Their name" value={f.ownerName} onChangeText={(ownerName) => set({ ownerName })} /> : null}
        </>
      ) : null}
      {more ? (
        <>
          <TextField label="Number or code" hint="Optional." value={f.code} onChangeText={(code) => set({ code })} />
          {appliance ? null : (
            <>
              <DateField label="Bought on" hint="Optional." value={f.bought} onChange={(bought) => set({ bought })} />
              <DateField label="Warranty until" hint="Optional." value={f.warranty} onChange={(warranty) => set({ warranty })} />
            </>
          )}
          {!item || item.can.value ? <MoneyField label={`What it is worth${currency ? ` (${currency})` : ""}`} hint="Optional. This isn't counted as money spent." value={f.value} onChangeText={(value) => set({ value })} /> : null}
          <TextField label="Notes" hint="Optional." value={f.notes} onChangeText={(notes) => set({ notes })} multiline />
        </>
      ) : <LinkButton label="More details" onPress={() => setMore(true)} />}
      {error ? <Body tone="danger" style={{ marginVertical: 8 }}>{error}</Body> : null}
      <PrimaryButton label={item ? "Save" : "Add"} busy={busy} onPress={() => void save()} />
    </Sheet>
  );
}

function MoveItemSheet({ open, item, parts, onClose, onSend }: { open: boolean; item: Item; parts: Part[]; onClose: () => void; onSend: (to: string | null, quantity: number) => Promise<void> }) {
  const [to, setTo] = useState("");
  const [n, setN] = useState(String(item.quantity));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open) { setTo(""); setN(String(item.quantity)); setError(null); }
  }, [open, item.quantity]);
  const places = [...(item.component ? [{ id: "none", label: "Not in a room" }] : []), ...partNames(parts).filter((p) => p.value !== item.component?.id).map((p) => ({ id: p.value, label: p.label }))];
  async function go() {
    const problem = to ? quantityProblem(n, item.quantity) : "Choose where.";
    if (problem) return setError(problem);
    setBusy(true);
    setError(null);
    try {
      await onSend(to === "none" ? null : to, Number(n));
      onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet open={open} title={`Move ${item.name}`} onClose={onClose}>
      <Meta style={{ marginBottom: 6 }}>Where to?</Meta>
      <Dropdown label="Where to?" value={to} placeholder="Choose a place" options={places} onChange={(v) => { setTo(v); setError(null); }} />
      <View style={{ height: 12 }} />
      {item.quantity > 1 ? <TextField label={`How many of the ${item.quantity}?`} value={n} onChangeText={setN} keyboardType="number-pad" /> : null}
      {error ? <Body tone="danger" style={{ marginBottom: 8 }}>{error}</Body> : null}
      <PrimaryButton label="Move" busy={busy} onPress={() => void go()} />
    </Sheet>
  );
}
