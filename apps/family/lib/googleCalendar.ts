/** The optional two-way Google Calendar link. Nothing shows until the server has a Google client. */

export type GoogleChoice = { id: string; name: string };
export type GoogleStatus =
  | { available: false }
  | {
      available: true;
      state: "off" | "on" | "needs_reconnect";
      last_synced_at: string | null;
      problem: boolean;
      default_calendar: GoogleChoice | null;
      calendars: GoogleChoice[];
    };
/** What starting a connection gives back: the address to open in the browser, and the secret only this app keeps. */
export type GoogleStart = { url: string; claim: string; expires_in: number };

/** The answer while the person has not finished in Google yet. */
export const PENDING_CODE = "google_pending";

export function syncedWords(last: string | null, relative: (value: string) => string): string {
  return last ? `Synced ${relative(last)}` : "Not synced yet";
}

/** Where new events made in Google go. */
export function destinationWords(choice: GoogleChoice | null): string {
  return choice ? choice.name : "My personal calendar";
}

/** One line for the connected row. */
export function stateWords(status: Extract<GoogleStatus, { available: true }>, relative: (value: string) => string): string {
  if (status.state === "needs_reconnect") return "Needs connecting again";
  if (status.problem) return "Google is busy. Trying again soon.";
  return syncedWords(status.last_synced_at, relative);
}
