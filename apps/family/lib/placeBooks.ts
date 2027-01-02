/**
 * A place's book: "Set up its book" for a business, property or deal that has none, one book shared by several places,
 * and who may open a book. The server says who may set up a book (`can_set_up`); a private place never shows a keeper or approver,
 * and a deal's currency is fixed.
 */

export type SetUpKind = "business" | "property" | "deal";
export type AccountType = "bank" | "cash" | "savings" | "mobile_money" | "other";
export const ACCOUNT_TYPES: { id: AccountType; label: string }[] = [
  { id: "bank", label: "Bank" }, { id: "cash", label: "Cash" }, { id: "savings", label: "Savings" }, { id: "mobile_money", label: "Mobile money" }, { id: "other", label: "Other" },
];

export type SetUpForm = { name: string; currency: string; account_name: string; account_type: AccountType | ""; institution_name: string; keeper_id: string; approver_id: string;
  /** The bank or network chosen from the list, with its name (charges plan). */
  provider_id?: string; provider_name?: string };
export const emptySetUp = (name = "", currency = ""): SetUpForm => ({ name, currency, account_name: "", account_type: "", institution_name: "", keeper_id: "", approver_id: "" });

/** What the sheet asks: a private place has no keeper or approver; a deal's currency is fixed. */
export function setUpFields(kind: SetUpKind, isPrivate: boolean): { keeper: boolean; approver: boolean; currency: boolean } {
  return { keeper: !isPrivate, approver: !isPrivate, currency: kind !== "deal" };
}

/** A plain-words problem with the sheet, or null. */
export function setUpProblem(f: SetUpForm): string | null {
  if (!f.account_name.trim()) return "Name the first account.";
  if (!f.account_type) return "Choose the kind of account.";
  if (f.account_type === "other" && !f.institution_name.trim()) return "Say where the account is kept.";
  if (f.currency && !/^[A-Za-z]{3}$/.test(f.currency.trim())) return "Write the currency as three letters, such as USD.";
  return null;
}

/** What is sent. Left out: empty things, the keeper and approver of a private place, and a deal's currency. */
export function setUpPayload(f: SetUpForm, kind: SetUpKind, isPrivate: boolean): Record<string, unknown> {
  const shows = setUpFields(kind, isPrivate);
  const body: Record<string, unknown> = { account_name: f.account_name.trim(), account_type: f.account_type };
  const optional: [string, string, boolean][] = [
    ["name", f.name, true], ["currency", f.currency.trim().toUpperCase(), shows.currency], ["institution_name", f.institution_name, f.account_type === "other"],
    ["keeper_id", f.keeper_id, shows.keeper], ["approver_id", f.approver_id, shows.approver],
  ];
  for (const [key, value, send] of optional) if (send && value.trim()) body[key] = value.trim();
  if (f.provider_id && (f.account_type === "bank" || f.account_type === "mobile_money")) {
    body.provider_id = f.provider_id;
    if (f.provider_name?.trim()) body.institution_name = f.provider_name.trim();
  }
  return body;
}

/** Who may keep an account or approve: the adults the server lists for a book (`roles` candidates). Without any, the question isn't asked. */
export function peopleToPick(candidates: { id: string; name: string | null }[] | undefined): { id: string; label: string }[] {
  return (candidates || []).map((c) => ({ id: c.id, label: c.name || "A family member" }));
}

/** On the choose-book sheet: how many places already use a book. Nothing when none does, or an older server doesn't say. */
export function usedByWords(n: number | undefined | null): string {
  if (!n || n < 1) return "";
  return `Also used by ${n} ${n === 1 ? "place" : "places"}`;
}
/** What the sheet lists for a book: its name, currency and (when others use it) who. */
export function bookChoiceLabel(b: { name: string; currency: string; used_by_places?: number }): string {
  const used = usedByWords(b.used_by_places);
  return used ? `${b.name} (${b.currency}) \u00b7 ${used}` : `${b.name} (${b.currency})`;
}
/** The query for books-to-use: which place is asking, so a private place is offered only its owner's books. */
export function booksToUseQuery(kind: SetUpKind | null | undefined, id: string | null | undefined): string {
  return kind && id ? `?kind=${encodeURIComponent(kind)}&area_id=${encodeURIComponent(id)}` : "";
}
/** A book that several places use shows only this place's money, and says so. */
export const SHARED_BOOK_LINE = "Only this place's money is shown.";

export type Grant = { id: string; username: string; level: string; name: string; circle?: boolean; granted_by?: string | null };
export type GrantLevel = "view" | "manage";
export const GRANT_LEVELS: { id: GrantLevel; label: string }[] = [{ id: "view", label: "Can look" }, { id: "manage", label: "Can manage" }];
export const levelWords = (level: string): string =>
  ({ view: "Can look", manage: "Can manage", approve: "Approves payments", member: "Linked", summary: "Sees the summary" } as Record<string, string>)[level] || level;
/** Only a book's managers share it, and the server says so (`can_manage`). Someone with no key at all sees nothing. */
export const mayShare = (data: { can_manage?: boolean } | null | undefined): boolean => Boolean(data?.can_manage);
/** Who may be picked: not someone who already has access, and only the family (a username is needed). */
export function shareChoices(members: { username?: string | null; display_name: string; is_deceased?: boolean }[] | undefined, grants: Grant[], me: string | null): { id: string; label: string }[] {
  const have = new Set(grants.map((g) => g.username));
  return (members || []).filter((m) => m.username && !m.is_deceased && m.username !== me && !have.has(m.username)).map((m) => ({ id: m.username as string, label: m.display_name }));
}
export function sharePayload(username: string, level: GrantLevel): Record<string, string> {
  return { username, level };
}
