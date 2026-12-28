import { createElement } from "react";
import { View } from "react-native";
import { CalendarDays } from "lucide-react-native";
import { ISO_DATE } from "@/lib/dates";
import { useTheme } from "./theme";

/** The browser's own calendar, laid unseen over the icon so a press opens it. */
export function DatePick({ label, value, min, max, onPick }: { label: string; value: string; min: string; max: string; onPick: (iso: string) => void }) {
  const { colors } = useTheme();
  return (
    <View style={{ width: 48, alignSelf: "stretch", alignItems: "center", justifyContent: "center" }}>
      <CalendarDays size={20} color={colors["text-secondary"]} strokeWidth={1.75} />
      {createElement("input", {
        type: "date",
        "aria-label": `Choose ${label.toLowerCase()} on a calendar`,
        value: ISO_DATE.test(value) ? value : "",
        min,
        max,
        onChange: (e: { target: { value: string } }) => { if (ISO_DATE.test(e.target.value)) onPick(e.target.value); },
        onClick: (e: { currentTarget: HTMLInputElement }) => { try { e.currentTarget.showPicker?.(); } catch { /* it opens by itself */ } },
        style: { position: "absolute", inset: 0, width: "100%", height: "100%", opacity: 0, border: 0, padding: 0, cursor: "pointer" },
      })}
    </View>
  );
}
