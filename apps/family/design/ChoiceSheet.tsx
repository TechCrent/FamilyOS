import { useEffect, useState, type ReactNode } from "react";
import { View } from "react-native";
import { errorText } from "@/lib/api";
import { Body, CheckRow, Chips, PrimaryButton, SecondaryButton, Sheet, TextField } from "./ui";
import { PartialAddError } from "@/lib/addMany";
import type { FormField } from "./forms";
import { DateField } from "./DateField";
import { MoneyField } from "./MoneyField";
import { ISO_DATE } from "@/lib/dates";

export type ChoiceField = FormField & {
  kind?: "text" | "date" | "choice" | "people";
  options?: { id: string; label: string }[];
  /** For "people": the ones already there. They stay in the list, greyed, and cannot be chosen. The value is the chosen ids joined by commas. */
  taken?: string[];
  /** Show the field only while the other answers call for it; a hidden field isn't sent. */
  when?: (values: Record<string, string>) => boolean;
};

export function ChoiceSheet({ open, title, intro, fields: allFields, submitLabel, destructive, extra, onSubmit, onClose }: {
  open: boolean;
  title: string;
  intro?: string;
  fields: ChoiceField[];
  submitLabel: string;
  destructive?: boolean;
  /** More to show under the fields and above the button, e.g. photos to attach. */
  extra?: ReactNode;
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
      // After a partly done add, only the people who failed stay chosen.
      if (err instanceof PartialAddError) {
        const keep = err.keep.join(",");
        setValues((cur) => ({ ...cur, ...Object.fromEntries(allFields.filter((f) => f.kind === "people").map((f) => [f.name, keep])) }));
      }
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const lastText = fields.map((f, i) => (f.kind === "choice" || f.kind === "people" ? -1 : i)).filter((i) => i >= 0).pop() ?? -1;

  return (
    <Sheet open={open} title={title} onClose={onClose}>
      {intro ? <Body tone="secondary" style={{ marginBottom: 12 }}>{intro}</Body> : null}
      {fields.map((f, i) =>
        f.kind === "people" ? (
          <View key={f.name} style={{ marginBottom: 12 }}>
            <Body tone="secondary" style={{ marginBottom: 6 }}>{f.label}</Body>
            {(f.options || []).map((o) => {
              const picked = (values[f.name] || "").split(",").filter(Boolean);
              const already = (f.taken || []).includes(o.id);
              return (
                <CheckRow
                  key={o.id}
                  label={o.label}
                  meta={already ? "Already added" : undefined}
                  checked={already || picked.includes(o.id)}
                  disabled={already}
                  onToggle={() => setValues((cur) => ({ ...cur, [f.name]: (picked.includes(o.id) ? picked.filter((x) => x !== o.id) : [...picked, o.id]).join(",") }))}
                />
              );
            })}
          </View>
        ) : f.kind === "choice" ? (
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
        ) : f.money ? (
          <MoneyField
            key={f.name}
            label={f.label}
            hint={f.hint}
            value={values[f.name] ?? ""}
            onChangeText={(v) => setValues((cur) => ({ ...cur, [f.name]: v }))}
            autoFocus={i === 0}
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
      {extra}
      {lastText < 0 && error ? <Body tone="danger" style={{ marginBottom: 12 }}>{error}</Body> : null}
      {destructive ? (
        <SecondaryButton danger label={busy ? "Working…" : submitLabel} onPress={() => void submit()} disabled={busy} />
      ) : (
        <PrimaryButton label={submitLabel} onPress={() => void submit()} busy={busy} />
      )}
    </Sheet>
  );
}
