import { useEffect, useState } from "react";
import { Text, View } from "react-native";
import { errorText } from "@/lib/api";
import type { ActionCard, AssistantTask, CardField } from "@/lib/assistant";
import { useSession } from "@/lib/session";
import { DateField } from "./DateField";
import { MoneyField } from "./MoneyField";
import { FONT } from "./fonts";
import { useTheme } from "./theme";
import { TimeField } from "./TimeField";
import { CheckRow, Chips, Dropdown, ErrorNote, LinkButton, PrimaryButton, Sheet, Skeleton, TextField } from "./ui";

type Values = Record<string, string | string[]>;
/** More choices than this open in a list you can search. */
const FEW = 5;

/**
 * Correct what a card says before Confirm: a name the voice got wrong, a date, an amount. Saving makes the card again on
 * the server, with the same checks; it still waits for Confirm. The family app and FamilyAI have the same file.
 */
export function EditCard({ card, onChange, onClose }: { card: ActionCard; onChange: (next: ActionCard) => void; onClose: () => void }) {
  const { call } = useSession();
  const [fields, setFields] = useState<CardField[] | null>(null);
  const [values, setValues] = useState<Values>({});
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function load(chosen = "") {
    setError(null);
    try {
      const next = (await call<{ fields: CardField[] }>(`/assistant/actions/${card.id}/edit/${chosen}`)).fields;
      setFields(next);
      // After another record was picked, only what goes with it is filled in again.
      setValues((now) => Object.fromEntries(next.map((f) => [f.name, chosen && !f.depends ? now[f.name] ?? f.value : f.value])));
    } catch (err) {
      setError(errorText(err, "Couldn't open it. Try again."));
    }
  }
  useEffect(() => { void load(); }, [card.id]); // eslint-disable-line react-hooks/exhaustive-deps

  function set(f: CardField, value: string | string[]) {
    setValues((now) => ({ ...now, [f.name]: value }));
    if (f.reload && typeof value === "string" && value) void load(`?${encodeURIComponent(f.name)}=${encodeURIComponent(value)}`);
  }

  const isMoment = (name: string) => fields?.some((f) => f.name === name && f.kind === "moment");

  async function save() {
    // A time whose day was cleared is no moment at all.
    const given = Object.fromEntries(Object.entries(values).map(([k, v]) => [k, typeof v === "string" && /^T\d/.test(v) && isMoment(k) ? "" : v]));
    setBusy(true);
    setError(null);
    try {
      onChange(await call<ActionCard>(`/assistant/actions/${card.id}/edit/`, { method: "POST", body: JSON.stringify({ fingerprint: card.fingerprint, values: given }) }));
      onClose();
    } catch (err) {
      setError(errorText(err, "Couldn't change it. Try again."));
    } finally {
      setBusy(false);
    }
  }

  const hidden = (fields || []).some((f) => f.extra);
  return (
    <Sheet open title="Edit" onClose={onClose}>
      {!fields ? (error ? null : <Skeleton rows={3} />) : fields.filter((f) => more || !f.extra).map((f) => (
        <OneField key={f.name} f={f} value={values[f.name] ?? f.value} onChange={(v) => set(f, v)} />
      ))}
      {hidden && !more ? <LinkButton label="More details" onPress={() => setMore(true)} /> : null}
      {error ? <ErrorNote message={error} onRetry={fields ? undefined : () => void load()} /> : null}
      {fields ? <PrimaryButton label="Save" busy={busy} disabled={busy} onPress={() => void save()} /> : null}
    </Sheet>
  );
}

function OneField({ f, value, onChange }: { f: CardField; value: string | string[]; onChange: (v: string | string[]) => void }) {
  const { colors } = useTheme();
  const text = Array.isArray(value) ? value.join("\n") : value;
  const named = (children: React.ReactNode) => (
    <View style={{ marginBottom: 16 }}>
      <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 13, marginBottom: 6 }}>{f.label}</Text>
      {children}
    </View>
  );
  if (f.kind === "choice") {
    const options = f.required ? f.options : [{ id: "", label: "None" }, ...f.options];
    return named(options.length <= FEW
      ? <Chips label={f.label} value={text} options={options} onChange={onChange} />
      : <Dropdown label={f.label} value={text} options={options} onChange={onChange} />);
  }
  if (f.kind === "many") {
    const on = Array.isArray(value) ? value : [];
    return named(f.options.map((o) => (
      <CheckRow key={o.id} label={o.label} checked={on.includes(o.id)} onToggle={() => onChange(on.includes(o.id) ? on.filter((x) => x !== o.id) : [...on, o.id])} />
    )));
  }
  if (f.kind === "date") return <DateField label={f.label} value={text} onChange={onChange} />;
  if (f.kind === "time") return <TimeField label={f.label} value={text} onChange={onChange} />;
  if (f.kind === "moment") {
    const [day = "", time = ""] = text.split("T");
    return (
      <>
        <DateField label={f.label} value={day} onChange={(d) => onChange(`${d}T${time || "09:00"}`)} />
        <TimeField label={`${f.label}, time`} value={time} onChange={(t) => onChange(`${day}T${t}`)} />
      </>
    );
  }
  if (f.kind === "number" && f.money) return <MoneyField label={f.label} value={text} onChangeText={onChange} />;
  const long = f.kind === "long" || f.kind === "lines";
  return (
    <TextField label={f.label} value={text} multiline={long} hint={f.kind === "lines" ? "One on each line" : undefined}
      keyboardType={f.kind === "number" ? "decimal-pad" : "default"} style={long ? { minHeight: 96, textAlignVertical: "top" } : undefined}
      onChangeText={(t) => onChange(f.kind === "lines" ? t.split("\n") : t)} />
  );
}

/** Correct a plan's words before Start. */
export function EditPlan({ task, onChange, onClose }: { task: AssistantTask; onChange: (next: AssistantTask) => void; onClose: () => void }) {
  const { call } = useSession();
  const [goal, setGoal] = useState(task.goal);
  const [steps, setSteps] = useState(task.steps.map((s) => s.text));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      onChange(await call<AssistantTask>(`/assistant/tasks/${task.id}/edit/`, { method: "POST", body: JSON.stringify({ goal, steps }) }));
      onClose();
    } catch (err) {
      setError(errorText(err, "Couldn't change it. Try again."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet open title="Edit the plan" onClose={onClose}>
      <TextField label="Plan" value={goal} onChangeText={setGoal} multiline maxLength={300} />
      {steps.map((s, i) => (
        <TextField key={i} label={`Step ${i + 1}`} value={s} multiline maxLength={200} onChangeText={(t) => setSteps((now) => now.map((x, n) => (n === i ? t : x)))} />
      ))}
      {error ? <ErrorNote message={error} /> : null}
      <PrimaryButton label="Save" busy={busy} disabled={busy} onPress={() => void save()} />
    </Sheet>
  );
}
