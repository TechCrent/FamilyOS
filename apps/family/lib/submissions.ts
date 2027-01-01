/**
 * "Send to be recorded": someone who may send money for a place, but doesn't record in its book, sends it; whoever keeps
 * the account (or manages the book) records it, or says it isn't to be. The sender never sees the book. The server decides who may
 * do what (`can`); a button shows only when it says so, and a missing key means an older server.
 */

export type PlaceTarget = "business" | "property" | "deal";
export type SubmissionStatus = "waiting" | "recorded" | "declined" | "withdrawn";
export type SubmissionCan = { withdraw?: boolean; confirm?: boolean; decline?: boolean };
export type SubmissionAccount = { id: string; name: string; currency: string; waiting_for?: string | null };
export type Submission = {
  id: string; status: SubmissionStatus; status_label: string; direction: "in" | "out"; amount: string | null; currency: string; date: string; description: string;
  place: { kind: PlaceTarget; id: string | null; name: string }; document_id?: string | null; created_at?: string; decided_at?: string | null; reason?: string;
  role: "sender" | "answerer"; can?: SubmissionCan;
  /** For whoever answers. */
  sender?: string; book?: { id: string; name: string; currency: string }; accounts?: SubmissionAccount[]; categories?: { id: string; name: string }[]; category_id?: string | null;
};
export type SendPlace = { kind: PlaceTarget; id: string; name: string; has_book: boolean; can_set_up: boolean };
export type SubmissionTone = "in" | "out" | "move" | "expected";

export const subCan = (s: Pick<Submission, "can"> | null | undefined, action: keyof SubmissionCan): boolean => Boolean(s?.can?.[action]);

/** The places someone can send money for now: the ones with a book. */
export function sendablePlaces(places: SendPlace[] | null | undefined): SendPlace[] {
  return (places || []).filter((p) => p.has_book);
}
/** The places with no book that this person may make one for. */
export function setUpPlaces(places: SendPlace[] | null | undefined): SendPlace[] {
  return (places || []).filter((p) => !p.has_book && p.can_set_up);
}
/** "Set up its book" for one place: only when the server lists it and says this person may. */
export function mayOfferSetUp(places: SendPlace[] | null | undefined, kind: PlaceTarget, id: string): boolean {
  return setUpPlaces(places).some((p) => p.kind === kind && p.id === id);
}
/** "Send to be recorded" in a place's Money section: it has a book, and this person doesn't record in it themselves. */
export function mayOfferSend(places: SendPlace[] | null | undefined, kind: PlaceTarget, id: string, canRecord: boolean): boolean {
  return !canRecord && sendablePlaces(places).some((p) => p.kind === kind && p.id === id);
}

/** Green with + for money in, red with − for money out once it is recorded; waiting reads as expected (grey, with its sign); refused or taken back, nothing. */
export function submissionTone(s: Pick<Submission, "status" | "direction">): SubmissionTone {
  if (s.status === "recorded") return s.direction;
  if (s.status === "waiting") return "expected";
  return "move";
}
/** "+GHS 40.00" or "−GHS 40.00"; the sign follows the direction while it waits, and goes when it was refused or taken back. */
export function submissionAmount(s: Pick<Submission, "status" | "direction" | "amount" | "currency">): string {
  if (s.amount === null || s.amount === undefined) return "Hidden";
  const n = Number(s.amount);
  const text = `${s.currency} ${Number.isFinite(n) ? n.toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : s.amount}`;
  if (s.status === "declined" || s.status === "withdrawn") return text;
  return `${s.direction === "in" ? "+" : "\u2212"}${text}`;
}
/** What a row calls itself, never its amount. */
export function submissionTitle(s: Pick<Submission, "direction" | "description" | "place">): string {
  return s.description || `${s.direction === "in" ? "Money in" : "Money out"} for ${s.place.name}`;
}
export function submissionMeta(s: Pick<Submission, "direction" | "place" | "date" | "sender" | "reason" | "status">, date: (v: string) => string): string {
  return [s.place.name, s.sender ? `from ${s.sender}` : null, date(s.date), s.status === "declined" && s.reason ? s.reason : null].filter(Boolean).join(" \u00b7 ");
}
/** "What I sent": the newest waiting ones first. */
export function sentOrder(rows: Submission[] | null | undefined): Submission[] {
  const rank = (s: Submission) => (s.status === "waiting" ? 0 : 1);
  return [...(rows || [])].sort((a, b) => rank(a) - rank(b));
}

