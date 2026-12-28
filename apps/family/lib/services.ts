/** Services: the apps and providers the family lists, its subscriptions and requests. The server decides who sees and does what. */

export type Listing = {
  id: string; name: string; description: string; category: { id: string; name: string } | null; tags: string[]; website: string;
  scope: string; catalogue_owner: string; catalogue_owner_name?: string; can_edit: boolean; status: string; restrictions?: string;
  platforms?: string[]; provider_type?: string; verification?: string;
  services?: { id: string; name: string; areas_served: string; pricing: string }[];
  verifications?: { level: string; what_was_checked: string; checked_by: string; at: string }[];
};
export type Subscription = {
  id: string; name: string; scope: string; status: string; tier: string; seats: number | null; renewal_on: string | null;
  trial_ends_on: string | null; currency: string; payment_confirmed: boolean; account_owner: string; can_edit: boolean;
};
export type DirRequest = { id: string; request_type: string; requester: string; reason: string; status: string; decision: string | null; effect_note: string };
export type Review = { id: string; author: string; rating: number | null; body: string; basis: string; moderation: string; advantages: string; disadvantages: string };
export type Category = { id: string; kind: string; name: string };

export const REQUEST_TYPES = ["add_application", "review_application", "use_restricted", "add_provider", "verify_provider", "evaluate_subscription"];
export const PROVIDER_TYPES = ["utility", "telecom", "healthcare", "legal", "financial", "education", "contractor", "government", "other"];

/** Days from `now` to a date; negative when it has gone by. Null without a date. */
export function daysUntil(date: string | null | undefined, now: Date = new Date()): number | null {
  if (!date) return null;
  const [y, m, d] = date.split("-").map(Number);
  if (!y || !m || !d) return null;
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  return Math.round((new Date(y, m - 1, d).getTime() - start) / 86_400_000);
}

/** The next date a subscription needs attention: the trial's end or the renewal, whichever is first and not yet past. */
export function nextDate(s: Pick<Subscription, "renewal_on" | "trial_ends_on">, now: Date = new Date()): { label: string; date: string; days: number } | null {
  const options = [
    { label: "Trial ends", date: s.trial_ends_on },
    { label: "Renews", date: s.renewal_on },
  ].flatMap((o) => (o.date && (daysUntil(o.date, now) ?? -1) >= 0 ? [{ label: o.label, date: o.date, days: daysUntil(o.date, now) as number }] : []));
  return options.sort((a, b) => a.days - b.days)[0] || null;
}

/** "today", "tomorrow", "in 12 days". */
export function inDays(days: number): string {
  return days === 0 ? "today" : days === 1 ? "tomorrow" : `in ${days} days`;
}

/** Subscriptions needing attention soonest come first; those with no date last. */
export function sortSubscriptions(rows: Subscription[], now: Date = new Date()): Subscription[] {
  const key = (s: Subscription) => nextDate(s, now)?.days ?? Number.MAX_SAFE_INTEGER;
  return [...rows].sort((a, b) => key(a) - key(b) || a.name.localeCompare(b.name));
}

/** A request still waiting can be withdrawn by the person who made it. */
export const isOpenRequest = (r: Pick<DirRequest, "status">) => r.status === "submitted" || r.status === "under_review";
export const canWithdraw = (r: Pick<DirRequest, "status" | "requester">, me: string | null) => Boolean(me) && r.requester === me && isOpenRequest(r);

/** A star line for a rating: "4 of 5". */
export const ratingWords = (r: number | null) => (r ? `${r} of 5` : "");

/** Only reviews that are visible show on the phone. */
export const shownReviews = (rows: Review[]) => rows.filter((r) => r.moderation === "visible");
