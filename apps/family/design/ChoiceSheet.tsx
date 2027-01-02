import { useEffect, useRef, useState, type ReactNode } from "react";
import { View } from "react-native";
import { errorText } from "@/lib/api";
import { Body, CheckRow, Chips, PrimaryButton, SecondaryButton, Sheet, TextField } from "./ui";
import { PartialAddError } from "@/lib/addMany";
import type { FormField } from "./forms";
import { DateField } from "./DateField";
import { MoneyField } from "./MoneyField";
import { ISO_DATE } from "@/lib/dates";
import { ChargeLine, useCharge } from "./ChargeLine";

export type ChoiceField = FormField & {
  kind?: "text" | "date" | "choice" | "people" | "charge";
  options?: { id: string; label: string }[];
  /** For "people": the ones already there. They stay in the list, greyed, and cannot be chosen. The value is the chosen ids joined by commas. */
  taken?: string[];
  /** Show the field only while the other answers call for it; a hidden field isn't sent. */
  when?: (values: Record<string, string>) => boolean;
  /** For "charge": which answers say where the money leaves from, where it goes and how much. Hands back `<name>` and `<name>_movement` (see chargeFrom in lib/charges). */
  charge?: { account: (v: Record<string, string>) => string; to?: (v: Record<string, string>) => string; amount: (v: Record<string, string>) => string; currency?: string };
};

type ChargeSend = { charge?: string; charge_movement?: string };
type ChargeEntry = { body: ChargeSend; ready: () => Promise<ChargeSend> };

/** The charge line inside a sheet: it sees the other answers and tells the sheet what to send. */
function ChargeFieldRow({ spec, values, open, onBody }: { spec: NonNullable<ChoiceField["charge"]>; values: Record<string, string>; open: boolean; onBody: (e: ChargeEntry) => void }) {
  const c = useCharge({ accountId: spec.account(values), toAccountId: spec.to?.(values), amount: spec.amount(values), currency: spec.currency, open });
  useEffect(() => { onBody({ body: c.body, ready: c.ready }); }); // the latest, every render
  return <ChargeLine c={c} />;
}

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
  // `at` is the field that is wrong; a problem from the server belongs to none.
  const [error, setProblem] = useState<{ text: string; at?: string } | null>(null);
  const setError = (text: string | null, at?: string) => setProblem(text ? { text, at } : null);
  const charges = useRef<Record<string, ChargeEntry>>({});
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
      if (f.required && !v) return setError(`Fill in "${f.label}".`, f.name);
      const problem = v && (f.date || f.kind === "date") && !ISO_DATE.test(v) ? `Write "${f.label}" as day/month/year.` : v && f.check ? f.check(v) : null;
      if (problem) return setError(problem, f.name);
    }
    setBusy(true);
    setError(null);
    try {
      // A charge still being worked out is waited for (briefly), so a quick tap never leaves it out.
      const waited: Record<string, ChargeSend> = {};
      for (const f of fields) if (f.kind === "charge" && charges.current[f.name]) waited[f.name] = await charges.current[f.name].ready();
      await onSubmit(Object.fromEntries(fields.flatMap((f) => f.kind === "charge"
        ? [[f.name, waited[f.name]?.charge ?? ""], [`${f.name}_movement`, waited[f.name]?.charge_movement ?? ""]]
        : [[f.name, (values[f.name] ?? "").trim()]])));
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

  return (
    <Sheet open={open} title={title} onClose={onClose}>
      {intro ? <Body tone="secondary" style={{ marginBottom: 12 }}>{intro}</Body> : null}
      {fields.map((f, i) =>
        f.kind === "charge" && f.charge ? (
          <ChargeFieldRow key={f.name} spec={f.charge} values={values} open={open} onBody={(e) => { charges.current[f.name] = e; }} />
        ) : f.kind === "people" ? (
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
            {error?.at === f.name ? <Body tone="danger">{error.text}</Body> : null}
          </View>
        ) : f.kind === "choice" ? (
          <View key={f.name} style={{ marginBottom: 12 }}>
            <Body tone="secondary" style={{ marginBottom: 6 }}>{f.label}</Body>
            <Chips label={f.label} value={values[f.name] || ""} options={f.options || []} onChange={(v) => setValues((cur) => ({ ...cur, [f.name]: v }))} />
            {error?.at === f.name ? <Body tone="danger" style={{ marginTop: 6 }}>{error.text}</Body> : null}
          </View>
        ) : f.kind === "date" || f.date ? (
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
            keyboardType={f.keyboard ?? "default"}
            autoFocus={i === 0}
            style={f.multiline ? { minHeight: 80, textAlignVertical: "top" } : undefined}
            error={error?.at === f.name ? error.text : null}
          />
        ),
      )}
      {extra}
      {/* Said again by the button when the field itself may be scrolled out of sight. */}
      {error && error.at !== fields[fields.length - 1]?.name ? <Body tone="danger" style={{ marginBottom: 12 }}>{error.text}</Body> : null}
      {destructive ? (
        <SecondaryButton danger label={busy ? "Working…" : submitLabel} onPress={() => void submit()} disabled={busy} />
      ) : (
        <PrimaryButton label={submitLabel} onPress={() => void submit()} busy={busy} />
      )}
    </Sheet>
  );
}
