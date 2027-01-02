"use client";

/**
 * Choosing the bank or network of an account (and, for one account, its own charges). Used when an account or a place is
 * added and when an account is edited. Anyone who may edit the account may add a bank or network for its book.
 */
import type { FieldSpec, FormValues } from "@/components/ui/FormDialog";
import { text } from "@/components/ui/FormDialog";
import { draftsFromRates, encodeDrafts, parseDrafts, ratesFromDrafts, ratesProblem, type Movement, type Provider, type ProviderList, type Rates } from "@/lib/charges";
import { loadProviders } from "./banks";
import { send } from "./lib";
import { RatesEditor } from "./ratesEditor";

const NEW = "__new";
const KINDS = [{ value: "mobile", label: "Mobile money" }, { value: "bank", label: "Bank" }];

/** The family's list plus the book's own, or an empty one when it can't be read (the form still works, without a bank). */
export async function providersFor(entityId: string): Promise<ProviderList> {
  try { return await loadProviders(entityId); } catch { return { providers: [], movements: { mobile: [], bank: [] }, can_edit: false }; }
}

export const providerOptions = (list: ProviderList): { value: string; label: string }[] =>
  [...list.providers].sort((a, b) => a.kind.localeCompare(b.kind) || a.name.localeCompare(b.name)).map((p) => ({ value: p.id, label: `${p.name} (${p.kind_label})` }));

const movementsFor = (list: ProviderList, kind: string): Movement[] => (kind === "bank" ? list.movements.bank : list.movements.mobile);
const providerOf = (list: ProviderList, id: string): Provider | undefined => list.providers.find((p) => p.id === id);

/** "Bank or network", with a way to add one that isn't listed. */
export function providerFields(list: ProviderList, now?: string | null, name = "provider_id"): FieldSpec[] {
  return [
    { name, label: "Bank or network", type: "select", defaultValue: now || "", placeholder: "Not chosen",
      options: [...providerOptions(list), { value: NEW, label: "Another one (add it)" }] },
    { name: `${name}_name`, label: "Name of the bank or network", type: "text", required: true, when: (v) => text(v, name) === NEW },
    { name: `${name}_kind`, label: "Kind", type: "select", required: true, defaultValue: "bank", options: KINDS, when: (v) => text(v, name) === NEW },
  ];
}

/** The provider to send: a chosen one, a new one made now, or null for none. */
const KEEP_MS = 2 * 60 * 1000;
/** One just made, kept briefly: if the account's save fails and is tried again, the same one is used and not made twice. */
const made = new Map<string, { id: string; at: number }>();

export async function providerToSend(v: FormValues, entityId: string, name = "provider_id"): Promise<string | null> {
  const chosen = text(v, name);
  if (chosen !== NEW) return chosen || null;
  const kind = text(v, `${name}_kind`) || "bank";
  const key = `${entityId}|${kind}|${text(v, `${name}_name`).toLowerCase()}`;
  const before = made.get(key);
  if (before && Date.now() - before.at < KEEP_MS) return before.id;
  const row = await send<{ id: string }>("/charges/providers/", "POST", { name: text(v, `${name}_name`), kind, entity_id: entityId });
  made.set(key, { id: row.id, at: Date.now() });
  return row.id;
}

/** True when the bank, the kind of charges and the steps are all as the form opened with, so nothing about them needs saving. */
export function chargesUnchanged(v: FormValues, current: { provider_id?: string | null; charge_rates?: Rates | null }, list: ProviderList): boolean {
  const own = Boolean(current.charge_rates && Object.keys(current.charge_rates).length);
  if (text(v, "provider_id") !== (current.provider_id || "")) return false;
  if ((text(v, "charges_mode") || "usual") !== (own ? "own" : "usual")) return false;
  if (!own) return true;
  const base = providerOf(list, current.provider_id || "");
  return String(v.charge_rates || "") === encodeDrafts(draftsFromRates(current.charge_rates, movementsFor(list, base?.kind || "mobile")));
}

/** "Charges for this account": the usual ones, or its own steps. Offered once a bank or network is chosen. */
export function accountRateFields(list: ProviderList, current: { provider_id?: string | null; charge_rates?: Rates | null }): FieldSpec[] {
  const has = (v: FormValues) => Boolean(text(v, "provider_id")) && text(v, "provider_id") !== NEW;
  const kindOf = (v: FormValues) => providerOf(list, text(v, "provider_id"))?.kind || "mobile";
  const own = Boolean(current.charge_rates && Object.keys(current.charge_rates).length);
  const base = providerOf(list, current.provider_id || "");
  return [
    { name: "charges_mode", label: "Charges for this account", type: "select", defaultValue: own ? "own" : "usual", when: has,
      options: [{ value: "usual", label: "Use the usual ones" }, { value: "own", label: "Set its own" }] },
    { name: "charge_rates", label: "Its charges", type: "custom", when: (v) => has(v) && text(v, "charges_mode") === "own",
      defaultValue: encodeDrafts(draftsFromRates(current.charge_rates || base?.rates, movementsFor(list, base?.kind || "mobile"))),
      render: (value, onChange, v) => <RatesEditor value={value} onChange={onChange} movements={movementsFor(list, kindOf(v))} /> },
  ];
}

/** What to PATCH on the account: its provider and its own charges (null: the provider's). Throws a plain sentence for a mistake. */
export async function accountChargeBody(v: FormValues, list: ProviderList, entityId: string): Promise<{ provider_id: string | null; charge_rates: Rates | null }> {
  const provider_id = await providerToSend(v, entityId);
  if (provider_id && !providerOf(list, provider_id)) throw new Error("Choose the bank or network from the list again.");
  if (!provider_id || text(v, "charges_mode") !== "own") return { provider_id, charge_rates: null };
  const moves = movementsFor(list, providerOf(list, provider_id)?.kind || "mobile");
  const drafts = parseDrafts(String(v.charge_rates || ""));
  const problem = ratesProblem(drafts, moves);
  if (problem) throw new Error(problem);
  const keep = new Set(moves.map((m) => m.key));
  const rates = Object.fromEntries(Object.entries(ratesFromDrafts(drafts)).filter(([k]) => keep.has(k)));
  return { provider_id, charge_rates: Object.keys(rates).length ? rates : null };
}
