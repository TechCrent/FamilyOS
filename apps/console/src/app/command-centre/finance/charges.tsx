"use client";

/**
 * "Charge GHS 0.75" on a money-out form. The server works the
 * figure out from the account (and where it goes); this shows it with the total leaving, lets it be changed or removed,
 * and never blocks saving. Copies the pattern of ./marks.tsx: a custom field whose value is the encoded state.
 */
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/Button";
import { askForm } from "@/components/ui/ask";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { MoneyInput } from "@/components/ui/MoneyInput";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { applySuggestion, dropWorkedOut, syncCurrent, typeCharge, type ChargeState, chargeAmount, type ProviderList, chargeBody, chargeProblem, encodeCharge, NO_CHARGE, parseCharge, suggestQuery, totalLeaving, type Suggestion } from "@/lib/charges";
import { fmt, send } from "./lib";

const WAIT_MS = 350;
/** How long a save waits for a charge to be worked out before it goes ahead without one. */
const HOLD_MS = 5000;

type Where = { account: string; to: string; amount: string };
/** Each charge line that is waiting for an answer, so a save made at once can wait for it. */
type Entry = { pending: Promise<void> | null; done: (() => void) | null; fail: () => void };
const lines = new Map<string, Entry>();

/** Waits (up to about 5 seconds) for every charge being worked out. One that isn't ready is dropped and says so. */
export async function waitForCharges(): Promise<void> {
  const deadline = Date.now() + HOLD_MS;
  for (;;) {
    const waiting = [...lines.values()].filter((e) => e.pending);
    if (!waiting.length) break;
    const left = deadline - Date.now();
    if (left <= 0) { waiting.forEach((e) => { e.done?.(); e.fail(); }); break; }
    await Promise.race([Promise.all(waiting.map((e) => e.pending)), new Promise((r) => setTimeout(r, left))]);
  }
  await new Promise((r) => setTimeout(r, 0)); // let the answers reach the form before it reads them
}

