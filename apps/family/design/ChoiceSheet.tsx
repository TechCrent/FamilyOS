import { useEffect, useState } from "react";
import { View } from "react-native";
import { errorText } from "@/lib/api";
import { Body, Chips, PrimaryButton, SecondaryButton, Sheet, TextField } from "./ui";
import type { FormField } from "./forms";
import { DateField } from "./DateField";
import { ISO_DATE } from "@/lib/dates";

export type ChoiceField = FormField & {
  kind?: "text" | "date" | "choice";
  options?: { id: string; label: string }[];
  /** Show the field only while the other answers call for it; a hidden field isn't sent. */
  when?: (values: Record<string, string>) => boolean;
};

export function ChoiceSheet({ open, title, intro, fields: allFields, submitLabel, destructive, onSubmit, onClose }: {
  open: boolean;
  title: string;
  intro?: string;
  fields: ChoiceField[];
  submitLabel: string;
  destructive?: boolean;
  onSubmit: (values: Record<string, string>) => Promise<void>;
  onClose: () => void;
}) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fields = allFields.filter((f) => !f.when || f.when(values));
  const key = allFields.map((f) => `${f.name}=${f.initial ?? ""}`).join("|");

  useEffect(() => {
    if (open) {
      setValues(Object.fromEntries(allFields.map((f) => [f.name, f.initial ?? ""])));
      setError(null);
    }
  }, [open, key]);

  async function submit() {
    for (const f of fields) {
      const v = (values[f.name] ?? "").trim();
      if (f.required && !v) return setError(`Fill in "${f.label}".`);
      const problem = v && (f.date || f.kind === "date") && !ISO_DATE.test(v) ? `Write "${f.label}" as day/month/year.` : v && f.check ? f.check(v) : null;
      if (problem) return setError(problem);
    }
    setBusy(true);
    setError(null);
    try {
      await onSubmit(Object.fromEntries(fields.map((f) => [f.name, (values[f.name] ?? "").trim()])));
      onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const lastText = fields.map((f, i) => (f.kind === "choice" ? -1 : i)).filter((i) => i >= 0).pop() ?? -1;

  return (
    <Sheet open={open} title={title} onClose={onClose}>
      {intro ? <Body tone="secondary" style={{ marginBottom: 12 }}>{intro}</Body> : null}
      {fields.map((f, i) =>
        f.kind === "choice" ? (
          <View key={f.name} style={{ marginBottom: 12 }}>
            <Body tone="secondary" style={{ marginBottom: 6 }}>{f.label}</Body>
            <Chips label={f.label} value={values[f.name] || ""} options={f.options || []} onChange={(v) => setValues((cur) => ({ ...cur, [f.name]: v }))} />
          </View>
        ) : f.kind === "date" || f.date ? (
          <DateField
            key={f.name}
            label={f.label}
            hint={f.hint}
            value={values[f.name] ?? ""}
            onChange={(v) => setValues((cur) => ({ ...cur, [f.name]: v }))}
            error={i === lastText ? error : null}
          />
        ) : (
          <TextField
            key={f.name}
            label={f.label}
            hint={f.hint}
            value={values[f.name] ?? ""}
            onChangeText={(v) => setValues((cur) => ({ ...cur, [f.name]: v }))}
            multiline={f.multiline}
            keyboardType={f.keyboard ?? "default"}
            autoFocus={i === 0}
            style={f.multiline ? { minHeight: 80, textAlignVertical: "top" } : undefined}
            error={i === lastText ? error : null}
          />
        ),
      )}
      {lastText < 0 && error ? <Body tone="danger" style={{ marginBottom: 12 }}>{error}</Body> : null}
      {destructive ? (
        <SecondaryButton danger label={busy ? "Working…" : submitLabel} onPress={() => void submit()} disabled={busy} />
      ) : (
        <PrimaryButton label={submitLabel} onPress={() => void submit()} busy={busy} />
      )}
    </Sheet>
  );
}
