import { useEffect, useMemo, useState } from "react";
import { Pressable, Text, View } from "react-native";
import { Check } from "lucide-react-native";
import { errorText } from "@/lib/api";
import { useTheme } from "./theme";
import { FONT } from "./fonts";
import { MoneyField } from "./MoneyField";
import { Body, Chips, Dropdown, ErrorNote, Meta, PrimaryButton, SecondaryButton, Sheet, TextField } from "./ui";
import { DateField } from "./DateField";
import { ISO_DATE } from "@/lib/dates";

/** Ask for a reason (or an optional note) before an action, then run it. Errors stay in the sheet. With no `prompt` it only asks "are you sure?". */
export function ReasonSheet({
  open,
  title,
  intro,
  prompt,
  submitLabel,
  required = true,
  destructive,
  onSubmit,
  onClose,
}: {
  open: boolean;
  title: string;
  intro?: string;
  prompt?: string;
  submitLabel: string;
  required?: boolean;
  destructive?: boolean;
  onSubmit: (reason: string) => Promise<void>;
  onClose: () => void;
}) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open) {
      setReason("");
      setError(null);
    }
  }, [open]);

  async function submit() {
    if (prompt && required && !reason.trim()) {
      setError("Please give a reason.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onSubmit(reason.trim());
      onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet open={open} title={title} onClose={onClose}>
      {intro ? <Body tone="secondary" style={{ marginBottom: 12 }}>{intro}</Body> : null}
      {prompt ? <TextField label={prompt} value={reason} onChangeText={setReason} multiline style={{ minHeight: 96, textAlignVertical: "top" }} error={error} autoFocus /> : error ? <Body tone="danger" style={{ marginBottom: 12 }}>{error}</Body> : null}
      {destructive ? (
        <SecondaryButton danger label={busy ? "Working…" : submitLabel} onPress={submit} disabled={busy} />
      ) : (
        <PrimaryButton label={submitLabel} onPress={submit} busy={busy} />
      )}
    </Sheet>
  );
}

/** `username` is the value picked; `meta` is the small line shown under the name (the username if not given). */
export type Person = { username: string; name: string; meta?: string | null };

/** Choose one family member, with a search box. */
export function PersonSheet({ open, title, people, selected, onPick, onClose, allowNone }: { open: boolean; title: string; people: Person[]; selected?: string | null; onPick: (username: string | null) => void; onClose: () => void; allowNone?: string }) {
  const { colors } = useTheme();
  const [q, setQ] = useState("");
  useEffect(() => {
    if (open) setQ("");
  }, [open]);
  const shown = useMemo(() => {
    // "@kw" finds usernames starting with kw, as in a message.
    const needle = q.trim().toLowerCase().replace(/^@/, "");
    return people.filter((p) => !needle || p.name.toLowerCase().includes(needle) || (p.meta === undefined && p.username.toLowerCase().includes(needle)));
  }, [people, q]);
  const row = (key: string, label: string, meta: string | null, on: boolean, value: string | null) => (
    <Pressable
      key={key}
      accessibilityRole="radio"
      accessibilityState={{ checked: on }}
      onPress={() => {
        onPick(value);
        onClose();
      }}
      style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", minHeight: 52, paddingHorizontal: 4, borderRadius: 8, backgroundColor: pressed ? colors["surface-2"] : "transparent" })}
    >
      <View style={{ flex: 1 }}>
        <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 15 }}>{label}</Text>
        {meta ? <Meta>{meta}</Meta> : null}
      </View>
      {on ? <Check size={20} color={colors.text} /> : null}
    </Pressable>
  );
  return (
    <Sheet open={open} title={title} onClose={onClose}>
      <TextField label="Search" value={q} onChangeText={setQ} autoCapitalize="none" placeholder="Name or username" />
      {allowNone ? row("none", allowNone, null, !selected, null) : null}
      {shown.map((p) => row(p.username, p.name, p.meta === undefined ? p.username : p.meta, selected === p.username, p.username))}
      {!shown.length ? <Meta>No one matches.</Meta> : null}
    </Sheet>
  );
}

/** One field of a FormSheet. `check` returns a problem to show, or null. */
export type FormField = {
  name: string;
  label: string;
  initial?: string;
  hint?: string;
  required?: boolean;
  multiline?: boolean;
  keyboard?: "default" | "decimal-pad" | "numbers-and-punctuation";
  /** An amount of money: the box shows commas ("1,234.50"); the value is still plain ("1234.50"). */
  money?: boolean;
  /** A date: DD/MM/YYYY or a calendar; the value is YYYY-MM-DD (phase 5). */
  date?: boolean;
  /** One of a few choices, tapped. */
  options?: { id: string; label: string }[];
  /** The choices are many: a list that opens, not chips. */
  dropdown?: boolean;
  /** A password: hidden as it's typed, never trimmed or auto-corrected. */
  secure?: boolean;
  /** No capitals or corrections added while typing, such as a username. */
  asTyped?: boolean;
  check?: (value: string) => string | null;
};

