/**
 * A dropdown you can search: tap it, type part of a name, tap the one you want. For choices that
 * can be many (accounts, people), where a row of chips would run off the screen. The choices open
 * in their own sheet with the search box at the top, so the keyboard never covers the matches.
 */
import { useMemo, useState } from "react";
import { Pressable, Text, View } from "react-native";
import { Check, ChevronDown } from "lucide-react-native";
import { TourTarget } from "./Tour";
import { FONT } from "./fonts";
import { useTheme } from "./theme";
import { Meta, Sheet, TextField } from "./ui";

export type SelectOption = { id: string; label: string; meta?: string | null };

export function SearchSelect({ label, value, options, onChange, anyLabel, placeholder = "Type to search" }: {
  label: string;
  /** The chosen id, or "" for any. */
  value: string;
  options: SelectOption[];
  onChange: (id: string) => void;
  /** What "" means, e.g. "Any account". */
  anyLabel: string;
  placeholder?: string;
}) {
  const { colors } = useTheme();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const chosen = options.find((o) => o.id === value);
  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return needle ? options.filter((o) => o.label.toLowerCase().includes(needle) || (o.meta || "").toLowerCase().includes(needle)) : options;
  }, [options, q]);

  const close = () => {
    setOpen(false);
    setQ("");
  };
  const row = (id: string, text: string, meta?: string | null) => (
    <Pressable
      key={id || "any"}
      accessibilityRole="radio"
      accessibilityState={{ checked: value === id }}
      onPress={() => {
        onChange(id);
        close();
      }}
      style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", minHeight: 52, paddingHorizontal: 4, borderRadius: 8, backgroundColor: pressed ? colors["surface-2"] : "transparent" })}
    >
      <View style={{ flex: 1 }}>
        <Text style={{ color: colors.text, fontFamily: value === id ? FONT.bold : FONT.strong, fontSize: 15 }}>{text}</Text>
        {meta ? <Meta>{meta}</Meta> : null}
      </View>
      {value === id ? <Check size={20} color={colors.text} /> : null}
    </Pressable>
  );

  return (
    <TourTarget id={`field:${label}`} style={{ marginBottom: 14 }}>
      <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 13, marginBottom: 6 }}>{label}</Text>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={`${label}: ${chosen?.label || anyLabel}. Tap to choose.`}
        onPress={() => setOpen(true)}
        style={{ flexDirection: "row", alignItems: "center", minHeight: 52, paddingHorizontal: 14, borderWidth: 1, borderColor: colors.border, borderRadius: 16, backgroundColor: colors.surface }}
      >
        <Text style={{ flex: 1, color: chosen ? colors.text : colors["text-secondary"], fontFamily: FONT.body, fontSize: 15 }} numberOfLines={1}>{chosen?.label || anyLabel}</Text>
        <ChevronDown size={20} color={colors["text-secondary"]} />
      </Pressable>
      <Sheet open={open} title={label} onClose={close}>
        <TextField label="Search" value={q} onChangeText={setQ} placeholder={placeholder} autoCapitalize="none" autoFocus />
        {!q.trim() ? row("", anyLabel) : null}
        {shown.map((o) => row(o.id, o.label, o.meta))}
        {!shown.length ? <Meta>Nothing matches.</Meta> : null}
      </Sheet>
    </TourTarget>
  );
}
