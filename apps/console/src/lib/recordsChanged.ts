/** FamilyAI changed something: what is on screen may be out of date. */
export const RECORDS_CHANGED = "fos:records-changed";

export function recordsChanged() {
  window.dispatchEvent(new Event(RECORDS_CHANGED));
}
