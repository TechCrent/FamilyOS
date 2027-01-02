/**
 * Businesses and properties, private or family: shapes and rules shared by both screens.
 * "Place" is a code word only; people read "business" and "property".
 *
 * The server sends what is allowed (`can`, `request.decisions`); a screen shows a button only when the server would
 * accept it. Every field here is optional, because an older server doesn't send it: then the screen behaves as before.
 */

export type PlaceThing = "business" | "property" | "deal";
/** The word the places endpoints use for the record. */
export const TARGET_TYPE: Record<PlaceThing, string> = { business: "business", property: "property", deal: "deal" };

export type PlaceBrief = {
  id: string; kind: string; status: string; status_label: string; note?: string | null; approval_id?: string | null;
  name?: string; target_type?: string; target_id?: string; goes_ahead_at?: string | null; restorable_until?: string | null;
  by_me?: boolean; can_withdraw?: boolean; can_resubmit?: boolean; decisions?: string[];
};
export type PlaceFrozen = { cause_label: string; caretaker_name?: string | null };
/** What a business or property answer gains (list row and detail). */
export type PlaceFields = {
  ownership_choice?: "private" | "family" | "business" | "" | null;
  owner_name?: string | null;
  mine?: boolean;
  request?: PlaceBrief | null;
  can?: string[];
  frozen?: PlaceFrozen | null;
};
export type PlaceInfo = { key: string; title: string; what: string; when: string; when_not: string; example: string };
export type PlaceOptions = {
  allowed: boolean; why_not?: string | null; blockers?: string[]; adults?: { id: string; name: string }[]; console?: boolean;
  alone?: "now" | "after_7_days" | null; words?: string;
};
export type DeletedRow = { id: string; target_type: string; name: string; deleted_at: string; restorable_until: string };
export type SuccessorRow = { id: string; person_id: string; name: string; position: number; answer: string | null; answer_label: string | null };
export type Successors = { rows: SuccessorRow[]; choices: { person_id: string; name: string }[]; for_all: boolean };
/** `what` is only the kind ("a private property"), never its name. `answer` is "asked", "yes" or "no". */
export type SuccessorAsk = { id: string; owner: string; owner_id: string; what: string; position: number; answer: string; answer_label: string };
export type Handover = {
  id: string; target_type: string; name: string; label: string; cause: string; cause_label: string; status: string; status_label: string;
  from: string; offer_ends_at: string | null; caretaker: boolean; choices: { person_id: string; name: string }[];
  my_choice: string | null; can_accept: boolean; can_choose: boolean;
};

/** The server's list of actions; with none, nothing new is offered. */
export function placeCan(x: Pick<PlaceFields, "can"> | null | undefined, action: string): boolean {
  return Boolean(x?.can?.includes(action));
}

/** "Private" or "Family" for the small label. Business-owned property follows its business; "" (not chosen) shows nothing. */
export function privacyLabel(x: Pick<PlaceFields, "ownership_choice">): "Private" | "Family" | null {
  return x.ownership_choice === "private" ? "Private" : x.ownership_choice === "family" ? "Family" : null;
}

/** Who owns it, in a line. */
export function ownerLine(x: Pick<PlaceFields, "owner_name" | "mine" | "ownership_choice">): string | null {
  if (x.mine) return "Yours";
  if (x.owner_name) return `Owner: ${x.owner_name}`;
  return null;
}

/** One line for the label, owner and what waits, for a list row. */
export function placeMeta(x: PlaceFields, rest: (string | null | undefined)[] = []): string {
  return [privacyLabel(x), x.mine ? "Yours" : x.owner_name || null, ...rest].filter(Boolean).join(" · ");
}

/** The words for a frozen record (someone died, left or is ill). */
export function frozenWords(f: PlaceFrozen | null | undefined): string | null {
  if (!f) return null;
  return `${f.cause_label}.${f.caretaker_name ? ` ${f.caretaker_name} keeps it going meanwhile.` : " It is on hold until someone is chosen."}`;
}

/** The server may say "return" or "send_back" for sending back; the old review used "needs_information". */
export function reviewWord(decision: string): "approve" | "needs_information" | "reject" | null {
  if (decision === "approve") return "approve";
  if (decision === "reject") return "reject";
  return ["return", "send_back", "needs_information"].includes(decision) ? "needs_information" : null;
}

/** What waits on a record and what this person may do about it. */
export function requestActions(r: PlaceBrief | null | undefined) {
  if (!r) return null;
  const decisions = r.decisions || [];
  return {
    withdraw: Boolean(r.can_withdraw),
    resubmit: Boolean(r.can_resubmit),
    /** Answering goes through the approval, so the screen links to it. */
    // A registration is answered with the page's own buttons.
    answerId: decisions.length && r.approval_id && r.kind !== "register" ? r.approval_id : null,
    decisions,
  };
}

/** The old review decisions kept to those the request allows; no request or no list means the old rule decides. */
export function allowedReview<T extends string>(old: T[], r: PlaceBrief | null | undefined): T[] {
  if (!r?.decisions?.length) return old;
  const words = new Set(r.decisions.map(reviewWord));
  return old.filter((d) => words.has(d as never));
}

/** What the registration form sends. A phone that sends no choice gets today's behaviour, so only a real choice is added. */
export function registerPayload<T extends object>(choice: "private" | "family" | null, base: T, ownerPersonId?: string | null) {
  return { ...base, ...(choice ? { ownership_choice: choice } : {}), ...(ownerPersonId ? { owner_person_id: ownerPersonId } : {}) };
}

