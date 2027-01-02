import { useCallback, useEffect, useState, type ReactNode } from "react";
import { View } from "react-native";
import { BedDouble, Building2, DoorOpen, Layers, Warehouse } from "lucide-react-native";
import { LocalPages } from "@/design/PagedList";
import { ActionSheet, Body, Chips, Empty, ErrorNote, Meta, PrimaryButton, Row, Rows, SecondaryButton, SectionHead, Sheet, Skeleton, TextField, useToast, type SheetAction } from "@/design/ui";
import { FormSheet, ReasonSheet } from "@/design/forms";
import { Step } from "./Trail";
import { errorText, loadError } from "@/lib/api";
import { addPayload, addPreview, addProblem, likelyType, moveTargets, type AddForm, type Part, type PartLevel } from "@/lib/propertyParts";
import { useSession } from "@/lib/session";

const ICONS: Record<string, typeof Layers> = { building: Building2, house: Building2, floor: Layers, room: BedDouble, unit: DoorOpen, store: Warehouse };

/** The parts of a property, one level at a time: open a building to see its floors, a floor to see its rooms. */
export function PropertyParts({ propertyId, name, all, onChanged, extra }: { propertyId: string; name: string; all: Part[]; onChanged: () => void; extra?: (part: Part | null) => ReactNode }) {
  const { call } = useSession();
  const toast = useToast();
  const [under, setUnder] = useState<string | null>(null);
  const [level, setLevel] = useState<PartLevel | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [menu, setMenu] = useState(false);
  const [sheet, setSheet] = useState<"edit" | "move" | "close" | null>(null);

  const load = useCallback(async (at: string | null) => {
    try {
      setLevel(await call<PartLevel>(`/properties/${propertyId}/parts/${at ? `?under=${at}` : ""}`));
      setError(null);
    } catch (err) {
      setError(loadError(err, "Could not load the parts"));
    }
  }, [call, propertyId]);
  useEffect(() => {
    void load(under);
  }, [load, under]);

  const open = (id: string | null) => {
    setLevel(null);
    setUnder(id);
  };
  const send = async (path: string, method: string, body: object, done: string) => {
    const next = await call<PartLevel>(`/properties/${propertyId}/parts/${path}`, { method, body: JSON.stringify(body) });
    setLevel(next);
    setUnder(next.here?.id ?? null);
    toast(done);
    onChanged();
  };

  if (error && !level) return <ErrorNote message={error} onRetry={() => void load(under)} />;
  if (!level) return <Skeleton rows={3} />;
  const here = level.here;
  const up = level.path[level.path.length - 1];
  const actions: SheetAction[] = [
    ...(level.can.edit ? [{ label: "Edit", onPress: () => setSheet("edit") }] : []),
    ...(level.can.move ? [{ label: "Move somewhere else", onPress: () => setSheet("move") }] : []),
    ...(level.can.close ? [{ label: "Close it", destructive: true, onPress: () => setSheet("close") }] : []),
  ];
  return (
    <>
      {here ? [...level.path, here].map((x, i, all) => <Step key={x.id} level={3 + i} label={x.name} close={() => open(all[i - 1]?.id ?? null)} />) : null}
      <SectionHead title={here?.name || "Parts"} aside={level.parts.length || undefined} action={level.can.add ? { label: "Add", onPress: () => setAdding(true) } : undefined} />
      {here ? (
        <View style={{ gap: 6, marginBottom: 12 }}>
          <Meta>{[here.type_label, here.reference, ].filter(Boolean).join(" · ")}</Meta>
          {here.description ? <Body>{here.description}</Body> : null}
          {actions.length ? <SecondaryButton label="Change this part" onPress={() => setMenu(true)} /> : null}
        </View>
      ) : null}
      {level.parts.length ? (
        <LocalPages rows={level.parts}>{(rows) => (
          <Rows>
            {rows.map((c) => (
              <Row key={c.id} icon={ICONS[c.component_type] || Layers} title={c.name} meta={[c.type_label, c.inside ? `${c.inside} inside` : null, c.reference].filter(Boolean).join(" · ")} onPress={() => open(c.id)} />
            ))}
          </Rows>
        )}</LocalPages>
      ) : here && level.types.length === 0 ? null : (
        <Empty icon={Layers}>{here ? "Nothing inside yet." : "No parts yet. Add a building, a floor or a room."}</Empty>
      )}
      {extra?.(here)}

      <AddPartSheet open={adding} level={level} onClose={() => setAdding(false)} onSend={(f) => send("", "POST", addPayload(f, here?.id ?? null), "Added.")} />
      <ActionSheet open={menu} title={here?.name || ""} actions={actions} onClose={() => setMenu(false)} />
      <FormSheet
        open={sheet === "edit"}
        title="Edit this part"
        submitLabel="Save"
        fields={[
          { name: "name", label: "Name", required: true, initial: here?.name || "" },
          { name: "reference", label: "Number or code", hint: "Optional.", initial: here?.reference || "" },
          { name: "description", label: "Notes", hint: "Optional.", multiline: true, initial: here?.description || "" },
        ]}
        onSubmit={(v) => send(`${here!.id}/`, "PATCH", v, "Saved.")}
        onClose={() => setSheet(null)}
      />
      <ReasonSheet
        open={sheet === "close"}
        title={`Close ${here?.name || ""}?`}
        intro="Everything inside it closes too. What was recorded there is kept."
        prompt="Why?"
        required={false}
        destructive
        submitLabel="Close it"
        onSubmit={(reason) => send(`${here!.id}/close/`, "POST", { reason }, "Closed.")}
        onClose={() => setSheet(null)}
      />
      {here ? <MoveSheet open={sheet === "move"} part={here} propertyName={name} all={all} onClose={() => setSheet(null)} onSend={(parent) => send(`${here.id}/move/`, "POST", { parent_id: parent }, "Moved.")} /> : null}
    </>
  );
}

