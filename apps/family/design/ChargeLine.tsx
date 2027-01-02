/**
 * The bank or mobile money charge on a form that sends money out: one line, "Charge GHS 0.75", with the total
 * leaving. The server works it out (a read-only request, so the family web app needs no passkey); it can be changed or removed.
 * It never blocks saving: if the request fails, there is simply no line and nothing is sent.
 */
import { useEffect, useRef, useState } from "react";
import { Pressable, Text, View } from "react-native";
import { Pencil, X } from "lucide-react-native";
import { Chips, LinkButton, Meta, moneyColor } from "./ui";
import { MoneyField } from "./MoneyField";
import { useTheme } from "./theme";
import { FONT } from "./fonts";
import { useTourPart } from "./Tour";
import { money } from "@/lib/finance";
import {
  FRESH_EDIT, SUGGEST_DELAY_MS, chargeAmount, chargeProblem, chargeBody, chargeMovement, mayAsk, movementChoices, plusCharge, suggestPath, type ChargeEdit, type Suggestion,
} from "@/lib/charges";
import { useSession } from "@/lib/session";

export type ChargeInput = {
  /** The account the money leaves. */
  accountId: string;
  toAccountId?: string;
  /** The amount being paid, as typed. */
  amount: string;
  currency?: string;
  /** False while the form is closed. */
  open?: boolean;
  /** Which item the form is for (a payment, a request): what was typed for one is never kept for the next. */
  itemKey?: string;
};

export type ChargeBody = { charge?: string; charge_movement?: string };

export type ChargeState = {
  /** The charge to send, "" when none. */
  amount: string;
  movement: string;
  /** For a body being built: the two keys or nothing at all. Use `ready()` when saving. */
  body: ChargeBody;
  /** Resolves with the body to send once the worked-out charge has come back (or failed, or about 5 seconds have passed). */
  ready: () => Promise<ChargeBody>;
  edit: ChargeEdit;
  setEdit: (e: ChargeEdit) => void;
  suggestion: Suggestion | null;
  /** The suggestion for what is typed now hasn't come back yet. */
  checking: boolean;
  /** The charge could not be worked out: the person is told, and may add one by hand. */
  unworked: boolean;
  paid: string;
  currency: string;
  toAccountId?: string;
  /** Whether to show the line at all. */
  shows: boolean;
};

const READY_WAIT_MS = 5000;
const POLL_MS = 100;

/** The charge for money leaving `accountId`, kept up to date while the form is filled in. */
export function useCharge(input: ChargeInput): ChargeState {
  const { call } = useSession();
  const { accountId, toAccountId, amount, open = true, itemKey = "" } = input;
  // What was typed, removed or chosen belongs to one item, account pair and opening of the form.
  const scope = `${itemKey}|${accountId}|${toAccountId || ""}|${open}`;
  const [kept, setKept] = useState<{ scope: string; edit: ChargeEdit }>({ scope, edit: FRESH_EDIT });
  const edit = kept.scope === scope ? kept.edit : FRESH_EDIT;
  const setEdit = (e: ChargeEdit) => setKept({ scope, edit: e });
  const [answer, setAnswer] = useState<{ key: string; s: Suggestion | null; failed: boolean } | null>(null);
  const [gaveUp, setGaveUp] = useState<string | null>(null);
  const seq = useRef(0);
  const ask = open && mayAsk(accountId, amount);
  const key = `${accountId}|${toAccountId || ""}|${amount.trim()}|${edit.movement}`;

  // A change of item, account or opening starts clean, so going back to an earlier one never brings its choice back.
  useEffect(() => {
    setKept((k) => (k.scope === scope ? k : { scope, edit: FRESH_EDIT }));
    setAnswer(null);
    setGaveUp(null);
  }, [scope]);

  useEffect(() => {
    if (!ask) {
      seq.current += 1;
      return;
    }
    const mine = ++seq.current;
    const timer = setTimeout(() => {
      call<Suggestion>(suggestPath({ accountId, toAccountId, amount, movement: edit.movement })).then(
        (s) => { if (mine === seq.current) setAnswer({ key, s, failed: false }); },
        // A failed request keeps the last answer, so what was typed stays.
        () => { if (mine === seq.current) setAnswer((prev) => ({ key, s: prev?.s ?? null, failed: true })); },
      );
    }, SUGGEST_DELAY_MS);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ask, key]);
  useEffect(() => () => { seq.current += 1; }, []);

  const fresh = ask && answer?.key === key;
  // Right after a change the old answer is for another amount: a typed charge stands, the worked-out one waits for its answer.
  const known = ask ? answer?.s ?? null : null;
  const usable = edit.mode === "typed" ? known : fresh && !answer?.failed ? known : null;
  const charge = ask ? chargeAmount(edit, usable) : "";
  const movement = ask ? chargeMovement(edit, known) : "";
  const body = chargeBody(charge, movement);
  const checking = ask && !fresh && edit.mode === "auto";
  const unworked = ask && edit.mode === "auto" && ((fresh && Boolean(answer?.failed)) || gaveUp === key);

  // Saving waits (briefly) for the answer, so a quick tap never records the money without its charge.
  const latest = useRef({ body, checking, key, typed: edit.mode === "typed" ? edit.typed : "" });
  latest.current = { body, checking, key, typed: edit.mode === "typed" ? edit.typed : "" };
  const ready = async (): Promise<ChargeBody> => {
    // A half-written charge such as "5." is said, never quietly dropped.
    if (chargeProblem(latest.current.typed)) throw new Error(chargeProblem(latest.current.typed) as string);
    const start = Date.now();
    while (latest.current.checking && Date.now() - start < READY_WAIT_MS) await new Promise((r) => setTimeout(r, POLL_MS));
    if (latest.current.checking) setGaveUp(latest.current.key);
    if (chargeProblem(latest.current.typed)) throw new Error(chargeProblem(latest.current.typed) as string);
    return latest.current.body;
  };
  return {
    amount: charge, movement, body, ready, edit, setEdit, suggestion: known, checking, unworked,
    paid: amount, currency: known?.currency || input.currency || "", toAccountId, shows: ask && Boolean(known?.applies),
  };
}

