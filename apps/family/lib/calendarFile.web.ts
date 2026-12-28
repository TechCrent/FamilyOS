import { download, saveToPhone } from "./fileSave.web";

type Who = { token?: string | null; familyGroupId?: string | null } | null;

/** The family's events as a calendar file. Opening it from Downloads adds them to the calendar. */
export async function shareCalendar(session: Who): Promise<void> {
  await saveToPhone(await download("/calendar/export.ics", session), "familyos-family.ics", "text/calendar");
}
