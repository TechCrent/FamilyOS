/** A message FamilyAI prepared, on its way to its conversation's box. Kept in this tab only, never in the address. */
const key = (conversation: string) => `fos:draft:${conversation}`;
export const DRAFT_EVENT = "fos:draft";

export function keepDraft(conversation: string, text: string) {
  try {
    sessionStorage.setItem(key(conversation), text);
  } catch {
    return; // storage is off: the conversation still opens, without the text
  }
  window.dispatchEvent(new Event(DRAFT_EVENT));
}

/** Once: it is gone after it has been put in the box. */
export function takeDraft(conversation: string): string {
  try {
    const text = sessionStorage.getItem(key(conversation)) || "";
    sessionStorage.removeItem(key(conversation));
    return text;
  } catch {
    return "";
  }
}
