/** Shared shapes and wording for D10 conversations. */

/** A Family Circle person's basic details, on a one-to-one with them. */
export type CircleCard = { name: string; types: string[]; connected_through: string[]; phone: string; email: string };

export type Conversation = {
  id: string;
  title: string;
  circle?: CircleCard | null;
  kind: string;
  status: string;
  unread: number;
  last_message: { author: string | null; body: string; at?: string } | null;
  /** Your own arrangement of the list. */
  pinned?: boolean;
  archived?: boolean;
  muted?: boolean;
  observer?: boolean;
};

/** The last message, with the sender named unless the conversation is already named after them. */
export function lastLine(c: Conversation, nameOf: (u?: string | null) => string, me?: string | null) {
  const last = c.last_message;
  if (!last) return "No messages yet";
  // In a one-to-one, anything not yours is from the person the chat is named after (who may not be in
  // the family list, e.g. a Family Circle person), so their name isn't repeated.
  if (c.kind !== "group" && last.author !== me) return last.body;
  const who = last.author === me ? "You" : last.author ? nameOf(last.author) : "";
  return who && who !== c.title ? `${who}: ${last.body}` : last.body;
}

/** A conversation list time: "14:30" today, "Fri" this week, else "20 Nov". */
export function shortWhen(iso: string | undefined, now = new Date()) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  if (d.toDateString() === now.toDateString()) return d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  const days = (now.getTime() - d.getTime()) / 86_400_000;
  if (days < 6) return d.toLocaleDateString("en-GB", { weekday: "short" });
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}
