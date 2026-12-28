import { useEffect, useRef, useState } from "react";
import { checkDate, isoToDisplay, maskDate } from "@/lib/dates";
import { TextField } from "./ui";

/** A date typed as DD/MM/YYYY; the slashes go in by themselves. `value` and `onChange` use YYYY-MM-DD, or what was typed while
 *  it isn't a whole date yet. */
export function DateField({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) {
  const [text, setText] = useState(isoToDisplay(value));
  const sent = useRef(value);
  useEffect(() => {
    if (value === sent.current) return;
    sent.current = value;
    setText(isoToDisplay(value));
  }, [value]);
  return (
    <TextField label={label} value={text} placeholder="DD/MM/YYYY" keyboardType="number-pad" maxLength={10} error={text.length >= 10 ? checkDate(text).error : null}
      onChangeText={(typed) => {
        const next = maskDate(typed);
        setText(next);
        sent.current = checkDate(next).iso ?? next;
        onChange(sent.current);
      }} />
  );
}