/** What the delete sheet shows, from the options answer. */
export function deleteView(o: PlaceOptions | null | undefined) {
  if (!o) return { ready: false as const };
  const blockers = o.blockers || [];
  const adults = o.adults || [];
  const blocked = !o.allowed || blockers.length > 0;
  const pickAdult = !blocked && !o.alone && adults.length > 1;
  return {
    ready: true as const,
    blocked,
    /** Plain sentences: why not, then what must be settled. */
    // The server's why_not already repeats the blockers in one sentence, so they are listed alone.
    problems: blockers.length ? blockers : o.why_not ? [o.why_not] : [],
    words: o.words || "",
    adults,
    pickAdult,
    /** With one adult there is nothing to choose: they are sent along. */
    soleAdult: !blocked && !o.alone && adults.length === 1 ? adults[0].id : null,
    alone: o.alone || null,
  };
}

/** The same for making a family record private again, or private one family: no adult is picked. */
export function changeView(o: PlaceOptions | null | undefined) {
  const v = deleteView(o);
  return v.ready ? { ...v, pickAdult: false, soleAdult: null } : v;
}

/** Days left to restore (never below zero). */
export function daysToRestore(until: string, now = new Date()): number {
  const ms = new Date(until).getTime() - now.getTime();
  return Math.max(0, Math.ceil(ms / 86_400_000));
}

/**
 * Show at most `max` pages in the bar, and put the rest behind one "More" page. `force` adds "More" even with few pages,
 * for a record that has actions to offer there.
 */
export function foldPages<T extends { id: string }, M extends { id: string }>(pages: T[], more: M, max = 4, force = false): { bar: (T | M)[]; rest: T[] } {
  if (pages.length < max && force) return { bar: [...pages, more], rest: [] };
  if (pages.length <= max && !force) return { bar: pages, rest: [] };
  return { bar: [...pages.slice(0, max - 1), more], rest: pages.slice(max - 1) };
}

/** Its money is looked at often, so it keeps a place in the bar: moved up to third when it would fall behind. */
export function moneyInReach<T extends { id: string }>(pages: T[]): T[] {
  const at = pages.findIndex((p) => p.id === "money");
  if (at <= 2) return pages;
  const rest = pages.filter((_, i) => i !== at);
  return [...rest.slice(0, 2), pages[at], ...rest.slice(2)];
}

/** Which page is open: `tab` in the bar, `page` on the screen. A page kept under More opens there, whether a tap, a button or a link asked for it. */
export function openPage<T extends string>(section: T, sub: T | null, bar: { id: T }[], rest: { id: T }[]): { tab: T | undefined; page: T | undefined } {
  const under = (id: T | null) => rest.some((r) => r.id === id);
  if (under(section)) return { tab: "more" as T, page: section };
  const tab = bar.some((s) => s.id === section) ? section : bar[0]?.id;
  return { tab, page: tab === "more" && sub !== null && under(sub) ? sub : tab };
}

export type PlaceActionId = "edit" | "make_family" | "make_private" | "successor" | "moved_out" | "delete";
/** The actions to offer, in order: only those the server lists (a choice made now counts as making it family or private). */
export function placeActionIds(x: Pick<PlaceFields, "can">, has: { edit?: boolean; movedOut?: boolean }): PlaceActionId[] {
  const out: PlaceActionId[] = [];
  if (placeCan(x, "edit") && has.edit) out.push("edit");
  if (placeCan(x, "make_family") || placeCan(x, "choose_family")) out.push("make_family");
  if (placeCan(x, "make_private") || placeCan(x, "choose_private")) out.push("make_private");
  if (placeCan(x, "successor")) out.push("successor");
  if (placeCan(x, "moved_out") && has.movedOut) out.push("moved_out");
  if (placeCan(x, "delete")) out.push("delete");
  return out;
}

/** The decisions an approval offers: the server's `you.decisions` when it sends them, otherwise all of them as before. */
export function offeredDecisions<T extends string>(all: readonly T[], you: { decisions?: string[] }): T[] {
  if (!you.decisions) return [...all];
  const words = new Set(you.decisions.map((d) => (d === "send_back" ? "return" : d)));
  return all.filter((d) => words.has(d));
}

/** "Someone named you": a line for each ask. */
export function successorAskLine(a: Pick<SuccessorAsk, "owner" | "what">): string {
  return `${a.owner || "Someone"} named you to take over ${a.what || "their things"}.`;
}

/** Asks still waiting for my answer. */
export function openAsks<T extends { answer?: string | null }>(rows: T[]): T[] {
  return rows.filter((r) => r.answer !== "yes" && r.answer !== "no");
}

/**
 * Deleting or correcting something in your own private money book: when the server names no approver (or says it is
 * "owner_alone"), nobody else is asked and the change is made at once. An older server still lists approvers, so it asks as before.
 */
export function ownerAlone(p: { private_book?: boolean; approvers?: unknown[]; console_approves?: boolean; owner_alone?: boolean }): boolean {
  if (p.owner_alone !== undefined) return Boolean(p.owner_alone);
  return Boolean(p.private_book) && !(p.approvers?.length) && !p.console_approves;
}

/** "Approve with conditions" shows only when the server lists it; an older server lists nothing, so it stays. */
export function offersConditional(you: { decisions?: string[] }): boolean {
  return you.decisions ? you.decisions.includes("conditional") : true;
}

/** A request that goes ahead by itself (one adult only): the day, and that it can be called off. */
export function goesAheadLine(r: { goes_ahead_at?: string | null } | null | undefined, format: (d: string) => string): string | null {
  return r?.goes_ahead_at ? `Goes ahead on ${format(r.goes_ahead_at)} unless you call it off.` : null;
}

/** An owner adds other people's shares; everyone else adds their own. */
export const claimLabel = (x: Pick<PlaceFields, "mine"> | null) => (x?.mine ? "Add a share or role" : "Add my share or role");
