/** "Does it repeat?": the same choice for a task and an event. The rest shows only once a repeat is chosen. */
import { useEffect, useState } from "react";
import { View } from "react-native";
import { DateField } from "./DateField";
import { Chips, ErrorNote, Meta, PrimaryButton, Sheet, TextField } from "./ui";
import { WeekdayPicker } from "./WeekdayPicker";
import { errorText } from "@/lib/api";
import { chooseOften, everyLabel, HOW_OFTEN, NO_REPEAT, repeatProblem, type Frequency, type RepeatForm } from "@/lib/repeat";

/** `first`: the first day it falls on. `always`: it is about repeating already, so "Doesn't repeat" isn't offered. */
export function RepeatFields({ value, onChange, first, always }: { value: RepeatForm; onChange: (v: RepeatForm) => void; first: string; always?: boolean }) {
  const set = (more: Partial<RepeatForm>) => onChange({ ...value, ...more });
  return (
    <View>
      <Chips label="Repeat" value={value.frequency} onChange={(f: Frequency) => onChange(chooseOften(value, f, first))}
        options={always ? HOW_OFTEN : [{ id: "" as Frequency, label: "Doesn't repeat" }, ...HOW_OFTEN]} />
      {value.frequency === "weekly" ? <WeekdayPicker value={value.weekdays} onChange={(weekdays) => set({ weekdays })} /> : null}
      {value.frequency ? (
        <View style={{ marginTop: 12 }}>
          <TextField label={everyLabel(value.frequency)} value={value.interval} onChangeText={(t) => set({ interval: t.replace(/\D/g, "") })} keyboardType="number-pad" />
          <DateField label="Last day (optional)" value={value.until} onChange={(until) => set({ until })} hint="Leave it empty to go on for good." />
        </View>
      ) : null}
    </View>
  );
}

/** Making something that is already there repeat. */
export function RepeatSheet({ open, title, first, most = 52, onSave, onClose }: {
  open: boolean; title: string; first: string; most?: number; onSave: (v: RepeatForm) => Promise<void>; onClose: () => void;
}) {
  const [value, setValue] = useState<RepeatForm>(NO_REPEAT);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    setValue(chooseOften(NO_REPEAT, "weekly", first));
    setError(null);
  }, [open, first]);

  async function save() {
    const problem = repeatProblem(value, first, most);
    setError(problem);
    if (problem) return;
    setBusy(true);
    try {
      await onSave(value);
      onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet open={open} title={title} onClose={onClose}>
      <Meta style={{ marginBottom: 2 }}>How often</Meta>
      <RepeatFields value={value} onChange={setValue} first={first} always />
      {error ? <View style={{ marginBottom: 12 }}><ErrorNote message={error} /></View> : null}
      <PrimaryButton label="Repeat" busy={busy} onPress={() => void save()} />
    </Sheet>
  );
}