export type SendForm = { place: string; direction: "in" | "out" | ""; amount: string; date: string; description: string };
const AMOUNT = /^\d+(\.\d{1,2})?$/;
/** A plain-words problem with the send sheet, or null. */
export function sendProblem(f: SendForm): string | null {
  if (!f.place) return "Choose the place.";
  if (!f.direction) return "Say if the money came in or went out.";
  if (!AMOUNT.test(f.amount.trim()) || Number(f.amount) <= 0) return "Write the amount, such as 120 or 120.50.";
  if (!/^\d{4}-\d{2}-\d{2}$/.test(f.date)) return "Write the date.";
  if (!f.description.trim()) return "Say what it was for.";
  return null;
}
/** What is sent. The place is "kind:id"; the currency is the book's, so it is not sent. */
export function sendPayload(f: SendForm): Record<string, unknown> {
  const at = f.place.indexOf(":");
  return { target_type: f.place.slice(0, at), target_id: f.place.slice(at + 1), direction: f.direction, amount: f.amount.trim(), date: f.date, description: f.description.trim() };
}
export const placeValue = (p: Pick<SendPlace, "kind" | "id">): string => `${p.kind}:${p.id}`;

/** Account and category as the confirm sheet opens: chosen for the person when there is only one. */
export function confirmDefaults(s: Pick<Submission, "accounts" | "categories" | "category_id">): { account_id: string; category_id: string } {
  const accounts = s.accounts || [];
  const categories = s.categories || [];
  const category = s.category_id && categories.some((c) => c.id === s.category_id) ? s.category_id : categories.length === 1 ? categories[0].id : "";
  return { account_id: accounts.length === 1 ? accounts[0].id : "", category_id: category };
}
export function confirmProblem(v: { account_id: string; category_id: string }, s: Pick<Submission, "categories">): string | null {
  if (!v.account_id) return "Choose the account.";
  if ((s.categories || []).length && !v.category_id) return "Choose the category.";
  return null;
}
export function confirmPayload(v: { account_id: string; category_id: string }, allowDuplicate: boolean): Record<string, unknown> {
  return { account_id: v.account_id, ...(v.category_id ? { category_id: v.category_id } : {}), ...(allowDuplicate ? { allow_duplicate: true } : {}) };
}
/** The server's answer when the same money looks already recorded. */
export const isDuplicate = (err: unknown): boolean => (err as { code?: string } | null)?.code === "possible_duplicate";
/** A reason is needed to say it isn't to be recorded. */
export const declineProblem = (reason: string): string | null => (reason.trim() ? null : "Say why it isn't to be recorded.");
/** After confirming: the money may wait for the account's keeper. */
export function recordedWords(s: Pick<Submission, "status">, waitingFor?: string | null): string {
  return waitingFor ? `Recorded. It counts once ${waitingFor} confirms it.` : s.status === "recorded" ? "Recorded." : "Done.";
}
/** The rows of my_finance that are sent or waiting, tolerant of an older server that sends neither key. */
export function submissionsOf(mine: { submissions_to_confirm?: Submission[]; submissions_sent?: Submission[] } | null | undefined): { toConfirm: Submission[]; sent: Submission[] } {
  return { toConfirm: mine?.submissions_to_confirm || [], sent: mine?.submissions_sent || [] };
}
