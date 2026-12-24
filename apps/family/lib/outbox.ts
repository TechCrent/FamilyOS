/**
 * Hand-over between a chat and the screens it opens for sending photos and files (and the photo
 * viewer). Picked files are too big for route params, so they wait here for the next screen; what
 * that screen did (sent, or "forward this") waits here for the chat when it comes back into view.
 * Kept in memory only, for the moment between screens.
 */

export type Picked = { uri: string; name: string; type: string; width?: number; height?: number; size?: number };

export type Outgoing = {
  conversationId: string;
  title: string;
  replyToId?: string;
  replyLabel?: string;
  items: Picked[];
};

let outgoing: Outgoing | null = null;
const sentReplies = new Map<string, string | undefined>(); // conversationId -> the reply that went with what was sent
const forwards = new Map<string, string>(); // conversationId -> message to forward

export function handOver(o: Outgoing) {
  outgoing = o;
}

/** The waiting files, once: a second call returns nothing. */
export function takeOutgoing(): Outgoing | null {
  const o = outgoing;
  outgoing = null;
  return o;
}

export function markSent(conversationId: string, replyToId?: string) {
  sentReplies.set(conversationId, replyToId);
}

/** Whether something was sent from a compose screen since the chat last looked, and with which reply. */
export function takeSent(conversationId: string): { replyToId?: string } | null {
  if (!sentReplies.has(conversationId)) return null;
  const replyToId = sentReplies.get(conversationId);
  sentReplies.delete(conversationId);
  return { replyToId };
}

export function askForward(conversationId: string, messageId: string) {
  forwards.set(conversationId, messageId);
}

export function takeForward(conversationId: string): string | null {
  const id = forwards.get(conversationId) || null;
  forwards.delete(conversationId);
  return id;
}
