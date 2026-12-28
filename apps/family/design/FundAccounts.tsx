/**
 * A book's accounts: one line each, and who holds what. The person who keeps one can hand it over.
 */
import { useState } from "react";
import { View } from "react-native";
import { ArrowRightLeft, Banknote, Star } from "lucide-react-native";
import { ActionSheet, Empty, Meta, Row, Rows, SectionHead, useToast, type SheetAction } from "./ui";
import { AddAccountSheet, HandOverSheet } from "./AccountForms";
import { EyeButton } from "./HiddenAmounts";
import { errorText } from "@/lib/api";
import { labelFor } from "@/lib/format";
import { money, type Account, type Book } from "@/lib/finance";
import { useSession } from "@/lib/session";

type Hidden = { shown: boolean; toggle: () => void; mask: (text: string) => string };

export function FundAccounts({ book: b, base, hidden, onChanged }: { book: Book; base: string; hidden: Hidden; onChanged: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const [adding, setAdding] = useState(false);
  const [menu, setMenu] = useState<Account | null>(null);
  const [handing, setHanding] = useState<Account | null>(null);
  const manages = b.access.manage && !b.access.minor;
  const add = manages ? { label: "Add", onPress: () => setAdding(true) } : undefined;

  const run = (work: Promise<unknown>, done: string) => void work.then(() => { toast(done); onChanged(); }, (e) => toast(errorText(e)));

  function actionsFor(a: Account): SheetAction[] {
    const active = a.status === "active";
    return [
      ...(manages && !b.personal && active && a.id !== b.default_account_id ? [{ label: "Make this the default", icon: Star, hint: "Money requests are paid from it",
        onPress: () => run(call(`${base}/roles/`, { method: "PUT", body: JSON.stringify({ default_account_id: a.id }) }), `${a.name} is now the default`) }] : []),
      ...(a.is_mine && active && !a.handover ? [{ label: "Hand it over", icon: ArrowRightLeft, onPress: () => setHanding(a) }] : []),
    ];
  }

  const line = (a: Account) => {
    const isDefault = !b.personal && a.id === b.default_account_id;
    const keeper = b.personal ? null : a.keeper ? (a.is_mine ? "You keep it" : `Kept by ${a.keeper.name}`) : "No keeper yet";
    const changing = !a.handover ? null : a.handover.immediate ? "Balance not confirmed yet" : `Waiting for ${a.handover.to} to confirm`;
    return (
      <Row key={a.id} icon={isDefault ? Star : Banknote} title={a.name}
        meta={[isDefault ? "Default for payments" : null, keeper, labelFor(a.account_type), a.institution_name !== a.name ? a.institution_name : null, a.masked_reference,
          changing, a.status !== "active" ? labelFor(a.status) : null].filter(Boolean).join(" · ")}
        aside={a.balance === null ? undefined : hidden.mask(money(a.balance, a.currency))}
        onPress={actionsFor(a).length ? () => setMenu(a) : undefined}
        accessibilityLabel={`${a.name}${isDefault ? ", default for payments" : ""}${a.balance === null || hidden.shown ? "" : ", balance hidden"}`} />
    );
  };

  return (
    <>
      <SectionHead title="Accounts" aside={!b.accounts.length ? undefined : b.month || b.access.minor ? b.accounts.length : <EyeButton shown={hidden.shown} onToggle={hidden.toggle} />} action={add} />
      {b.accounts.length ? (
        <Rows>{b.accounts.map(line)}</Rows>
      ) : (
        <Empty icon={Banknote}>{manages ? "No accounts yet. Add the bank account, mobile money or cash box this money is kept in." : "No accounts yet."}</Empty>
      )}
      {(b.holders || []).length > 1 ? (
        <>
          <SectionHead title="Who holds what" />
          <Rows>
            {(b.holders || []).map((h) => (
              <Row key={h.id || "none"} strong={false} title={h.name || "No keeper yet"} meta={h.accounts.map((a) => a.name).join(", ")}
                aside={hidden.mask(h.totals.map((t) => money(t.amount, t.currency)).join(" · "))} />
            ))}
          </Rows>
        </>
      ) : null}
      {b.counts?.waiting_for_keepers ? (
        <View style={{ marginTop: 8 }}><Meta>{`${b.counts.waiting_for_keepers} ${b.counts.waiting_for_keepers === 1 ? "record is" : "records are"} waiting for a keeper to confirm.`}</Meta></View>
      ) : null}

      <ActionSheet open={Boolean(menu)} title={menu?.name || ""} onClose={() => setMenu(null)} actions={menu ? actionsFor(menu) : []} />
      <AddAccountSheet open={adding} base={base} personal={b.personal} currency={b.primary_currency} onClose={() => setAdding(false)} onDone={onChanged} />
      <HandOverSheet account={handing} base={base} onClose={() => setHanding(null)} onDone={onChanged} />
    </>
  );
}