function AddPartSheet({ open, level, onClose, onSend }: { open: boolean; level: PartLevel; onClose: () => void; onSend: (f: AddForm) => Promise<void> }) {
  const [form, setForm] = useState<AddForm>({ type: "", many: false, name: "", count: "", first: "1" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    setForm({ type: likelyType(level), many: false, name: "", count: "", first: "1" });
    setError(null);
    // Only when it opens: a reload behind it must not wipe what was typed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
  const set = (change: Partial<AddForm>) => {
    setForm((f) => ({ ...f, ...change }));
    setError(null);
  };
  const label = level.types.find((t) => t.value === form.type)?.label || "";
  const preview = addPreview(form, label);
  return (
    <Sheet open={open} title={level.here ? `Add to ${level.here.name}` : "Add a part"} onClose={onClose}>
      <Chips label="What is it?" value={form.type} options={level.types.map((t) => ({ id: t.value, label: t.label }))} onChange={(type) => set({ type })} />
      <View style={{ height: 16 }} />
      <Chips label="How many?" value={form.many ? "many" : "one"} options={[{ id: "one", label: "One" }, { id: "many", label: "Several, numbered" }]} onChange={(v) => set({ many: v === "many" })} />
      <View style={{ height: 16 }} />
      {form.many ? (
        <>
          <TextField label="How many" value={form.count} onChangeText={(count) => set({ count })} keyboardType="number-pad" />
          <TextField label="First number" value={form.first} onChangeText={(first) => set({ first })} keyboardType="number-pad" />
          <TextField label="Word before the number" hint={`Optional. "${label}" is used if left empty.`} value={form.name} onChangeText={(name) => set({ name })} />
          {preview ? <Meta style={{ marginBottom: 12 }}>{preview}</Meta> : null}
        </>
      ) : (
        <TextField label="Name" value={form.name} onChangeText={(name) => set({ name })} />
      )}
      {error ? <Body tone="danger" style={{ marginBottom: 12 }}>{error}</Body> : null}
      <PrimaryButton
        label="Add"
        busy={busy}
        onPress={async () => {
          const problem = addProblem(form);
          if (problem) return setError(problem);
          setBusy(true);
          setError(null);
          try {
            await onSend(form);
            onClose();
          } catch (err) {
            setError(errorText(err));
          } finally {
            setBusy(false);
          }
        }}
      />
    </Sheet>
  );
}

function MoveSheet({ open, part, propertyName, all, onClose, onSend }: { open: boolean; part: Part; propertyName: string; all: Part[]; onClose: () => void; onSend: (parentId: string | null) => Promise<void> }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (open) setError(null);
  }, [open]);
  const go = async (to: string | null) => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await onSend(to);
      onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  const targets = moveTargets(all, part);
  return (
    <Sheet open={open} title={`Move ${part.name}`} onClose={onClose}>
      {error ? <Body tone="danger" style={{ marginBottom: 12 }}>{error}</Body> : null}
      {!targets.length && !part.parent ? <Body>There is nowhere else to put it yet.</Body> : null}
      <Rows>
        {part.parent ? <Row title={propertyName} meta="Not inside a building or floor" onPress={() => void go(null)} /> : null}
        {targets.map((t) => <Row key={t.id} title={t.label} onPress={() => void go(t.id)} />)}
      </Rows>
    </Sheet>
  );
}
