/** FamilyAI's own phone notices: the small decisions, kept apart from the phone so they can be tested. */

/** What a tapped notice carries. `conversation` is the chat an answer belongs to. */
export function conversationOf(data: unknown): string | null {
  const id = (data as { conversation?: unknown } | null | undefined)?.conversation;
  return typeof id === "string" && /^[\w-]{1,64}$/.test(id) ? id : null;
}

/** A notice that FamilyAI itself has a new version. */
export const isUpdate = (data: unknown) => (data as { update?: unknown } | null | undefined)?.update === true;

/** A briefing or a reminder has a page of its own. */
export function pageOf(data: unknown): string | null {
  const d = (data || {}) as { briefing?: unknown; reminder?: unknown };
  if (typeof d.briefing === "string" && /^[\w-]{1,64}$/.test(d.briefing)) return `/briefing?id=${d.briefing}`;
  return typeof d.reminder === "string" ? "/proactive" : null;
}

/** Where a tap goes: the chat, or Home when the notice isn't about one. */
export const chatHref = (conversation: string | null) => (conversation ? `/?chat=${encodeURIComponent(conversation)}` : "/");

/** How long a notice FamilyAI made on the phone itself counts as having told the person already. */
export const TOLD_FOR_MS = 10 * 60 * 1000;

/**
 * Whether a push should show in front of the person. It doesn't when this phone's own "Your answer is ready" notice
 * already showed for the same chat just now: they'd be told twice.
 */
export function showPush(data: unknown, told: ReadonlyMap<string, number>, now: number): boolean {
  const chat = conversationOf(data);
  if (!chat) return true;
  const at = told.get(chat);
  return at === undefined || now - at > TOLD_FOR_MS;
}
