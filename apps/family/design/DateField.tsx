/**
 * A date: typed as DD/MM/YYYY (the slashes go in by themselves) or picked from a calendar. Years run from 1900 to ten years ahead.
 *
 * `value` and `onChange` use YYYY-MM-DD, what the server expects. While what's typed isn't a
 * whole valid date, onChange gets that text instead, so a form's own `ISO_DATE` check fails
 * and nothing is saved; the field explains what's wrong underneath.
 */
import { useEffect, useRef, useState } from "react";
import { Platform, Pressable, Text, TextInput, View } from "react-native";
import { DateTimePickerAndroid } from "@react-native-community/datetimepicker";
import { CalendarDays } from "lucide-react-native";
import { DatePick } from "./DatePick";
import { TourTarget } from "./Tour";
import { FONT } from "./fonts";
import { useTheme } from "./theme";
import { Meta } from "./ui";
import { FIRST_YEAR, ISO_DATE, checkDate, isoToDisplay, lastYear, maskDate } from "@/lib/dates";
import { toDateParam } from "@/lib/format";

export function DateField({ label, value, onChange, hint, error, min, max, firstYear = FIRST_YEAR }: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  hint?: string;
  /** The form's own message, shown when the field has nothing to say. */
  error?: string | null;
  /** YYYY-MM-DD bounds within 1900 to ten years ahead, e.g. max today for money already spent. */
  min?: string;
  max?: string;
  /** The earliest year allowed: 1900, or PEOPLE_FIRST_YEAR for births and deaths. */
  firstYear?: number;
}) {
  const { colors } = useTheme();
  const [text, setText] = useState(isoToDisplay(value));
  const [touched, setTouched] = useState(false);
  const [focused, setFocused] = useState(false);
  const sent = useRef(value);
  // The form set or reset the value itself (e.g. a fresh sheet): show it.
  useEffect(() => {
    if (value !== sent.current) {
      sent.current = value;
      setText(isoToDisplay(value));
      setTouched(false);
    }
  }, [value]);

  const floor = min && min > `${firstYear}-01-01` ? min : `${firstYear}-01-01`;
  const ceiling = max && max < `${lastYear()}-12-31` ? max : `${lastYear()}-12-31`;
  const check = checkDate(text, { min: floor, max: ceiling, firstYear });
  // Say what's wrong once the date is whole or the person has moved on, not on every key.
  const own = check.error && (touched || text.length >= 10) ? check.error : null;
  const shown = own || error;

  function emit(next: string) {
    setText(next);
    const c = checkDate(next, { min: floor, max: ceiling, firstYear });
    const out = c.iso ?? next;
    sent.current = out;
    onChange(out);
  }

  function openCalendar() {
    const start = ISO_DATE.test(value) ? value : toDateParam(new Date());
    const [y, m, d] = start.split("-").map(Number);
    const [fy, fm, fd] = floor.split("-").map(Number);
    const [cy, cm, cd] = ceiling.split("-").map(Number);
    DateTimePickerAndroid.open({
      value: new Date(y, m - 1, d),
      mode: "date",
      minimumDate: new Date(fy, fm - 1, fd),
      maximumDate: new Date(cy, cm - 1, cd),
      onChange: (event, picked) => {
        if (event.type === "set" && picked) {
          setTouched(true);
          emit(isoToDisplay(toDateParam(picked)));
        }
      },
    });
  }

  return (
    <TourTarget id={`field:${label}`} style={{ marginBottom: 16 }}>
      <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 13, marginBottom: 6 }}>{label}</Text>
      <View
        style={{
          flexDirection: "row",
          alignItems: "center",
          borderWidth: focused ? 2 : 1,
          borderColor: shown ? colors.danger : focused ? colors.focus : colors.border,
          borderRadius: 16,
          minHeight: 52,
          backgroundColor: colors.surface,
          paddingLeft: focused ? 13 : 14,
        }}
      >
        <TextInput
          accessibilityLabel={`${label}, day/month/year`}
          value={text}
          onChangeText={(t) => emit(maskDate(t))}
          placeholder="DD/MM/YYYY"
          keyboardType="number-pad"
          maxLength={10}
          placeholderTextColor={colors["text-muted"]}
          selectionColor={colors.accent}
          cursorColor={colors.text}
          onFocus={() => setFocused(true)}
          onBlur={() => {
            setFocused(false);
            setTouched(true);
          }}
          style={{ flex: 1, minWidth: 0, paddingVertical: 12, fontSize: 15, fontFamily: FONT.body, color: colors.text }}
        />
        {Platform.OS === "android" ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={`Choose ${label.toLowerCase()} on a calendar`}
            onPress={openCalendar}
            hitSlop={6}
            style={{ width: 48, alignSelf: "stretch", alignItems: "center", justifyContent: "center" }}
          >
            <CalendarDays size={20} color={colors["text-secondary"]} strokeWidth={1.75} />
          </Pressable>
        ) : <DatePick label={label} value={value} min={floor} max={ceiling} onPick={(iso) => { setTouched(true); emit(isoToDisplay(iso)); }} />}
      </View>
      {shown ? (
        <Text style={{ color: colors.danger, fontFamily: FONT.body, fontSize: 13, marginTop: 4 }}>{shown}</Text>
      ) : hint ? (
        <Meta style={{ marginTop: 4 }}>{hint}</Meta>
      ) : null}
    </TourTarget>
  );
}
