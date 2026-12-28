import { View } from "react-native";
import { Chips, Meta, SecondaryButton } from "./ui";
import { MoneyField } from "./MoneyField";
import { money } from "@/lib/finance";
import { partsLeft, splitEqually, type PartsMode } from "@/lib/investments";

/**
 * Who put in how much: each person's part as an amount or as a percentage (one switch for the whole list). Blank for all
 * means shared equally. Shows live what is left to share out.
 */
export function InvestorParts({ people, mode, values, onMode, onValues, principal, currency }: {
  people: { id: string; name: string }[]; mode: PartsMode; values: string[]; onMode: (m: PartsMode) => void; onValues: (v: string[]) => void;
  principal: number; currency: string;
}) {
  const left = partsLeft(mode, values, principal);
  const anyGiven = values.some((v) => v.trim() !== "");
  const show = (n: number) => (mode === "percent" ? `${n}%` : money(String(n), currency));
  return (
    <View style={{ gap: 4 }}>
      <Chips label="Share it out by" value={mode} onChange={(m) => { onMode(m as PartsMode); onValues(people.map(() => "")); }}
        options={[{ id: "percent", label: "Percentages" }, { id: "amount", label: "Amounts" }]} />
      <View style={{ height: 8 }} />
      {people.map((p, i) => (
        <MoneyField key={p.id} label={`${p.name}${mode === "percent" ? " (%)" : ` (${currency})`}`} value={values[i] ?? ""}
          onChangeText={(v) => onValues(values.map((x, j) => (j === i ? v : x)))} placeholder={mode === "percent" ? "0" : "0.00"} />
      ))}
      <Meta>{anyGiven ? (Math.abs(left) <= 0.01 ? "All shared out." : left > 0 ? `${show(left)} left to share out.` : `${show(-left)} too much.`) : "Left blank, it is shared equally."}</Meta>
      <SecondaryButton label="Split equally" onPress={() => onValues(splitEqually(people.length, mode, principal))} />
    </View>
  );
}
