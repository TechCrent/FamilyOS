import { useEffect, useState } from "react";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { Meta, SectionHead, ToggleRow, useToast } from "./ui";

/** Whether your birthday (day and month only) is on the family's Birthdays calendar. Yours to switch. */
export function BirthdayToggle() {
  const { call } = useSession();
  const toast = useToast();
  const state = useApi<{ on: boolean; has_birthday: boolean }>("/families/me/birthday/");
  const [on, setOn] = useState(true);
  useEffect(() => {
    if (state.data) setOn(state.data.on);
  }, [state.data]);
  if (!state.data?.has_birthday) return null;

  async function change(next: boolean) {
    setOn(next);
    try {
      await call("/families/me/birthday/", { method: "PATCH", body: JSON.stringify({ on: next }) });
    } catch (err) {
      setOn(!next);
      toast(errorText(err));
    }
  }

  return (
    <>
      <SectionHead title="Birthdays" />
      <ToggleRow label="Show my birthday on the Birthdays calendar" value={on} onChange={(v) => void change(v)} />
      <Meta style={{ marginTop: 6 }}>{on ? "Family see the day and month, never the year." : "Your birthday is not on the calendar."}</Meta>
    </>
  );
}