/** A few short fields in a sheet, then one action. Errors stay in the sheet; it closes on success. */
export function FormSheet({
  open,
  title,
  intro,
  fields,
  submitLabel,
  destructive,
  onSubmit,
  onClose,
}: {
  open: boolean;
  title: string;
  intro?: string;
  fields: FormField[];
  submitLabel: string;
  destructive?: boolean;
  onSubmit: (values: Record<string, string>) => Promise<void>;
  onClose: () => void;
}) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  // `at` is the field that is wrong; a problem from the server belongs to none.
  const [error, setProblem] = useState<{ text: string; at?: string } | null>(null);
  const setError = (text: string | null, at?: string) => setProblem(text ? { text, at } : null);
  const key = fields.map((f) => `${f.name}=${f.initial ?? ""}`).join("|");
  useEffect(() => {
    if (open) {
      setValues(Object.fromEntries(fields.map((f) => [f.name, f.initial ?? ""])));
      setError(null);
    }
    // Reset only when the sheet opens or its fields change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, key]);

  async function submit() {
    for (const f of fields) {
      const v = f.secure ? (values[f.name] ?? "") : (values[f.name] ?? "").trim();
      if (f.required && !v) return setError(`Fill in "${f.label}".`, f.name);
      const problem = v && f.date && !ISO_DATE.test(v) ? `Write "${f.label}" as day/month/year.` : v && f.check ? f.check(v) : null;
      if (problem) return setError(problem, f.name);
    }
    setBusy(true);
    setError(null);
    try {
      await onSubmit(Object.fromEntries(fields.map((f) => [f.name, f.secure ? (values[f.name] ?? "") : (values[f.name] ?? "").trim()])));
      onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet open={open} title={title} onClose={onClose}>
      {intro ? <Body tone="secondary" style={{ marginBottom: 12 }}>{intro}</Body> : null}
      {fields.map((f, i) => f.options ? (
        <View key={f.name} style={{ marginBottom: 14 }}>
          <Meta style={{ marginBottom: 6 }}>{f.label}</Meta>
          {f.dropdown
            ? <Dropdown label={f.label} value={values[f.name] ?? ""} options={f.options} onChange={(v) => setValues((cur) => ({ ...cur, [f.name]: v }))} />
            : <Chips label={f.label} value={values[f.name] ?? ""} options={f.options} onChange={(v) => setValues((cur) => ({ ...cur, [f.name]: v }))} />}
          {f.hint ? <Meta style={{ marginTop: 6 }}>{f.hint}</Meta> : null}
          {error?.at === f.name ? <View style={{ marginTop: 6 }}><ErrorNote message={error.text} /></View> : null}
        </View>
      ) : f.date ? (
        <DateField
          key={f.name}
          label={f.label}
          hint={f.hint}
          value={values[f.name] ?? ""}
          onChange={(v) => setValues((cur) => ({ ...cur, [f.name]: v }))}
          error={error?.at === f.name ? error.text : null}
        />
      ) : f.money ? (
        <MoneyField
          key={f.name}
          label={f.label}
          hint={f.hint}
          value={values[f.name] ?? ""}
          onChangeText={(v) => setValues((cur) => ({ ...cur, [f.name]: v }))}
          autoFocus={i === 0}
          error={error?.at === f.name ? error.text : null}
        />
      ) : (
        <TextField
          key={f.name}
          label={f.label}
          hint={f.hint}
          value={values[f.name] ?? ""}
          onChangeText={(v) => setValues((cur) => ({ ...cur, [f.name]: v }))}
          multiline={f.multiline}
          secureTextEntry={f.secure}
          autoCapitalize={f.secure || f.asTyped ? "none" : undefined}
          autoCorrect={f.secure || f.asTyped ? false : undefined}
          keyboardType={f.keyboard ?? "default"}
          autoFocus={i === 0}
          style={f.multiline ? { minHeight: 80, textAlignVertical: "top" } : undefined}
          error={error?.at === f.name ? error.text : null}
        />
      ))}
      {/* Said again by the button when the field itself may be scrolled out of sight. */}
      {error && error.at !== fields[fields.length - 1]?.name ? <View style={{ marginBottom: 12 }}><ErrorNote message={error.text} /></View> : null}
      {destructive ? (
        <SecondaryButton danger label={busy ? "Working…" : submitLabel} onPress={submit} disabled={busy} />
      ) : (
        <PrimaryButton label={submitLabel} onPress={submit} busy={busy} />
      )}
    </Sheet>
  );
}
