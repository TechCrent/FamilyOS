"use client";

/**
 * Investments in the console: a tab in
 * each book's workspace, an overview across every book the console may see, and one panel
 * per investment with everything, its history, and recording. The console fills in family
 * investments for members; each change is labelled and the member is asked to confirm it.
 */

import { askChange } from "./changes";
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { RecordDocuments } from "@/components/RecordDocuments";
import { API_BASE, authFetch } from "@/lib/api";
import { HOME_CURRENCY } from "@/lib/choices";
import { askForm } from "@/components/ui/ask";
import { ActionMenu, type MenuAction } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { list, text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { Status } from "@/components/ui/Status";
import { Pager } from "@/components/ui/Pager";
import { formatDate, formatDateTime } from "@/lib/format";
import { asPage, withPage, type Page } from "@/lib/paging";
import { Eye, EyeOff } from "lucide-react";
import { amountsAreShown, useAmountsShown } from "@/lib/amountsShown";
import { hideAmount } from "@/lib/moneyPages";
import { ctx, fmt as rawFmt, send, today, type Act } from "./lib";
import { useOpenRecord } from "@/components/ui/ListDetail";
import { useCrumb } from "@/components/ui/Crumbs";
import { CRUMB_LEVEL } from "@/lib/crumbs";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { Chart } from "@/components/charts/Chart";
import { InvestorParts, readParts } from "./InvestorParts";
import { BILL_TERMS, partsPayload, partsProblem, addDays, addMonths, daysBetween, billFigures, bondFigures, workingLine } from "./investmentFigures";

// Every amount on this page follows the one eye: stars while hidden, and no + or colour that would give one away.
// Each component below that draws amounts calls `useAmountsShown()` so it draws again when the eye is pressed.
const fmt = (amount: string | number | null | undefined, currency = "") => {
  const words = rawFmt(amount, currency);
  return amountsAreShown() || words === "-" ? words : hideAmount(words);
};
const sign = (s: string) => (amountsAreShown() ? s : "");

type Due = { date: string; what: "maturity" | "payout" | "lock_in"; amount: string | null };
export type InvRow = {
  id: string; reference: string; name: string; kind: string; kind_label: string; platform: string; book: string; book_id: string;
  shared_book: boolean; currency: string; amount_invested: string | null; capital: string | null; worth: string | null;
  return_kind: string; return_value: string | null; return_label: string; invested_on: string; status: string; status_label: string;
  next: Due | null; late: number | null; confirmation: "confirmed" | "unconfirmed" | "disputed"; risk: string;
  return_heading?: string; progress?: Progress | null; rollover_text?: string;
};
type Progress = {
  state: "not_started" | "running" | "today" | "matured" | "closed"; day: number; total: number; days_left: number; days_over: number;
  percent: number; words: string; left: string; maturity_on: string; earned_so_far: string | null; maturity_amount: string | null;
  next_interest: { date: string; amount: string | null } | null;
};
type Rollover = { kind: string; for: string; times: number | null; until: string | null; text: string;
  estimate: { ends_on: string; final_amount: string; interest_taken: string; note: string } | null };
type Activity = {
  id: string; kind: string; label: string; date: string; amount: string | null; account: string | null; gain: string | null; asset: string;
  quantity: string | null; price: string | null; tx_hash: string; note: string; reversed: boolean; rolled_into: string | null; by: string | null;
};
type InvDetail = InvRow & {
  kind_other: string; external_reference: string; paid_from: string | null; paid_from_outside: boolean; access: string; access_label: string;
  maturity_on: string | null; first_payout_on: string | null; payout_frequency: string; payout_amount: string | null; lock_in_until: string | null;
  expected_total: string | null; document_ids: string[]; notes: string | null; network: string; address: string; address_full: string | null;
  keys_kept: string | null; value: string | null; value_on: string | null; value_source: string; status_reason: string; recorded_by: string | null;
  recorded_by_console: boolean; confirmation_label: string; dispute_reason: string;
  investors: { person_id: string; name: string; amount: string | null; share: string | null; percent?: string | null; part?: string | null; profit_part?: string | null; back_part?: string | null }[];
  parts_by?: "amount" | "share" | "equal";
  standing: { received: string; money_back: string; realised: string; expected_so_far: string | null; unrealised: string | null; late: Due[] } | null;
  holdings: { asset: string; quantity: string; cost: string }[];
  activity: Activity[];
  can: { manage: boolean; approve: boolean; confirm: boolean; record: boolean };
  start_on?: string | null; term_days?: number | null; face_value?: string | null;
  figures?: { interest_start: string; term_days: number | null; coupon?: string | null; last_payment?: string | null; payments?: number; total_interest: string | null; maturity_amount: string | null; total_back?: string; gain?: string } | null;
  rollover?: Rollover; chain?: { id: string; name: string; invested_on: string; maturity_on: string | null; status_label: string; current: boolean; amount: string | null }[];
  rate_check?: { question: string; rate: string; maturity_amount: string; interest: string; now: string | null; fix: Record<string, string> } | null;
};
type HistoryRow = { at: string; by: string | null; label: string; summary: string | null };
type Book = { id: string; name: string; primary_currency: string; accounts?: { id: string; name: string; currency: string }[] };
type Analysis = {
  currencies: string[]; mixed_currencies: boolean;
  performance: { money_in: string; money_back: string; realised: string; unrealised: string; worth: string; gained: string; return_per_year: string | null };
  spread: Record<"kind" | "platform" | "investor" | "book", { label: string; value: string }[]>;
  by_month: { month: string; expected: string; actual: string }[];
  by_currency?: Record<string, { performance: Analysis["performance"]; spread: Analysis["spread"]; by_month: Analysis["by_month"] }>;
  upcoming: (Due & { investment_id: string; name: string; book: string; currency: string })[];
  late: (Due & { investment_id: string; name: string; book: string; currency: string })[];
};

export const KINDS = [
  ["tbill", "Treasury bill"], ["bond", "Bond"], ["fixed_deposit", "Fixed deposit"], ["digital_asset", "Digital asset"], ["business_stake", "Business stake"],
  ["shares", "Shares and funds"], ["real_estate", "Real estate"], ["other", "Other"],
] as const;
const RETURNS = [["not_agreed", "Not agreed"], ["percent_year", "Percentage a year"], ["percent_total", "Percentage over the term"],
  ["amount", "Expected amount of profit"], ["profit_share", "Share of profits"]] as const;
const ACCESS = [["not_agreed", "Not agreed"], ["maturity", "On a maturity date"], ["payouts", "On payout dates"], ["lock_in", "Any time after a lock-in date"],
  ["on_request", "On request"]] as const;
const FREQUENCIES = [["", "Choose"], ["once", "Once"], ["monthly", "Monthly"], ["quarterly", "Quarterly"], ["half_yearly", "Half-yearly"], ["yearly", "Yearly"]] as const;
const BOND_FREQUENCIES = FREQUENCIES.filter(([v]) => v && v !== "once");
const TERMS = [...BILL_TERMS.map((t) => [String(t), `${t} days`] as const), ["other", "Another number of days"]] as const;
const TERM_YEARS = [["", "Or choose a term in years"], ...[2, 3, 5, 7, 10, 15, 20].map((y) => [String(y), `${y} years`] as const)] as const;
const ROLLS = [["none", "Not rolled over"], ["principal", "Roll over the principal only"], ["principal_interest", "Roll over principal and interest"]] as const;
const ROLL_FOR = [["times", "A number of times"], ["until", "Until a date"], ["open", "Until told otherwise"]] as const;
const RISKS = [["", "Not set"], ["low", "Low"], ["medium", "Medium"], ["high", "High"]] as const;
const opts = (rows: readonly (readonly [string, string])[]) => rows.map(([value, label]) => ({ value, label }));
const DUE_WORDS: Record<Due["what"], string> = { maturity: "Matures", payout: "Payout due", lock_in: "Lock-in ends" };

const table = { width: "100%", borderCollapse: "collapse" as const, fontSize: 14 };
const num = { textAlign: "right" as const, whiteSpace: "nowrap" as const };

/** "2026-06" for six months before (or after) this month. */
function monthsFromNow(n: number) {
  const d = new Date();
  d.setDate(1);
  d.setMonth(d.getMonth() + n);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

function dueText(d: Due | null, currency: string) {
  if (!d) return "No date set";
  return `${DUE_WORDS[d.what]} ${formatDate(d.date)}${d.amount ? ` · about ${fmt(d.amount, currency)}` : ""}`;
}

function confirmationStatus(r: InvRow) {
  if (r.confirmation === "unconfirmed") return <Status tone="warning">Not yet confirmed</Status>;
  if (r.confirmation === "disputed") return <Status tone="danger">Disputed</Status>;
  return null;
}

/** The fields that describe an investment, for adding one (with `book`, which adds the money-in fields) or completing what's missing. */
const TIMED_KINDS = ["tbill", "bond", "fixed_deposit"];
const kindOf = (v: FormValues) => String(v.kind || "");
const timedNow = (v: FormValues) => TIMED_KINDS.includes(kindOf(v));
const bondNow = (v: FormValues) => kindOf(v) === "bond";
const depositNow = (v: FormValues) => kindOf(v) === "fixed_deposit";
/** How often a deposit pays its interest: empty means all of it at maturity. */
const depositFreq = (v: FormValues) => String(v.payout_frequency_deposit || "");
/** Interest paid as it goes (a bond, or a deposit that says so), worked out like a bond's. */
const paysNow = (v: FormValues) => bondNow(v) || (depositNow(v) && depositFreq(v) !== "");
/** A bill, or a deposit whose interest comes all together at maturity. */
const billNow = (v: FormValues) => kindOf(v) === "tbill" || (depositNow(v) && !depositFreq(v));
/** Bills and deposits are told by a term in days; a bond by years or its maturity date. */
const termNow = (v: FormValues) => timedNow(v) && !bondNow(v);
const DEPOSIT_PAYS: readonly (readonly [string, string])[] = [["", "At maturity"], ...BOND_FREQUENCIES];
const numOf = (x: unknown) => Number(String(x ?? "").replace(/,/g, ""));
const termChoice = (days?: number | null) => (days ? (BILL_TERMS.some((t) => t === days) ? String(days) : "other") : "182");
/** The length a saved bill or deposit really has: its term, or the days from its start to its maturity (older records have no term saved). */
const termOf = (d?: InvDetail): number | null =>
  d ? d.term_days || d.figures?.term_days || (d.maturity_on && d.maturity_on > (d.start_on || d.invested_on) ? daysBetween(d.start_on || d.invested_on, d.maturity_on) : null) : null;

/** What the form says so far for a bill, bond or deposit, worked out the same way as the server does it. */
export function timedWorking(v: FormValues, cur: string, bought: string | undefined) {
  const begins = String(v.start_on || "") || String(v.invested_on || bought || "");
  if (!begins) return null;
  const termDays = v.term === "other" ? numOf(v.term_other) : numOf(v.term);
  const years = numOf(v.term_years);
  const maturity = String(v.maturity_on || "") || (bondNow(v) ? (years ? addMonths(begins, years * 12) : "") : termDays > 0 ? addDays(begins, termDays) : "");
  const show = (n: number | string) => rawFmt(n, cur);
  const rate = numOf(v.return_value);
  if (!maturity || !String(v.return_value || "")) return { maturity, lines: [] as string[] };
  if (paysNow(v)) {
    const face = bondNow(v) ? numOf(v.face_value) || numOf(v.price_paid) : numOf(v.amount);
    const f = bondFigures(face, bondNow(v) && String(v.price_paid || "") ? numOf(v.price_paid) : null, rate, String(v.payout_frequency ?? "half_yearly"), begins,
      String(v.first_payout_on || "") || null, maturity);
    if (!f) return { maturity, lines: [] };
    return { maturity, lines: [
      f.coupon !== null ? `Each interest payment ${show(f.coupon)}, ${f.payments} payments${f.lastPayment !== null && f.lastPayment !== f.coupon ? `, the last ${show(f.lastPayment)}` : ""}` : "Interest is paid at maturity",
      `Interest in total ${show(f.totalInterest)}`, `Back at maturity ${show(f.maturityAmount)}`, `Total back ${show(f.totalBack)}`,
      `${f.gain >= 0 ? "Gain" : "Loss"} over the ${bondNow(v) ? "price paid" : "amount put in"} ${show(Math.abs(f.gain))}`,
    ] };
  }
  const f = billFigures(numOf(v.amount), rate, begins, maturity);
  if (!f) return { maturity, lines: [] };
  const total = String(v.expected_total || "") ? numOf(v.expected_total) : f.maturityAmount;
  return { maturity, lines: [`Maturity amount ${show(total)}, of which interest ${show(total - numOf(v.amount))}`, workingLine(rate, f.days, f.interest, show)] };
}

function detailFields(cur: string, platforms: string[], d?: InvDetail, book?: Book): FieldSpec[] {
  const adding = Boolean(book);
  const bought = d?.invested_on;
  return [
    { name: "name", label: "Name", type: "text", required: true, defaultValue: d?.name, placeholder: "For example, 182-day T-bill Dec 2026" },
    { name: "kind", label: "Kind", type: "select", required: true, defaultValue: d?.kind || "tbill", options: opts(KINDS) },
    { name: "kind_other", label: "What it is (for Other)", type: "text", defaultValue: d?.kind_other, when: (v) => kindOf(v) === "other" },
    { name: "platform", label: "Where the money went", type: "text", required: true, defaultValue: d?.platform,
      help: "The bank, platform, business or person.", suggestions: platforms.map((p) => ({ value: p, label: p })) },
    { name: "external_reference", label: "Reference", type: "text", defaultValue: d?.external_reference, help: "Certificate, account, order or agreement number." },
    { name: "investors", label: "Who invested", type: "people", valueKey: "person_id", defaultValue: d?.investors.map((i) => i.person_id) },
    { name: "parts", label: "Their parts", type: "custom", when: (v) => list(v, "investors").length > 1,
      defaultValue: partsDefault(d),
      render: (value, set, v) => <InvestorParts value={value} onChange={set} ids={list(v, "investors")} currency={cur}
        principal={numOf(d?.amount_invested) || numOf(v.face_value) || numOf(v.amount) || numOf(v.amount_other) || 0} /> },
    ...(adding ? [
      { name: "face_value", label: "Face value", type: "money", currency: cur, min: 0, step: 0.01, required: true, when: bondNow, help: "What the bond pays back at maturity." },
      { name: "price_paid", label: "Price paid, if not the face value", type: "money", currency: cur, min: 0, step: 0.01, when: bondNow },
      { name: "amount", label: "Principal amount", type: "money", currency: cur, required: true, min: 0, step: 0.01, when: termNow },
      { name: "amount_other", label: "Amount invested", type: "money", currency: cur, required: true, min: 0, step: 0.01, when: (v) => !timedNow(v) },
      { name: "invested_on", label: "Purchase date (when the money left)", type: "date", required: true, defaultValue: today(), max: today() },
      { name: "paid_from_id", label: "Paid from", type: "select", placeholder: "Outside the books", options: (book!.accounts || []).map((a) => ({ value: a.id, label: `${a.name} (${a.currency})` })) },
      { name: "asset", label: "Coin or unit bought (digital assets, shares)", type: "text", placeholder: "BTC", when: (v) => !timedNow(v) },
      { name: "quantity", label: "Quantity bought", type: "number", min: 0, step: 0.00000001, when: (v) => !timedNow(v) },
    ] as FieldSpec[] : []),
    // Treasury bills, bonds and deposits.
    { name: "start_on", label: "Start date (optional)", type: "date", defaultValue: d?.start_on ?? undefined, when: timedNow,
      help: "Interest runs from here. Leave empty when it starts on the purchase date." },
    { name: "term", label: "Term", type: "select", defaultValue: termChoice(termOf(d)), options: opts(TERMS), when: termNow },
    { name: "term_other", label: "Number of days", type: "number", min: 1, step: 1, defaultValue: termOf(d) && termChoice(termOf(d)) === "other" ? termOf(d) ?? undefined : undefined,
      when: (v) => termNow(v) && v.term === "other" },
    { name: "return_value", label: "Interest rate (% a year)", type: "number", min: 0, step: 0.0001, defaultValue: d?.return_value ?? undefined, when: timedNow,
      help: d && d.return_kind !== "percent_year" && d.return_kind !== "not_agreed" ? "This was saved as a different kind of return: open the question above the figures to read it as a yearly rate." : undefined },
    { name: "payout_frequency_deposit", label: "Interest is paid", type: "select", options: opts(DEPOSIT_PAYS), when: depositNow,
      defaultValue: d && d.kind === "fixed_deposit" && d.payout_frequency && d.payout_frequency !== "once" ? d.payout_frequency : "" },
    { name: "payout_frequency_bond", label: "Interest is paid", type: "select", defaultValue: d ? d.payout_frequency === "once" ? "" : d.payout_frequency : "half_yearly",
      options: opts([["", "At maturity"], ...BOND_FREQUENCIES]), when: bondNow },
    { name: "term_years", label: "Term in years", type: "select", defaultValue: "", options: opts(TERM_YEARS), when: adding ? bondNow : () => false },
    { name: "maturity_on", label: "Maturity date", type: "date", defaultValue: d?.maturity_on ?? undefined, when: timedNow,
      help: "Worked out from the start date and term when left empty. Change it if the paper says otherwise." },
    { name: "first_payout_on_bond", label: "First interest date", type: "date", defaultValue: d?.first_payout_on ?? undefined, when: paysNow, help: "Worked out when left empty." },
    { name: "expected_total_bill", label: "Maturity amount", type: "money", currency: cur, min: 0, step: 0.01, defaultValue: d?.expected_total ?? undefined, when: billNow,
      help: "Worked out from the rate. Change it only to match what the bank's paper says." },
    { name: "working", label: "Worked out", type: "custom", when: timedNow, render: (_value, _set, v) => {
      const w = timedWorking({ ...v, amount: v.amount || d?.amount_invested || "", face_value: v.face_value || d?.face_value || d?.amount_invested || "", price_paid: v.price_paid ?? (d && d.kind === "bond" ? d.amount_invested : ""), expected_total: v.expected_total_bill, first_payout_on: v.first_payout_on_bond, payout_frequency: bondNow(v) ? v.payout_frequency_bond : depositFreq(v) }, cur, bought);
      if (!w) return null;
      return (
        <div className="notice" role="status" aria-live="polite">
          {w.maturity ? <p><strong>Matures {formatDate(w.maturity)}</strong></p> : <p className="muted">Choose the term or give the maturity date.</p>}
          {w.lines.map((l) => <p key={l} className="small">{l}</p>)}
        </div>
      );
    } },
    { name: "rollover_kind", label: "At maturity", type: "select", defaultValue: d?.rollover?.kind || "none", options: opts(ROLLS), when: timedNow },
    { name: "rollover_for", label: "Roll over for", type: "select", defaultValue: d?.rollover?.for || "times", options: opts(ROLL_FOR),
      when: (v) => timedNow(v) && v.rollover_kind !== "none" },
    { name: "rollover_times", label: "How many times", type: "number", min: 1, max: 60, step: 1, defaultValue: d?.rollover?.times ?? 1,
      when: (v) => timedNow(v) && v.rollover_kind !== "none" && v.rollover_for === "times" },
    { name: "rollover_until", label: "Until", type: "date", defaultValue: d?.rollover?.until ?? undefined,
      when: (v) => timedNow(v) && v.rollover_kind !== "none" && v.rollover_for === "until",
      help: "The books don't change by themselves at maturity: you're reminded, and it takes one step to record." },
    // Everything else keeps its form.
    { name: "return_kind", label: "Expected return", type: "select", defaultValue: d?.return_kind || "not_agreed", options: opts(RETURNS), when: (v) => !timedNow(v) },
    { name: "return_value_other", label: "Rate, percentage or amount", type: "number", min: 0, step: 0.0001, defaultValue: d?.return_value ?? undefined, when: (v) => !timedNow(v),
      help: "A percentage for the rates and shares; an amount for expected profit." },
    { name: "access", label: "When the money can be taken", type: "select", defaultValue: d?.access || "not_agreed", options: opts(ACCESS), when: (v) => !timedNow(v) },
    { name: "maturity_on_other", label: "Maturity date", type: "date", defaultValue: d?.maturity_on ?? undefined, when: (v) => !timedNow(v) },
    { name: "first_payout_on", label: "First payout date", type: "date", defaultValue: d?.first_payout_on ?? undefined, when: (v) => !timedNow(v) },
    { name: "payout_frequency", label: "Payouts", type: "select", defaultValue: d?.payout_frequency || "", options: opts(FREQUENCIES), when: (v) => !timedNow(v) },
    { name: "payout_amount", label: "Each payout, about", type: "money", currency: cur, min: 0, step: 0.01, defaultValue: d?.payout_amount ?? undefined, when: (v) => !timedNow(v) },
    { name: "lock_in_until", label: "Locked in until", type: "date", defaultValue: d?.lock_in_until ?? undefined, when: (v) => !timedNow(v) },
    { name: "expected_total", label: "Expected back at the end", type: "money", currency: cur, min: 0, step: 0.01, defaultValue: d?.expected_total ?? undefined, when: (v) => !timedNow(v),
      help: "Worked out from the rate and dates when left empty." },
    { name: "risk", label: "Risk", type: "select", defaultValue: d?.risk || "", options: opts(RISKS) },
    { name: "network", label: "Network (digital assets)", type: "text", defaultValue: d?.network, placeholder: "For example, Bitcoin or Tron", when: (v) => !timedNow(v) },
    { name: "address", label: "Public address (digital assets)", type: "text", defaultValue: d?.address_full ?? undefined, when: (v) => !timedNow(v) },
    { name: "keys_kept", label: "Where the keys are", type: "text", defaultValue: d?.keys_kept ?? undefined, when: (v) => !timedNow(v),
      help: "Only where they're kept, e.g. \"Recovery phrase in Ada's vault\". Never the keys themselves." },
    { name: "notes", label: "Notes", type: "textarea", defaultValue: d?.notes ?? undefined },
  ];
}

/** Saving sends and changes only what the person changed: each field is compared with what the form was opened with. */
export function onlyWhatChanged(body: Record<string, unknown>, before: InvDetail): Record<string, unknown> {
  const was: Record<string, unknown> = { ...before, rollover_kind: before.rollover?.kind ?? "none", rollover_for: before.rollover?.for ?? "",
    rollover_times: before.rollover?.times ?? "", rollover_until: before.rollover?.until ?? "", term_days: termOf(before), address: before.address_full ?? before.address };
  const blank = (x: unknown) => x === null || x === undefined || String(x).trim() === "";
  const same = (a: unknown, b: unknown) => (blank(a) && blank(b)) || String(a) === String(b)
    || (!blank(a) && !blank(b) && /^-?[\d.,]+$/.test(String(a)) && /^-?[\d.,]+$/.test(String(b)) && numOf(a) === numOf(b));
  const out: Record<string, unknown> = {};
  for (const [k, val] of Object.entries(body)) {
    if (k === "investors") { out[k] = val; continue; }
    if (!same(val, was[k])) out[k] = val;
  }
  return out;
}

/** The "their parts" box as the form opens it (blank when the parts are equal, so equal shares stay blank shares). */
function partsDefault(d?: InvDetail): string {
  return d && d.parts_by !== "equal" ? JSON.stringify({ mode: d.parts_by === "amount" ? "amount" : "percent",
    parts: Object.fromEntries(d.investors.map((i) => [i.person_id, (d.parts_by === "amount" ? i.part : i.percent) || ""])) }) : "";
}

/** The form's fields for the server. The expected total goes only when typed or changed, so a new rate can recompute it. */
function detailBody(v: FormValues, before?: InvDetail) {
  const out: Record<string, unknown> = {};
  for (const k of ["name", "kind", "kind_other", "platform", "external_reference", "risk", "notes"]) out[k] = text(v, k);
  const ids = list(v, "investors");
  // Who invested goes only when that part of the form changed: a note-only save never rewrites shares (equal thirds stay blank).
  const sameWho = Boolean(before) && ids.length === before!.investors.length && ids.every((id) => before!.investors.some((i) => i.person_id === id));
  const sameParts = ids.length <= 1 || text(v, "parts") === partsDefault(before);
  if (!(sameWho && sameParts)) out.investors = ids.map((person_id) => ({ person_id }));
  if (ids.length > 1 && !(sameWho && sameParts)) {
    // Several people: their parts go as given (blank clears them, so everyone shares equally); one person needs none.
    const pv = readParts(text(v, "parts"));
    const principal = numOf(before?.amount_invested) || numOf(v.price_paid) || numOf(v.face_value) || numOf(v.amount) || numOf(v.amount_other);
    const values = ids.map((id) => pv.parts[id] ?? "");
    const problem = partsProblem(pv.mode, values, principal);
    if (problem) throw new Error(problem);
    out.investors = partsPayload(ids, pv.mode, values);
  }
  const kind = text(v, "kind");
  if (TIMED_KINDS.includes(kind)) {
    const begins = text(v, "start_on") || before?.invested_on || text(v, "invested_on");
    Object.assign(out, { return_value: text(v, "return_value"), start_on: text(v, "start_on"), maturity_on: text(v, "maturity_on") });
    if (!before) out.return_kind = "percent_year";
    const planKind = text(v, "rollover_kind") || "none";
    const plan = planKind === "none" ? { rollover_kind: "none" } : { rollover_kind: planKind, rollover_for: text(v, "rollover_for"),
      rollover_times: text(v, "rollover_times"), rollover_until: text(v, "rollover_until") };
    if (kind === "bond") {
      const years = numOf(v.term_years);
      if (!out.maturity_on && years && begins) out.maturity_on = addMonths(begins, years * 12);
      Object.assign(out, { payout_frequency: text(v, "payout_frequency_bond"), first_payout_on: text(v, "first_payout_on_bond"), ...plan });
      if (!before) out.face_value = text(v, "face_value");
      else out.face_value = before.face_value ?? "";
    } else if (paysNow(v)) {
      // A deposit that pays its interest as it goes: the same as a bond's, over a term in days.
      const days = v.term === "other" ? text(v, "term_other") : text(v, "term");
      out.term_days = days;
      Object.assign(out, { payout_frequency: depositFreq(v), first_payout_on: text(v, "first_payout_on_bond"), ...plan });
      if (before && out.maturity_on === (before.maturity_on || "") && (Number(days) !== (termOf(before) ?? 0) || out.start_on !== (before.start_on || ""))) out.maturity_on = "";
    } else {
      const days = v.term === "other" ? text(v, "term_other") : text(v, "term");
      out.term_days = days;
      if (!before || before.kind !== kind) out.access = "maturity";
      if (kind === "fixed_deposit") Object.assign(out, { payout_frequency: "", first_payout_on: "" });
      const total = text(v, "expected_total_bill");
      if (total && !(before && before.expected_total !== null && Number(total) === Number(before.expected_total))) out.expected_total = total;
      // A new term or start date moves the maturity, unless the maturity date itself was changed.
      if (before && out.maturity_on === (before.maturity_on || "") && (Number(days) !== (termOf(before) ?? 0) || out.start_on !== (before.start_on || ""))) out.maturity_on = "";
      Object.assign(out, plan);
    }
    return out;
  }
  for (const k of ["return_kind", "access", "first_payout_on", "payout_frequency", "payout_amount", "lock_in_until", "expected_total", "network", "address", "keys_kept"]) out[k] = text(v, k);
  out.return_value = text(v, "return_value_other");
  out.maturity_on = text(v, "maturity_on_other");
  const total = text(v, "expected_total");
  if (!total || (before && before.expected_total !== null && Number(total) === Number(before.expected_total))) delete out.expected_total;
  return out;
}

function usePlatforms() {
  const [platforms, setPlatforms] = useState<string[]>([]);
  useEffect(() => {
    void send<string[]>("/investments/platforms/", "GET").then(setPlatforms).catch(() => setPlatforms([]));
  }, []);
  return platforms;
}

/** A bar from start to maturity with the words that say what it means. Solid colours, and a text version for screen readers. */
function ProgressBar({ p, slim }: { p: Progress; slim?: boolean }) {
  const fill = p.state === "matured" ? "var(--warning, #B26A00)" : p.state === "closed" ? "var(--text-secondary)" : "var(--series-1)";
  return (
    <div role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={p.percent} aria-label={`${p.words}. ${p.left}`}
      style={{ height: slim ? 6 : 10, borderRadius: 5, background: "var(--line)", overflow: "hidden" }}>
      <div style={{ width: `${p.state === "not_started" ? 0 : Math.max(2, p.percent)}%`, height: "100%", background: fill }} />
    </div>
  );
}

/** "half-yearly", never the stored word. */
function frequencyWords(f: string | null | undefined): string {
  return (FREQUENCIES.find(([k]) => k === (f || "once"))?.[1] || "Once").toLowerCase();
}

/** Green for money made, red for money lost, plain for none. */
function toneOf(v: string | number | null | undefined): string {
  if (!amountsAreShown()) return "";
  const n = Number(v || 0);
  return n > 0 ? "money-in" : n < 0 ? "money-out" : "";
}

function ProgressSummary({ p, currency, paysAsItGoes }: { p: Progress; currency: string; paysAsItGoes: boolean }) {
  useAmountsShown();
  return (
    <div style={{ margin: "8px 0 12px" }}>
      <p style={{ margin: "0 0 6px" }}><strong>{p.words}</strong> <span className="muted">· {p.percent}%</span></p>
      <ProgressBar p={p} />
      <p className="small muted" style={{ margin: "6px 0 0" }}>
        {p.left}
        {p.earned_so_far !== null ? <> · earned so far <span className="money-in">{sign("+")}{fmt(p.earned_so_far, currency)}</span></> : null}
        {p.maturity_amount !== null ? <> · pays <span className="money-in">{fmt(p.maturity_amount, currency)}</span> at maturity{paysAsItGoes ? " (interest is paid as it goes)" : " (principal and interest)"}</> : null}
        {p.next_interest ? ` · next interest ${formatDate(p.next_interest.date)}${p.next_interest.amount ? `, ${fmt(p.next_interest.amount, currency)}` : ""}` : ""}
      </p>
    </div>
  );
}

/** A list of investments with page numbers; opens one in the panel below. */
function Register({ rows, onOpen, showBook }: { rows: InvRow[]; onOpen: (id: string) => void; showBook?: boolean }) {
  useAmountsShown();
  if (!rows.length) return <p className="empty-line">No investments here yet.</p>;
  return (
    <div className="ui-table-wrap">
      <table className="ui-table">
        <thead>
          <tr>
            <th scope="col">Investment</th>
            {showBook ? <th scope="col">Book</th> : null}
            <th scope="col" className="num">Still in</th>
            <th scope="col" className="num">Worth</th>
            <th scope="col">Interest or return</th>
            <th scope="col">Next date</th>
            <th scope="col">Status</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td>
                <button type="button" className="link-button" onClick={() => onOpen(r.id)}>{r.name}</button>
                <span className="muted small block">{r.kind_label} · {r.platform} · since {formatDate(r.invested_on)} · {r.reference}</span>
                {r.progress && r.status === "active" ? (
                  <span className="block" style={{ marginTop: 4, maxWidth: 260 }}><ProgressBar p={r.progress} slim /><span className="muted small block">{r.progress.words} · {r.progress.left}</span></span>
                ) : null}
              </td>
              {showBook ? <td>{r.book}</td> : null}
              <td className="num">{fmt(r.capital, r.currency)}</td>
              <td className="num">{fmt(r.worth, r.currency)}</td>
              <td>{r.return_label}{r.rollover_text ? <span className="muted small block">{r.rollover_text}</span> : null}</td>
              <td>{r.status === "active" ? dueText(r.next, r.currency) : "-"}{r.late ? <span className="block"><Status tone="danger">{r.late} late</Status></span> : null}</td>
              <td>{r.status !== "active" ? <Status tone="neutral">{r.status_label}</Status> : null} {confirmationStatus(r)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Everything about one investment: details, expected against actual, holdings, history, and what can be recorded. */
export function InvestmentPanel({ id, accounts, onChanged, onClose, level }: { id: string; accounts: { id: string; name: string; currency: string }[];
  onChanged: () => void; onClose: () => void; /** Where it sits in the trail at the top of the page. */ level: number }) {
  const [d, setD] = useState<InvDetail | null>(null);
  const [history, setHistory] = useState<HistoryRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [openChain, setOpenChain] = useState<string | null>(null);
  const platforms = usePlatforms();
  const [eyeOn] = useAmountsShown();
  useCrumb(level, d?.name, onClose);

  const load = useCallback(async () => {
    try {
      const [detail, h] = await Promise.all([send<InvDetail>(`/investments/${id}/`, "GET"), send<HistoryRow[]>(`/investments/${id}/history/`, "GET")]);
      setD(detail);
      setHistory(h);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load the investment");
    }
  }, [id]);
  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);
  // It opens below the list, so bring it into view, above all when a link opened it.
  const panel = useRef<HTMLElement>(null);
  const ready = Boolean(d);
  useEffect(() => {
    if (ready) panel.current?.scrollIntoView({ block: "start" });
  }, [ready]);

  if (!d) return error ? <p className="ui-error" role="alert">{error}</p> : <p className="muted" role="status">Loading the investment</p>;
  const cur = d.currency;
  const sameCurrency = accounts.filter((a) => a.currency === cur);
  const accountField = (required: boolean, help?: string): FieldSpec => ({
    name: "account_id", label: "Account", type: "select", required, placeholder: required ? undefined : "Outside the books", help,
    defaultValue: required ? sameCurrency[0]?.id : undefined, options: sameCurrency.map((a) => ({ value: a.id, label: a.name })),
  });
  const done = async (message: string) => {
    setNotice(message);
    await load();
    onChanged();
  };
  const write = (title: string, submit: string, fields: FieldSpec[], body: (v: FormValues) => Record<string, unknown>, message: string, destructive = false) =>
    void askForm({
      title, submitLabel: submit, fields, destructive,
      onSubmit: async (v) => {
        await send(`/investments/${d.id}/records/`, "POST", body(v));
        await done(message);
      },
    });
  const dateField: FieldSpec = { name: "date", label: "Date", type: "date", required: true, defaultValue: today(), max: today() };
  const noteField: FieldSpec = { name: "note", label: "Note", type: "text" };
  const coin = d.kind === "digital_asset" || d.kind === "shares";

  const records: MenuAction[] = [
    { label: "Payout received", onSelect: () => write("Payout received", "Record payout", [
      { name: "amount", label: "Amount received", type: "money", currency: cur, required: true, min: 0, step: 0.01 }, accountField(true), dateField, noteField,
    ], (v) => ({ kind: "payout", amount: text(v, "amount"), account_id: text(v, "account_id"), date: text(v, "date"), note: text(v, "note") }), "Payout recorded") },
    { label: "Money taken out", onSelect: () => write("Money taken out", "Record", [
      { name: "amount", label: "Amount received", type: "money", currency: cur, required: true, min: 0, step: 0.01 },
      { name: "capital", label: "Of which, money that was put in", type: "money", currency: cur, min: 0, step: 0.01, help: `Up to ${fmt(d.capital, cur)}. The rest counts as gain.` },
      accountField(true), dateField, noteField,
    ], (v) => ({ kind: "withdrawal", amount: text(v, "amount"), capital: text(v, "capital"), account_id: text(v, "account_id"), date: text(v, "date"), note: text(v, "note") }), "Recorded") },
    { label: "Top-up", onSelect: () => write("Top-up", "Record top-up", [
      { name: "amount", label: "Amount added", type: "money", currency: cur, required: true, min: 0, step: 0.01 }, accountField(false), dateField, noteField,
    ], (v) => ({ kind: "top_up", amount: text(v, "amount"), account_id: text(v, "account_id"), date: text(v, "date"), note: text(v, "note") }), "Top-up recorded") },
    { label: "Valuation", onSelect: () => write("What it's worth now", "Record value", [
      { name: "amount", label: "Worth", type: "money", currency: cur, required: true, min: 0, step: 0.01 }, dateField,
      { name: "note", label: "Source", type: "text", help: "Where the price or value came from." },
    ], (v) => ({ kind: "valuation", amount: text(v, "amount"), date: text(v, "date"), note: text(v, "note") }), "Value recorded") },
    { label: "Matured", hidden: !(d.kind === "tbill" || d.kind === "bond" || d.kind === "fixed_deposit" || d.maturity_on), onSelect: () => write("Matured", "Record", [
      { name: "amount", label: "Amount received", type: "money", currency: cur, required: true, min: 0, step: 0.01, defaultValue: d.expected_total ?? undefined },
      accountField(true), dateField, noteField,
    ], (v) => ({ kind: "matured", amount: text(v, "amount"), account_id: text(v, "account_id"), date: text(v, "date"), note: text(v, "note") }), "Recorded as matured") },
    { label: "Matured and rolled over", hidden: !(d.kind === "tbill" || d.kind === "bond" || d.kind === "fixed_deposit" || d.maturity_on), onSelect: () => {
      // One step, filled in: the same length from today, the last rate, and for principal only the interest as the part taken out.
      // A bond (or deposit) that paid its interest as it went gives back its face value; the last payment is added only with interest.
      const pays = Boolean(d.payout_frequency && d.payout_frequency !== "once" && d.kind !== "tbill");
      const term = d.term_days || d.figures?.term_days
        || (d.maturity_on && d.maturity_on > (d.start_on || d.invested_on) ? daysBetween(d.start_on || d.invested_on, d.maturity_on) : null);
      const lastPayment = pays && d.rollover?.kind === "principal_interest" ? Number(d.figures?.last_payment || d.figures?.coupon || 0) : 0;
      const back = lastPayment && d.expected_total ? (Number(d.expected_total) + lastPayment).toFixed(2) : d.expected_total ?? undefined;
      const interest = !pays && d.rollover?.kind === "principal" && d.expected_total ? Math.max(Number(d.expected_total) - Number(d.capital), 0).toFixed(2) : undefined;
      write("Roll over", "Roll over", [
        { name: "amount", label: "Amount at maturity", type: "money", currency: cur, required: true, min: 0, step: 0.01, defaultValue: back },
        { name: "taken_out", label: "Part taken out", type: "money", currency: cur, min: 0, step: 0.01, defaultValue: interest,
          help: d.rollover?.kind === "principal" ? "Rolling the principal only: the interest is taken out, so choose its account below." : "The rest goes straight into the new one." },
        accountField(false, "Needed only when part is taken out."),
        dateField, { name: "new_name", label: "Name of the new one", type: "text", defaultValue: d.name },
        { name: "new_start", label: "New start date (optional)", type: "date", help: "Empty: it starts on the date above." },
        { name: "new_maturity", label: "New maturity date", type: "date", defaultValue: term ? addDays(today(), term) : undefined, help: term ? `The same ${term}-day length from today. Change it if the paper says otherwise.` : undefined },
        { name: "new_rate", label: "Interest rate, % a year", type: "number", min: 0, step: 0.0001, defaultValue: d.return_kind === "percent_year" ? d.return_value ?? undefined : undefined,
          help: "The last rate. Change it if the rate has changed." },
        noteField,
      ], (v) => ({ kind: "rolled_over", amount: text(v, "amount"), taken_out: text(v, "taken_out"), account_id: text(v, "account_id"), date: text(v, "date"),
        note: text(v, "note"), new: { name: text(v, "new_name"), start_on: text(v, "new_start"), maturity_on: text(v, "new_maturity"),
          ...(text(v, "new_rate") ? { return_kind: "percent_year", return_value: text(v, "new_rate") } : {}),
          ...(pays ? {} : { access: text(v, "new_maturity") ? "maturity" : "on_request" }) } }),
      "Rolled over and the next one recorded");
    } },
    { label: "Bought", hidden: !coin, onSelect: () => write("Bought", "Record", [
      { name: "asset", label: "Coin or unit", type: "text", required: true, placeholder: "BTC" },
      { name: "quantity", label: "Quantity", type: "number", required: true, min: 0, step: 0.00000001 },
      { name: "amount", label: "Paid", type: "money", currency: cur, required: true, min: 0, step: 0.01 }, accountField(false), dateField,
      { name: "tx_hash", label: "Transaction hash", type: "text" }, noteField,
    ], (v) => ({ kind: "buy", asset: text(v, "asset"), quantity: text(v, "quantity"), amount: text(v, "amount"), account_id: text(v, "account_id"),
      date: text(v, "date"), tx_hash: text(v, "tx_hash"), note: text(v, "note") }), "Recorded") },
    { label: "Sold", hidden: !coin, onSelect: () => write("Sold", "Record", [
      { name: "asset", label: "Coin or unit", type: "text", required: true, defaultValue: d.holdings[0]?.asset },
      { name: "quantity", label: "Quantity", type: "number", required: true, min: 0, step: 0.00000001 },
      { name: "amount", label: "Received", type: "money", currency: cur, required: true, min: 0, step: 0.01 }, accountField(true), dateField, noteField,
    ], (v) => ({ kind: "sell", asset: text(v, "asset"), quantity: text(v, "quantity"), amount: text(v, "amount"), account_id: text(v, "account_id"),
      date: text(v, "date"), note: text(v, "note") }), "Recorded; gain worked out first in, first out") },
    { label: "Moved between wallets", hidden: !coin, onSelect: () => write("Moved", "Record", [
      { name: "asset", label: "Coin or unit", type: "text", required: true, defaultValue: d.holdings[0]?.asset },
      { name: "quantity", label: "Quantity", type: "number", min: 0, step: 0.00000001 },
      { name: "note", label: "From where to where", type: "text", required: true }, { name: "tx_hash", label: "Transaction hash", type: "text" }, dateField,
    ], (v) => ({ kind: "move", asset: text(v, "asset"), quantity: text(v, "quantity"), note: text(v, "note"), tx_hash: text(v, "tx_hash"), date: text(v, "date") }), "Recorded") },
    { label: "Fee", onSelect: () => write("Fee", "Record fee", [
      { name: "amount", label: "Fee", type: "money", currency: cur, required: true, min: 0, step: 0.01 }, dateField, noteField,
    ], (v) => ({ kind: "fee", amount: text(v, "amount"), date: text(v, "date"), note: text(v, "note") }), "Fee recorded") },
    { label: "Write off", destructive: true, hidden: d.shared_book && !d.can.approve, onSelect: () => write("Write off", "Write off", [
      { name: "note", label: "Why is it lost?", type: "textarea", required: true }, dateField,
    ], (v) => ({ kind: "written_off", note: text(v, "note"), date: text(v, "date") }), "Written off", true) },
  ];

  function edit() {
    void askForm({
      title: `Edit ${d!.name}`, submitLabel: "Save",
      intro: d!.shared_book ? "Changes you make here are labelled as yours, and the people who invested are asked to confirm them." : undefined,
      fields: detailFields(cur, platforms, d!),
      onSubmit: async (v) => {
        await send(`/investments/${d!.id}/`, "PATCH", onlyWhatChanged(detailBody(v, d!), d!));
        await done("Saved");
      },
    });
  }

  function reverse(a: Activity) {
    void askForm({
      title: `Reverse "${a.label}" of ${formatDate(a.date)}`, submitLabel: "Reverse", destructive: true,
      fields: [{ name: "note", label: "Why?", type: "textarea", required: true }],
      onSubmit: async (v) => {
        await send(`/investments/${d!.id}/records/`, "POST", { kind: "reversal", activity_id: a.id, note: text(v, "note") });
        await done("Reversed");
      },
    });
  }

  const st = d.standing;
  return (
    <section ref={panel} className={eyeOn ? "investment-panel" : "investment-panel amounts-hidden"} aria-label={`Investment ${d.name}`} style={{ borderTop: "1px solid var(--line)", marginTop: 16, paddingTop: 12 }}>
      <div className="section-head">
        <h3>{d.name} <span className="muted small">{d.reference}</span></h3>
        <div className="cluster">
          {d.can.manage ? <Button type="button" size="small" variant="secondary" onClick={edit}>Edit</Button> : null}
          {d.can.manage ? <Button type="button" size="small" variant="secondary" onClick={() => void askChange("correct", "investment", d.id, d.name, async (fn, msg) => { await fn(); await done(msg || "Asked"); })}>Correct figures</Button> : null}
          {d.can.manage ? <Button type="button" size="small" variant="secondary" onClick={() => void askChange("delete", "investment", d.id, d.name, async (fn, msg) => { await fn(); await done(msg || "Asked"); })}>Delete</Button> : null}
          {d.can.record ? <ActionMenu label="Record" actions={records} align="end" /> : null}
          <Button type="button" size="small" variant="quiet" onClick={onClose}>Close</Button>
        </div>
      </div>
      {error ? <p role="alert" className="notice notice-error">{error}</p> : null}
      {notice ? <p role="status" className="notice notice-done">{notice}</p> : null}
      {d.confirmation !== "confirmed" ? (
        <p className="private-note">{d.confirmation === "disputed" ? `Disputed by the investor: ${d.dispute_reason}` : `Recorded by ${d.recorded_by}, not yet confirmed by the people who invested.`}</p>
      ) : null}
      <div className="figures four">
        <div className="figure"><p className="figure-label">Put in</p><p className="figure-value num">{fmt(d.amount_invested, cur)}</p><p className="figure-note">since {formatDate(d.invested_on)}</p></div>
        <div className="figure"><p className="figure-label">Still in</p><p className="figure-value num">{fmt(d.capital, cur)}</p><p className="figure-note">{d.status_label}</p></div>
        <div className="figure"><p className="figure-label">Back so far</p><p className="figure-value num">{fmt(st ? Number(st.received) + Number(st.money_back) : null, cur)}</p>
          <p className="figure-note">{st?.expected_so_far ? <><span className="money-in">{sign("+")}{fmt(st.expected_so_far, cur)}</span> return expected by now</> : "No expected figure"}</p></div>
        <div className="figure"><p className="figure-label">Worth</p><p className="figure-value num">{fmt(d.worth, cur)}</p>
          <p className="figure-note">{d.value_on ? `valued ${formatDate(d.value_on)}${d.value_source ? `, ${d.value_source}` : ""}` : "at cost"}{Number(st?.unrealised || 0) ? <> · <span className={toneOf(st!.unrealised)}>{sign(Number(st!.unrealised) > 0 ? "+" : "−")}{fmt(Math.abs(Number(st!.unrealised)), cur)}</span></> : null}</p></div>
      </div>
      {d.progress ? <ProgressSummary p={d.progress} currency={cur} paysAsItGoes={d.kind !== "tbill" && Boolean(d.payout_frequency) && d.payout_frequency !== "once"} /> : null}
      {d.rate_check ? (
        <div className="notice" role="status">
          <p><strong>{d.rate_check.question}</strong></p>
          <p className="small">As a yearly rate it would pay {fmt(d.rate_check.maturity_amount, cur)} at maturity, {fmt(d.rate_check.interest, cur)} of it interest. It shows {fmt(d.rate_check.now, cur)} now.</p>
          <Button type="button" size="small" onClick={() => void send(`/investments/${d.id}/`, "PATCH", d.rate_check!.fix).then(() => done("Interest rate corrected")).catch((e) => setError(e instanceof Error ? e.message : "Could not correct it"))}>Yes, it&apos;s a yearly rate</Button>
        </div>
      ) : null}
      {st?.late.length ? (
        <p className="notice notice-error" role="status">
          {st.late.map((x) => `${DUE_WORDS[x.what]} ${formatDate(x.date)}${x.amount ? ` (about ${fmt(x.amount, cur)})` : ""}: nothing recorded yet`).join(". ")}.
        </p>
      ) : null}
      <dl className="inv-facts">
        <dt>Kind</dt><dd>{d.kind_label}</dd>
        <dt>Where the money went</dt><dd>{d.platform}{d.external_reference ? ` · ${d.external_reference}` : ""}</dd>
        <dt>Book</dt><dd>{d.book}</dd>
        <dt>Paid from</dt><dd>{d.paid_from_outside ? "Outside the books" : d.paid_from}</dd>
        <dt>Who invested</dt><dd>{d.investors.length ? <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>{d.investors.map((i) => (
          <li key={i.person_id}>{i.name}{i.part ? ` put in ${fmt(i.part, cur)}` : ""}{i.percent ? ` (${i.percent}%)` : ""}{i.profit_part && d.figures ? <> · profit <span className="money-in">{sign("+")}{fmt(i.profit_part, cur)}</span></> : null}{i.back_part && d.figures ? <> · back <span className="money-in">{fmt(i.back_part, cur)}</span></> : null}</li>
        ))}</ul> : "Nobody tagged"}</dd>
        <dt>{d.return_heading || "Expected return"}</dt><dd>{d.return_label}{d.expected_total ? <> · <span className="money-in">{fmt(d.expected_total, cur)}</span> {d.kind === "bond" || d.payout_frequency && d.payout_frequency !== "once" && d.kind === "fixed_deposit" ? "back at maturity" : "expected back at the end (principal and interest)"}</> : null}</dd>
        {d.figures ? (
          <>
            <dt>Purchase and start</dt><dd>Bought {formatDate(d.invested_on)} · interest from {formatDate(d.figures.interest_start)}{d.start_on ? "" : " (the purchase date)"}{d.figures.term_days ? ` · ${d.figures.term_days} days` : ""}</dd>
            {d.face_value ? <><dt>Face value</dt><dd>{fmt(d.face_value, cur)}</dd></> : null}
            {d.figures.total_interest ? <><dt>Interest in total</dt><dd><span className="money-in">{sign("+")}{fmt(d.figures.total_interest, cur)}</span>{d.figures.coupon ? <> · <span className="money-in">{sign("+")}{fmt(d.figures.coupon, cur)}</span> each time, {d.figures.payments} payments{d.figures.last_payment && d.figures.last_payment !== d.figures.coupon ? <>, the last <span className="money-in">{sign("+")}{fmt(d.figures.last_payment, cur)}</span></> : null}</> : null}</dd></> : null}
            {d.figures.total_back ? <><dt>Total back</dt><dd><span className="money-in">{fmt(d.figures.total_back, cur)}</span> · <span className={amountsAreShown() ? (Number(d.figures.gain) >= 0 ? "money-in" : "money-out") : ""}>{amountsAreShown() ? (Number(d.figures.gain) >= 0 ? "gain +" : "loss −") : "result "}{fmt(Math.abs(Number(d.figures.gain)), cur)}</span></dd></> : null}
          </>
        ) : null}
        {d.rollover && d.rollover.kind !== "none" ? (
          <>
            <dt>Roll-over</dt><dd>{d.rollover.text}</dd>
            {d.rollover.estimate ? <><dt>If the rate stays the same</dt><dd>About <span className="money-in">{fmt(d.rollover.estimate.final_amount, cur)}</span> by {formatDate(d.rollover.estimate.ends_on)}{Number(d.rollover.estimate.interest_taken) > 0 ? `, with ${fmt(d.rollover.estimate.interest_taken, cur)} interest taken out on the way` : ""}. <span className="muted">{d.rollover.estimate.note}</span></dd></> : null}
          </>
        ) : null}
        <dt>When the money can be taken</dt>
        <dd>{d.access_label}{d.maturity_on ? ` · matures ${formatDate(d.maturity_on)}` : ""}{d.first_payout_on ? ` · interest or payouts ${frequencyWords(d.payout_frequency)} from ${formatDate(d.first_payout_on)}${d.payout_amount ? `, about ${fmt(d.payout_amount, cur)}` : ""}` : ""}{d.lock_in_until ? ` · locked in until ${formatDate(d.lock_in_until)}` : ""}</dd>
        <dt>Next</dt><dd>{d.status === "active" ? dueText(d.next, cur) : d.status_reason || d.status_label}</dd>
        {d.risk ? <><dt>Risk</dt><dd>{d.risk}</dd></> : null}
        {d.network || d.address ? <><dt>Network</dt><dd>{d.network}{d.address ? ` · ${d.address}` : ""}</dd></> : null}
        {d.keys_kept ? <><dt>Keys</dt><dd>{d.keys_kept}</dd></> : null}
        <dt>Recorded by</dt><dd>{d.recorded_by}</dd>
        {d.notes ? <><dt>Notes</dt><dd>{d.notes}</dd></> : null}
      </dl>
      {d.holdings.length ? (
        <>
          <h4>Held now</h4>
          <table style={table}><tbody>{d.holdings.map((h) => <tr key={h.asset}><td>{h.asset}</td><td style={num}>{h.quantity}</td><td style={num}>cost {fmt(h.cost, cur)}</td></tr>)}</tbody></table>
        </>
      ) : null}
      {d.chain && d.chain.length > 1 ? (
        <>
          <h4>Rolled over from and into</h4>
          <ul className="ledger">
            {d.chain.map((c) => (
              <li key={c.id}>
                <span className="ledger-main">
                  <span className="ledger-title">{c.current ? `${c.name} (this one)` : <button type="button" className="link-button" onClick={() => setOpenChain(c.id)}>{c.name}</button>}</span>
                  <span className="ledger-meta">{formatDate(c.invested_on)}{c.maturity_on ? ` · matures ${formatDate(c.maturity_on)}` : ""} · {c.status_label}</span>
                </span>
                <span className="ledger-amount num">{c.amount ? fmt(c.amount, cur) : ""}</span>
              </li>
            ))}
          </ul>
          {openChain ? <InvestmentPanel key={openChain} id={openChain} level={level + 1} accounts={accounts} onChanged={onChanged} onClose={() => setOpenChain(null)} /> : null}
        </>
      ) : null}
      <h4>Records</h4>
      <table style={table}>
        <tbody>
          {[...d.activity].reverse().map((a) => (
            <tr key={a.id} style={{ borderTop: "1px solid var(--line)", opacity: a.reversed ? 0.6 : 1 }}>
              <td>{formatDate(a.date)}</td>
              <td>
                {a.label}{a.asset ? ` ${a.quantity ?? ""} ${a.asset}` : ""}{a.reversed ? " (reversed)" : ""}
                <span className="muted small block">{[a.account, a.note, a.tx_hash ? `tx ${a.tx_hash.slice(0, 10)}…` : null, a.by].filter(Boolean).join(" · ")}</span>
              </td>
              <td style={num}>{fmt(a.amount, cur)}{a.gain && Number(a.gain) !== 0 ? <span className={`block small money-${Number(a.gain) > 0 ? "in" : "out"}`}>{Number(a.gain) > 0 ? "gain " : "loss "}{fmt(Math.abs(Number(a.gain)), cur)}</span> : null}</td>
              <td style={{ whiteSpace: "nowrap" }}>
                {d.can.manage && !a.reversed && !["invested", "reversal", "rolled_over"].includes(a.kind) ? (
                  <Button type="button" size="small" variant="quiet" onClick={() => reverse(a)}>Reverse</Button>
                ) : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {/* Certificates, statements, proof of payment. */}
      <RecordDocuments recordType="Investment" recordId={id} />
      <details style={{ marginTop: 8 }}>
        <summary>History ({history.length})</summary>
        <ul className="ledger">
          {history.map((h, i) => <li key={i}><span className="ledger-main"><span className="ledger-title">{h.label}</span><span className="ledger-meta">{formatDateTime(h.at)} · {h.by}{h.summary ? ` · ${h.summary}` : ""}</span></span></li>)}
        </ul>
      </details>
    </section>
  );
}

function usePagedRegister(path: string) {
  // A new search or filter starts again at page 1.
  const [at, setAt] = useState({ path, page: 1 });
  const page = at.path === path ? at.page : 1;
  const setPage = useCallback((n: number) => setAt({ path, page: n }), [path]);
  const [data, setData] = useState<Page<InvRow> | null>(null);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let live = true;
    void send<unknown>(withPage(path, page), "GET").then((r) => live && setData(asPage<InvRow>(r as Page<InvRow> | InvRow[], page))).catch(() => live && setData(null));
    return () => { live = false; };
  }, [path, page, version]);
  return { data, setPage, reload: () => setVersion((v) => v + 1) };
}

function addInvestment(book: Book, platforms: string[], after: (id: string) => void) {
  const cur = book.primary_currency;
  void askForm({
    title: `Add an investment to ${book.name}`, submitLabel: "Add investment",
    intro: "Recorded here for the family: the people you tag as having invested are told and asked to confirm it.",
    fields: detailFields(cur, platforms, undefined, book),
    onSubmit: async (v) => {
      const bond = text(v, "kind") === "bond";
      const timed = TIMED_KINDS.includes(text(v, "kind"));
      const made = await send<{ id: string }>(`/entities/${book.id}/investments/`, "POST", {
        ...detailBody(v), amount: bond ? text(v, "price_paid") || text(v, "face_value") : timed ? text(v, "amount") : text(v, "amount_other"),
        invested_on: text(v, "invested_on"), paid_from_id: text(v, "paid_from_id"),
        asset: timed ? "" : text(v, "asset"), quantity: timed ? "" : text(v, "quantity"),
      });
      after(made.id);
    },
  });
}

/** The Investments tab of a book's workspace. */
function AmountsEye({ shown, onToggle }: { shown: boolean; onToggle: () => void }) {
  const I = shown ? Eye : EyeOff;
  return <Button type="button" variant="quiet" size="small" aria-pressed={shown} onClick={onToggle}><I size={16} aria-hidden /> {shown ? "Hide amounts" : "Show amounts"}</Button>;
}

export function BookInvestments({ book, canManage, act, base }: { book: Book; canManage: boolean; act: Act; base: string }) {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("active");
  // The open investment is in the address (?investment=), so Back and Refresh keep to it.
  const [open, setOpen] = useOpenRecord("investment");
  const platforms = usePlatforms();
  const [eyeBook, setEyeBook] = useAmountsShown();
  const path = `${base}/investments/?${new URLSearchParams({ ...(q ? { q } : {}), ...(status ? { status } : {}) }).toString()}`;
  const reg = usePagedRegister(path);
  const year = new Date().getFullYear();
  return (
    <div className={eyeBook ? undefined : "amounts-hidden"}>
      <div className="section-head">
        <h3>Investments</h3>
        <div className="cluster">
          <AmountsEye shown={eyeBook} onToggle={() => setEyeBook((v) => !v)} />
          <a className="ui-btn quiet small" href="#" onClick={(e) => { e.preventDefault(); void downloadTax(book.id, year); }}>Tax summary {year} (CSV)</a>
          {canManage ? <Button type="button" variant="secondary" size="small" onClick={() => addInvestment(book, platforms, (id) => { void act(async () => undefined, "Investment added"); reg.reload(); setOpen(id); })}>Add an investment</Button> : null}
        </div>
      </div>
      <div className="cluster" style={{ marginBottom: 8 }}>
        <input className="ui-input" type="search" placeholder="Search by name, place or reference" aria-label="Search investments" value={q} onChange={(e) => setQ(e.target.value)} />
        <SearchSelect className="ui-input" aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="active">Active</option><option value="closed">Closed</option><option value="written_off">Written off</option><option value="">All</option>
        </SearchSelect>
      </div>
      {!reg.data ? <p className="muted" role="status">Loading investments</p> : (
        <>
          <Register rows={reg.data.results} onOpen={setOpen} />
          <Pager page={reg.data} onChange={reg.setPage} />
        </>
      )}
      {open ? <InvestmentPanel key={open} id={open} level={CRUMB_LEVEL.inner} accounts={book.accounts || []} onChanged={reg.reload} onClose={() => setOpen(null)} /> : null}
    </div>
  );
}

async function downloadTax(bookId: string, year: number) {
  const { familyGroupId } = ctx();
  const res = await authFetch(`${API_BASE}/finance/entities/${bookId}/investments/tax/?as=csv&year=${year}`, {
    headers: { ...(familyGroupId ? { "X-Family-Group-ID": familyGroupId } : {}) },
  });
  if (!res.ok) return;
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = `investments-${year}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

const SPREADS = [["kind", "Kind", "What kind of investment holds our money"], ["platform", "Where", "Which bank, platform or person holds it"],
  ["investor", "Who", "Whose money it is, by their share"], ["book", "Book", "Which fund or book it belongs to"]] as const;

/** Where is our money: one donut with a switch between kind, place, person and book. Each currency on its own, never added together. */
function WhereIsOurMoney({ analysis }: { analysis: Analysis }) {
  const [eyeShown] = useAmountsShown();
  const codes = analysis.currencies.length ? analysis.currencies : [HOME_CURRENCY];
  const [by, setBy] = useState<(typeof SPREADS)[number][0]>("kind");
  const [code, setCode] = useState(codes[0]);
  const shown = codes.includes(code) ? code : codes[0];
  const rows = (analysis.by_currency?.[shown]?.spread ?? analysis.spread)[by];
  const total = rows.reduce((s, r) => s + Number(r.value), 0);
  const meaning = SPREADS.find((s) => s[0] === by)!;
  return (
    <section aria-label="Where our money is" style={{ gridColumn: "1 / -1" }}>
      <div className="section-head">
        <h3>Where is our money?</h3>
        <div className="cluster">
          {codes.length > 1 ? (
            <SearchSelect className="ui-input" aria-label="Currency" value={shown} onChange={(e) => setCode(e.target.value)}>{codes.map((c) => <option key={c} value={c}>{c}</option>)}</SearchSelect>
          ) : null}
          <div role="group" aria-label="Split by" className="cluster">
            {SPREADS.map(([k, label]) => (
              <Button key={k} type="button" size="small" variant={by === k ? "secondary" : "quiet"} aria-pressed={by === k} onClick={() => setBy(k)}>{label}</Button>
            ))}
          </div>
        </div>
      </div>
      <p className="muted small">{meaning[2]}, in {shown}. What each is worth now, with its share of the {fmt(total, shown)} in total.{codes.length > 1 ? " Each currency is shown on its own." : ""}</p>
      {!eyeShown ? <p className="muted small">Show amounts to see this.</p> : rows.length && total > 0 ? <Chart chart="donut" unit="amount" title={`${meaning[1]}: where our ${shown} is`} rows={rows.map((r) => ({ label: r.label, value: Number(r.value) }))} /> : <p className="muted small">Nothing invested here yet.</p>}
    </section>
  );
}

/** Expected against what came in, month by month, with its figures. */
function ExpectedChart({ rows, cur }: { rows: Analysis["by_month"]; cur: string }) {
  const [eyeShown] = useAmountsShown();
  if (!eyeShown) return <p className="muted small">Show amounts to see this.</p>;
  const within = rows.filter((m) => m.month >= monthsFromNow(-6) && m.month <= monthsFromNow(6));
  const label = (m: string) => new Date(`${m}-01T00:00:00`).toLocaleDateString("en-GB", { month: "short", year: "2-digit" });
  return (
    <>
      <p className="muted small">Payouts we expected each month against what was actually recorded, in {cur}.</p>
      <Chart chart="grouped" unit="amount" title={`Expected and received each month, in ${cur}`}
        rows={within.flatMap((m) => [{ label: `${label(m.month)} · Expected`, value: Number(m.expected) }, { label: `${label(m.month)} · Came in`, value: Number(m.actual) }])} />
    </>
  );
}

/** Every investment the console may see, across books (§8). */
export function InvestmentsOverview({ books }: { books: Book[] }) {
  const [eyeOn, setEyeOn] = useAmountsShown();
  const [filters, setFilters] = useState({ q: "", kind: "", status: "active", book: "", confirmation: "", from: "", to: "" });
  // The open investment lives in the address (?investment=), so a link or notice can open it.
  const urlParams = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const open = urlParams.get("investment") || null;
  const setOpen = useCallback((id: string | null) => {
    const q = new URLSearchParams(urlParams.toString());
    if (id) q.set("investment", id);
    else q.delete("investment");
    const qs = q.toString();
    const url = qs ? `${pathname}?${qs}` : pathname;
    if (id) router.push(url, { scroll: false });
    else router.replace(url, { scroll: false });
  }, [urlParams, router, pathname]);
  const [looked, setLooked] = useState<{ id: string; book: string } | null>(null);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [taxBook, setTaxBook] = useState("");
  const [taxYear, setTaxYear] = useState(String(new Date().getFullYear()));
  const [tax, setTax] = useState<{ rows: { date: string; investment: string; what: string; currency: string; amount: string }[]; totals: Record<string, string>; net: string; note: string } | null>(null);
  const [fullBooks, setFullBooks] = useState<Record<string, Book>>({});
  const platforms = usePlatforms();
  const query = new URLSearchParams(Object.entries(filters).filter(([, v]) => v)).toString();
  const reg = usePagedRegister(`/investments/?${query}`);

  useEffect(() => {
    void send<Analysis>(`/investments/analysis/?${query}`, "GET").then(setAnalysis).catch(() => setAnalysis(null));
  }, [query, reg.data]);
  useEffect(() => {
    if (!taxBook) return;
    void send<typeof tax>(`/entities/${taxBook}/investments/tax/?year=${taxYear}`, "GET").then(setTax).catch(() => setTax(null));
  }, [taxBook, taxYear]);
  const needBook = useCallback(async (id: string) => {
    if (fullBooks[id]) return fullBooks[id];
    const b = await send<Book>(`/entities/${id}/`, "GET");
    setFullBooks((m) => ({ ...m, [id]: b }));
    return b;
  }, [fullBooks]);
  const openRow = reg.data?.results.find((r) => r.id === open);
  // An investment opened by link may not be on this page of the register: ask which book it belongs to.
  const lookedBook = looked && looked.id === open ? looked.book : null;
  useEffect(() => {
    if (!open || openRow || lookedBook) return;
    let live = true;
    void send<{ book_id: string }>(`/investments/${open}/`, "GET").then((d) => { if (live) setLooked({ id: open, book: d.book_id }); }).catch(() => undefined);
    return () => { live = false; };
  }, [open, openRow, lookedBook]);
  const openBookId = openRow?.book_id || lookedBook;
  useEffect(() => {
    if (openBookId) void Promise.resolve().then(() => needBook(openBookId)).catch(() => undefined);
  }, [openBookId, needBook]);

  const cur = analysis?.currencies[0] || books[0]?.primary_currency || HOME_CURRENCY;
  const p = (analysis?.by_currency?.[cur])?.performance ?? analysis?.performance;
  const set = (k: keyof typeof filters) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setFilters((f) => ({ ...f, [k]: e.target.value }));
  const exportUrl = useMemo(() => `/investments/export.csv?${query}`, [query]);

  async function exportCsv() {
    const { familyGroupId } = ctx();
    const res = await authFetch(`${API_BASE}/finance${exportUrl}`, {
      headers: { ...(familyGroupId ? { "X-Family-Group-ID": familyGroupId } : {}) },
    });
    if (!res.ok) return;
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = "investments.csv";
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className={eyeOn ? "investments-overview" : "investments-overview amounts-hidden"}>
      <div className="section-head">
        <h2>Investments</h2>
        <div className="cluster">
          <AmountsEye shown={eyeOn} onToggle={() => setEyeOn((v) => !v)} />
          <Button type="button" size="small" variant="quiet" onClick={() => void exportCsv()}>Export the register (CSV)</Button>
          {books.length ? (
            <SearchSelect className="ui-input" aria-label="Add an investment to" value="" onChange={(e) => {
              const id = e.target.value;
              if (id) void needBook(id).then((b) => addInvestment(b, platforms, (made) => { reg.reload(); setOpen(made); }));
            }}>
              <option value="">Add an investment to…</option>
              {books.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </SearchSelect>
          ) : null}
        </div>
      </div>

      {p ? (
        <section className="figures four" aria-label="Performance">
          <div className="figure"><p className="figure-label">Money put in</p><p className="figure-value num">{fmt(p.money_in, cur)}</p></div>
          <div className="figure"><p className="figure-label">Money back</p><p className={`figure-value num ${toneOf(p.money_back)}`}>{fmt(p.money_back, cur)}</p><p className="figure-note">payouts and money taken out</p></div>
          <div className="figure"><p className="figure-label">Gains</p><p className={`figure-value num ${toneOf(p.realised)}`}>{fmt(p.realised, cur)}</p><p className="figure-note">realised · {fmt(p.unrealised, cur)} not yet taken</p></div>
          <div className="figure"><p className="figure-label">Return a year so far</p><p className="figure-value num">{p.return_per_year ? `${p.return_per_year}%` : "-"}</p><p className="figure-note">worth now {fmt(p.worth, cur)}</p></div>
        </section>
      ) : null}
      {analysis?.mixed_currencies ? <p className="muted small">The figures above are in {cur} only. {analysis.currencies.filter((c) => c !== cur).join(", ")} {analysis.currencies.length > 2 ? "are" : "is"} never added to them: switch the currency in the charts below.</p> : null}

      <div className="cluster" style={{ margin: "12px 0" }} role="search" aria-label="Filter investments">
        <input className="ui-input" type="search" placeholder="Search" aria-label="Search" value={filters.q} onChange={set("q")} />
        <SearchSelect className="ui-input" aria-label="Kind" value={filters.kind} onChange={set("kind")}><option value="">Every kind</option>{KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</SearchSelect>
        <SearchSelect className="ui-input" aria-label="Book" value={filters.book} onChange={set("book")}><option value="">Every book</option>{books.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</SearchSelect>
        <SearchSelect className="ui-input" aria-label="Status" value={filters.status} onChange={set("status")}><option value="active">Active</option><option value="closed">Closed</option><option value="written_off">Written off</option><option value="">All</option></SearchSelect>
        <SearchSelect className="ui-input" aria-label="Confirmation" value={filters.confirmation} onChange={set("confirmation")}><option value="">Confirmed or not</option><option value="unconfirmed">Not yet confirmed</option><option value="disputed">Disputed</option></SearchSelect>
        <label className="small">From <input className="ui-input" type="date" value={filters.from} onChange={set("from")} /></label>
        <label className="small">To <input className="ui-input" type="date" value={filters.to} onChange={set("to")} /></label>
      </div>

      {!reg.data ? <p className="muted" role="status">Loading investments</p> : (
        <>
          <Register rows={reg.data.results} onOpen={setOpen} showBook />
          <Pager page={reg.data} onChange={reg.setPage} />
        </>
      )}
      {open ? <InvestmentPanel key={open} id={open} level={CRUMB_LEVEL.tab} accounts={(openBookId && fullBooks[openBookId]?.accounts) || []} onChanged={reg.reload} onClose={() => setOpen(null)} /> : null}

      {analysis ? (
        <div className="finance-grid" style={{ marginTop: 16 }}>
          <section aria-label="Dates money can be taken">
            <div className="section-head"><h3>Dates money can be taken</h3></div>
            {analysis.late.length ? (
              <ul className="ledger">
                {analysis.late.map((x) => (
                  <li key={`${x.investment_id}-${x.date}-${x.what}`}>
                    <span className="ledger-main"><span className="ledger-title">{x.name}</span><span className="ledger-meta">{DUE_WORDS[x.what]} {formatDate(x.date)} · {x.book}</span></span>
                    <Status tone="danger">Late</Status>
                  </li>
                ))}
              </ul>
            ) : null}
            {analysis.upcoming.length ? (
              <ul className="ledger">
                {analysis.upcoming.slice(0, 6).map((x) => (
                  <li key={`${x.investment_id}-${x.date}-${x.what}`}>
                    <span className="ledger-main"><span className="ledger-title">{x.name}</span><span className="ledger-meta">{DUE_WORDS[x.what]} {formatDate(x.date)} · {x.book}</span></span>
                    <span className="ledger-amount num">{x.amount ? fmt(x.amount, x.currency) : ""}</span>
                  </li>
                ))}
              </ul>
            ) : <p className="empty-line">No dates in the next year.</p>}
          </section>
          <section aria-label="Expected against actual">
            <div className="section-head"><h3>Expected against actual</h3></div>
            {analysis.by_month.length ? <ExpectedChart rows={analysis.by_currency?.[cur]?.by_month ?? analysis.by_month} cur={cur} /> : <p className="empty-line">Nothing expected or received yet.</p>}
          </section>
          <WhereIsOurMoney analysis={analysis} />
        </div>
      ) : null}

      <section aria-label="Yearly tax summary" style={{ marginTop: 16 }}>
        <div className="section-head">
          <h3>Yearly tax summary</h3>
          <div className="cluster">
            <SearchSelect className="ui-input" aria-label="Book for the tax summary" value={taxBook} onChange={(e) => setTaxBook(e.target.value)}>
              <option value="">Choose a book</option>{books.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </SearchSelect>
            <input className="ui-input" aria-label="Year" type="number" min={2000} max={2100} value={taxYear} onChange={(e) => setTaxYear(e.target.value)} style={{ width: 96 }} />
            {taxBook ? <Button type="button" size="small" variant="quiet" onClick={() => void downloadTax(taxBook, Number(taxYear))}>Download CSV</Button> : null}
          </div>
        </div>
        {tax ? (
          <>
            <table style={table}>
              <tbody>
                {tax.rows.map((r, i) => <tr key={i} style={{ borderTop: "1px solid var(--line)" }}><td>{formatDate(r.date)}</td><td>{r.investment}</td><td>{r.what}</td><td style={num}>{fmt(r.amount, r.currency)}</td></tr>)}
              </tbody>
            </table>
            {!tax.rows.length ? <p className="empty-line">Nothing received in {taxYear}.</p> : null}
            <p className="small">Payouts {fmt(tax.totals.income)} · gains {fmt(tax.totals.gain)} · losses {fmt(tax.totals.loss)} · <strong>net {fmt(tax.net)}</strong></p>
            <p className="muted small">{tax.note}</p>
          </>
        ) : <p className="muted small">Choose a book to see what its investments brought in during the year.</p>}
      </section>
    </div>
  );
}
