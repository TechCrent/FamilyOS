import * as FileSystem from "expo-file-system";
import * as Sharing from "expo-sharing";
import { checkDownload, fileUrl } from "./api";

type Who = { token?: string | null; familyGroupId?: string | null } | null;

/** The family's events as a calendar file, handed to the phone's calendar app. */
export async function shareCalendar(session: Who): Promise<void> {
  const folder = `${FileSystem.cacheDirectory}calendar/${Date.now()}/`;
  await FileSystem.makeDirectoryAsync(folder, { intermediates: true });
  const res = await FileSystem.downloadAsync(await fileUrl("/calendar/export.ics", session?.token, session?.familyGroupId), `${folder}familyos-family.ics`);
  await checkDownload(res.status);
  if (res.status !== 200) throw new Error("The calendar file could not be made.");
  if (!(await Sharing.isAvailableAsync())) throw new Error("This phone can't open files from apps.");
  await Sharing.shareAsync(res.uri, { mimeType: "text/calendar", dialogTitle: "Add family events to your calendar" });
}
