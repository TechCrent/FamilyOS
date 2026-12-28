import { Pressable, Text, View } from "react-native";
import { Chips } from "./ui";
import { DateField } from "./DateField";
import { FONT } from "./fonts";
import { useTheme } from "./theme";

/** The periods money can be looked at over. */
export type Period = "this_month" | "last_month" | "last_3_months" | "this_year" | "last_year" | "all" | "dates";
export type PeriodValue = { period: Period; from: string; to: string };

export const PERIODS: { id: Period; label: string }[] = [
  { id: "this_month", label: "This month" },
  { id: "last_month", label: "Last month" },
  { id: "last_3_months", label: "The last 3 months" },
  { id: "this_year", label: "This year" },
  { id: "last_year", label: "Last year" },
  { id: "all", label: "All time" },
  { id: "dates", label: "Between two dates" },
];

/** The query for a period, e.g. "period=this_year" or "from=2026-01-01&to=2026-03-31". */
export function periodQuery(v: PeriodValue): string {
  if (v.period !== "dates") return `period=${v.period}`;
  return [v.from ? `from=${v.from}` : "", v.to ? `to=${v.to}` : ""].filter(Boolean).join("&") || "period=all";
}

/** A period: a dropdown of the usual ones, and two dates when "Between two dates" is chosen. */
export function PeriodFilter({ value, onChange }: { value: PeriodValue; onChange: (v: PeriodValue) => void }) {
  return (
    <View style={{ gap: 8 }}>
      <Chips inlineLabel label="Period" value={value.period} onChange={(period) => onChange({ ...value, period })} options={PERIODS} />
      {value.period === "dates" ? (
        <View>
          <DateField label="From" value={value.from} onChange={(from) => onChange({ ...value, from })} />
          <DateField label="To" value={value.to} onChange={(to) => onChange({ ...value, to })} />
        </View>
      ) : null}
    </View>
  );
}

/** Choose any number of things (accounts, books); none chosen means all. Buttons that wrap, ticked when on. */
export function MultiPick({ label, allLabel, options, value, onChange }: {
  label: string;
  allLabel: string;
  options: { id: string; label: string }[];
  value: string[];
  onChange: (v: string[]) => void;
}) {
  const { colors } = useTheme();
  const chip = (id: string | null, text: string, on: boolean) => (
    <Pressable
      key={id || "all"}
      accessibilityRole="checkbox"
      accessibilityState={{ checked: on }}
      accessibilityLabel={text}
      onPress={() => onChange(id === null ? [] : on ? value.filter((v) => v !== id) : [...value, id])}
      style={({ pressed }) => ({
        minHeight: 40,
        paddingHorizontal: 14,
        borderRadius: 20,
        justifyContent: "center",
        borderWidth: 1,
        borderColor: on ? colors.text : colors.border,
        backgroundColor: on ? colors.text : pressed ? colors["surface-2"] : colors.surface,
      })}
    >
      <Text style={{ color: on ? colors.surface : colors.text, fontFamily: FONT.strong, fontSize: 13 }}>{text}</Text>
    </Pressable>
  );
  return (
    <View accessibilityLabel={label} style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
      {chip(null, allLabel, value.length === 0)}
      {options.map((o) => chip(o.id, o.label, value.includes(o.id)))}
    </View>
  );
}

/** Money history by kind of book: all, Funds, Businesses, Properties or Personal. "" means all. */
export function GroupFilter({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <Chips inlineLabel label="Kind of book" value={value} onChange={onChange}
      options={[{ id: "", label: "All books" }, { id: "funds", label: "Funds" }, { id: "businesses", label: "Businesses" }, { id: "properties", label: "Properties" }, { id: "personal", label: "Personal" }]} />
  );
}

/** "&group=funds" for the history and summary requests; nothing for all books. */
export function groupQuery(group: string): string {
  return group ? `group=${group}` : "";
}