const iconButton = { minWidth: 44, minHeight: 44, alignItems: "center", justifyContent: "center" } as const;

/** The line itself. Shows nothing where no charge applies. */
export function ChargeLine({ c }: { c: ChargeState }) {
  const { colors } = useTheme();
  const node = useTourPart("field:Charge");
  const [editing, setEditing] = useState(false);
  const s = c.suggestion;
  useEffect(() => { if (!c.shows) setEditing(false); }, [c.shows]);
  if (!c.shows || !s) return c.unworked ? <Meta style={{ marginBottom: 12 }}>Charge not worked out. Check whether there is one.</Meta> : null;
  const choices = movementChoices(s, c.toAccountId);
  const out = c.currency ? `${c.currency} ` : "";
  const total = c.amount ? money(plusCharge(c.paid, c.amount), c.currency) : "";

  return (
    <View ref={node} collapsable={false} style={{ marginBottom: 12 }}>
      {choices.length ? (
        <View style={{ marginBottom: 6 }}>
          <Meta style={{ marginBottom: 2 }}>What kind of payment</Meta>
          <Chips label="What kind of payment" value={chargeMovement(c.edit, s)} options={choices.map((m) => ({ id: m.key, label: m.label }))}
            onChange={(v) => c.setEdit({ ...c.edit, movement: v })} />
        </View>
      ) : null}
      {editing ? (
        <>
          <MoneyField label={`Charge${c.currency ? ` (${c.currency})` : ""}`} value={c.edit.mode === "typed" ? c.edit.typed : c.amount}
            onChangeText={(v) => c.setEdit({ ...c.edit, mode: "typed", typed: v })} autoFocus />
          {chargeProblem(c.edit.typed) ? <Meta style={{ color: colors.danger }}>{chargeProblem(c.edit.typed)}</Meta> : null}
          <LinkButton label="Done" onPress={() => { if (!chargeProblem(c.edit.typed)) setEditing(false); }} />
        </>
      ) : c.amount ? (
        <View style={{ flexDirection: "row", alignItems: "center" }}>
          <View style={{ flex: 1 }} accessible accessibilityLabel={`Charge ${out}${c.amount}, ${total} leaves in all`}>
            <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 15 }}>
              {"Charge "}
              <Text style={{ color: moneyColor(colors, "out") }}>{`\u2212${money(c.amount, c.currency)}`}</Text>
            </Text>
            <Meta>{`${total} leaves in all${s.provider ? ` · ${s.provider}` : ""}`}</Meta>
            {s.checked === false && c.edit.mode === "auto" ? <Meta>Check this: it may not be up to date.</Meta> : null}
          </View>
          <Pressable accessibilityRole="button" accessibilityLabel="Change the charge" hitSlop={4} style={iconButton}
            onPress={() => { c.setEdit({ ...c.edit, mode: "typed", typed: c.amount }); setEditing(true); }}>
            <Pencil size={18} color={colors["text-secondary"]} />
          </Pressable>
          <Pressable accessibilityRole="button" accessibilityLabel="Remove the charge" hitSlop={4} style={iconButton}
            onPress={() => c.setEdit({ ...c.edit, mode: "removed", typed: "" })}>
            <X size={18} color={colors["text-secondary"]} />
          </Pressable>
        </View>
      ) : c.checking ? (
        <Meta>Checking the charge…</Meta>
      ) : c.unworked ? (
        <>
          <Meta>Charge not worked out. Check whether there is one.</Meta>
          <LinkButton label="Add a charge" onPress={() => { c.setEdit({ ...c.edit, mode: "typed", typed: "" }); setEditing(true); }} />
        </>
      ) : (
        <LinkButton label="Add a charge" onPress={() => { c.setEdit({ ...c.edit, mode: "typed", typed: "" }); setEditing(true); }} />
      )}
    </View>
  );
}
