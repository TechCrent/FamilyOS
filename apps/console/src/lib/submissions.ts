/**
 * Money sent "to be recorded", and the answers to it. The console may send for a family place when it can't record
 * there itself, and answers sent money only when no family member can. It never sets up a book. Buttons come from the server's
 * `can`. Amounts stay hidden until "Show amounts"; a hidden amount shows no sign and no colour.
 */
import { amountText, hideAmount, toned, type Tone } from "./moneyPages.ts";

export type Submission = {
  id: string; status: "waiting" | "recorded" | "declined" | "withdrawn"; status_label: string; direction: "in" | "out"; amount: string | null; currency: string;
  date: string; description: string; place: { kind: string; id: string | null; name: string }; reason?: string | null; sender?: string; role?: "sender" | "answerer";
  book?: { id: string; name: string; currency: string }; accounts?: { id: string; name: string; currency: string; waiting_for?: string | null }[];
  categories?: { id: string; name: string }[]; category_id?: string | null; can?: { withdraw?: boolean; confirm?: boolean; decline?: boolean };
};
export type SendPlace = { kind: string; id: string; name?: string; has_book: boolean; can_set_up?: boolean };

/** Recorded money in is green, recorded money out is red; waiting, refused and taken back money has no colour. */
export function sentTone(s: Pick<Submission, "status" | "direction">): Tone {
  return s.status !== "recorded" ? "move" : s.direction === "in" ? "in" : "out";
}
export function sentAmount(s: Pick<Submission, "status" | "direction" | "amount" | "currency">, shown: boolean): string {
  if (s.amount === null || s.amount === undefined) return "Hidden";
  return shown ? toned(s.amount, s.currency, sentTone(s)) : hideAmount(amountText(s.amount, s.currency));
}
export const canTakeBack = (s: Pick<Submission, "can">): boolean => s.can?.withdraw === true;
export const forPlace = (list: Submission[], kind: string, id: string): Submission[] => list.filter((s) => s.place.kind === kind && s.place.id === id);

/** Send only where the place has a book and the console can't record in it directly. Setting up a book is never offered. */
export function canOfferSend(place: Pick<SendPlace, "has_book"> | undefined, recordsDirectly: boolean): boolean {
  return Boolean(place?.has_book) && !recordsDirectly;
}

export function sendProblem(v: { amount: string; date: string; description: string }): string | null {
  if (!(Number(v.amount) > 0)) return "Enter an amount above zero.";
  if (!v.date) return "Choose the date.";
  return v.description.trim() ? null : "Say what it was for.";
}
export function sendBody(kind: string, id: string, v: { direction: string; amount: string; date: string; description: string }) {
  return { target_type: kind, target_id: id, direction: v.direction === "out" ? "out" : "in", amount: v.amount, date: v.date, description: v.description.trim() };
}

/** The id when there is only one choice (so it is preselected), else "". */
export function onlyOne(list: { id: string }[] | undefined): string {
  return list?.length === 1 ? list[0].id : "";
}
export function confirmProblem(accountId: string, categoryId: string, hasCategories = true): string | null {
  if (!accountId) return "Choose the account.";
  return categoryId || !hasCategories ? null : "Choose the category.";
}
export const declineProblem = (reason: string): string | null => (reason.trim() ? null : "Say why it is not recorded.");
export const isDuplicate = (err: unknown): boolean => (err as { code?: string } | null)?.code === "possible_duplicate";