export function ChargeLine({ value, onChange, where, fixed, currency }: { value: string; onChange: (v: string) => void; where: Where; fixed?: string; currency?: string }) {
  const state = parseCharge(value);
  const [answer, setAnswer] = useState<Suggestion | null>(null);
  const [chosen, setChosen] = useState("");
  const [failed, setFailed] = useState(false);
  const uid = useRef(`c${Math.random().toString(36).slice(2)}`).current;
  const latest = useRef(state);
  latest.current = state;
  const turn = useRef(0);
  const change = useRef(onChange);
  change.current = onChange;
  const movement = fixed || chosen;
  const push = (next: ChargeState) => { latest.current = next; change.current(encodeCharge(next)); };

  // The form as it is now is kept with the charge, and a charge for another account is dropped.
  useEffect(() => {
    const next = syncCurrent(latest.current, { account: where.account, to: where.to, amount: where.amount }, uid);
    if (next !== latest.current) push(next);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [where.account, where.to, where.amount]);
  const seen = useRef(where.account);
  useEffect(() => {
    if (seen.current === where.account) return;
    seen.current = where.account;
    setChosen(""); setAnswer(null); setFailed(false);
  }, [where.account]);

  useEffect(() => {
    const entry: Entry = { pending: null, done: null, fail: () => setFailed(true) };
    lines.set(uid, entry);
    return () => { entry.done?.(); lines.delete(uid); };
  }, [uid]);

  useEffect(() => {
    const mine = ++turn.current;
    const entry = lines.get(uid);
    entry?.done?.();
    const asked = { account: where.account, to: where.to, amount: where.amount };
    const query = suggestQuery({ ...asked, movement });
    if (!query) { setAnswer(null); if (entry) { entry.pending = null; entry.done = null; } return; }
    if (entry) entry.pending = new Promise<void>((resolve) => { entry.done = () => { entry.pending = null; entry.done = null; resolve(); }; });
    const finish = () => { if (mine === turn.current) lines.get(uid)?.done?.(); };
    const timer = setTimeout(() => {
      send<Suggestion>(`/charges/suggest/?${query}`, "GET")
        .then((r) => {
          if (mine !== turn.current) return; // a newer question was asked: this answer is late
          setAnswer(r); setFailed(false);
          const next = applySuggestion(latest.current, r, asked);
          if (next) push(next);
          finish();
        })
        .catch(() => {
          if (mine !== turn.current) return;
          // No answer: nothing old is kept, and the person is told. Saving still works.
          setAnswer(null); setFailed(true);
          const next = dropWorkedOut(latest.current);
          if (next) push(next);
          finish();
        });
    }, WAIT_MS);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [where.account, where.to, where.amount, movement]);

  if (!where.account) return null;
  if (failed && !answer) return <p className="muted small" role="status">Charge not worked out. You can still save it without one.</p>;
  if (!answer?.applies) return null;
  const cur = answer.currency || currency || "";
  const amount = chargeAmount(state);
  const total = totalLeaving(where.amount, amount);
  const unknown = answer.charge === null && !state.edited && state.removedFor === null && !state.amount;
  const set = (next: Partial<ChargeState>) => push({ ...latest.current, ...next });
  const moves = answer.movements || [];

  return (
    <div className="charge-line" role="group" aria-label="Charge">
      <label className="ui-field">
        {`Charge${cur ? ` (${cur})` : ""}`}
        <MoneyInput aria-label="Charge" value={state.amount} placeholder={unknown ? "Not known" : "0.00"}
          onChange={(v) => push(typeCharge(latest.current, v))} />
      </label>
      {fixed || moves.length < 2 ? null : (
        <label className="ui-field">
          Kind of send
          <SearchSelect aria-label="Kind of send" value={state.movement || answer.movement || ""}
            onChange={(e) => { setChosen(e.target.value); set({ movement: e.target.value }); }}>
            {moves.map((m) => <option key={m.key} value={m.key}>{m.label}</option>)}
          </SearchSelect>
        </label>
      )}
      <div className="muted small">
        {amount ? <><span className="money-out">{`Charge ${fmt(amount, cur)}`}</span>{total ? <>{" · "}<span className="money-out">{`${fmt(total, cur)} leaves in all`}</span></> : null}</> : "No charge."}
        {answer.provider ? ` ${answer.provider}.` : ""}
        {amount ? <>{" "}<Button type="button" size="small" variant="quiet" onClick={() => push(typeCharge(latest.current, ""))}>Remove charge</Button></> : null}
        {answer.known && !answer.checked ? " Check this: the charge may be out of date." : ""}
      </div>
    </div>
  );
}

type Config = {
  /** The account money leaves from, read from the form's other answers. */
  account: (v: FormValues) => string;
  /** Where it goes, for a transfer. */
  to?: (v: FormValues) => string;
  amount: (v: FormValues) => string;
  /** One kind of movement for this form; leave out to let it be worked out and chosen. */
  movement?: string;
  currency?: string;
  /** Hidden when this says no (for example, money coming in). */
  when?: (v: FormValues) => boolean;
  name?: string;
};

/** A form field for askForm. It shows only when the server says a charge applies. */
export function chargeField(c: Config): FieldSpec {
  return {
    name: c.name || "charge", label: "Charge", type: "custom", defaultValue: encodeCharge(NO_CHARGE), when: c.when, hold: waitForCharges,
    render: (value, onChange, values) => (
      <ChargeLine value={value} onChange={onChange} fixed={c.movement} currency={c.currency}
        where={{ account: c.account(values), to: c.to?.(values) || "", amount: c.amount(values) }} />
    ),
  };
}

/** What a form sends for its charge: `charge` and `charge_movement`, or nothing. Throws a plain sentence for a badly typed one. */
export function chargeToSend(v: FormValues, account: string | null | undefined, name = "charge"): { charge?: string; charge_movement?: string } {
  const problem = chargeProblem(v[name]);
  if (problem) throw new Error(problem);
  return chargeBody(v[name], account);
}

export type TxCharge = { id: string; amount: string; movement: string | null } | null;

/** "Change charge" on a payment: a new figure, another kind of send, or empty to take it off (also works on settled ones). */
export async function askChangeCharge(base: string, tx: { id: string; reference: string; currency: string; charge?: TxCharge }, done: () => Promise<unknown> | unknown,
  /** The bank or network of the account it was paid from: only the kinds of send that fit it are offered (both when unknown). */
  providerId?: string | null): Promise<void> {
  let moves: { value: string; label: string }[] = [];
  try {
    const got = await send<ProviderList>(`/charges/providers/?entity_id=${base.split("/").pop() || ""}`, "GET");
    const kind = got.providers?.find((p) => p.id === providerId)?.kind;
    const all = kind === "bank" ? got.movements?.bank || [] : kind === "mobile" ? got.movements?.mobile || [] : [...(got.movements?.mobile || []), ...(got.movements?.bank || [])];
    moves = all.filter((m, i) => all.findIndex((x) => x.key === m.key) === i).map((m) => ({ value: m.key, label: m.label }));
  } catch { /* the kind of send is then left as it is */ }
  await askForm({
    title: `Change the charge on ${tx.reference}`, submitLabel: "Save",
    intro: "Leave the charge empty to take it off.",
    fields: [
      { name: "amount", label: `Charge (${tx.currency})`, type: "money", currency: tx.currency, defaultValue: tx.charge?.amount ?? "", step: 0.01 },
      ...(moves.length ? [{ name: "movement", label: "Kind of send", type: "select" as const, options: moves, defaultValue: tx.charge?.movement ?? "", placeholder: "Not said" }] : []),
    ],
    onSubmit: async (v) => {
      const amount = text(v, "amount");
      if (amount && !/^\d+(\.\d{1,2})?$/.test(amount)) throw new Error("Write the charge like 0.75.");
      await send(`${base}/transactions/${tx.id}/charge/`, "POST", { amount, ...(text(v, "movement") ? { movement: text(v, "movement") } : {}) });
      await done();
    },
  });
}
