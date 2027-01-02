/**
 * A book's accounts: one line each, a multi-account opening to its
 * places, and who holds what. The person who keeps one can hand it over, or keep it in more than one place.
 */
import { useState } from "react";
import { View } from "react-native";
import { ArrowRightLeft, Banknote, ChevronDown, ChevronUp, Layers, Plus, Star, X } from "lucide-react-native";
import { ActionSheet, Empty, Meta, Row, Rows, SectionHead, useToast, type SheetAction } from "./ui";
import { FormSheet } from "./forms";
import { AddAccountSheet, AddPlaceSheet, HandOverSheet } from "./AccountForms";
import { EyeButton } from "./HiddenAmounts";
import { errorText } from "@/lib/api";
import { labelFor } from "@/lib/format";
import { keptWords } from "@/lib/accounts";
import { providerKind } from "@/lib/charges";
import { BankCharges } from "./BankCharges";
import { money, type Account, type Book } from "@/lib/finance";
import { useSession } from "@/lib/session";

type Hidden = { shown: boolean; toggle: () => void; mask: (text: string) => string };

export function FundAccounts({ book: b, base, hidden, onChanged }: { book: Book; base: string; hidden: Hidden; onChanged: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const [menu, setMenu] = useState<{ account: Account; parent?: Account } | null>(null);
  const [placeIn, setPlaceIn] = useState<Account | null>(null);
  const [handing, setHanding] = useState<Account | null>(null);
  const [splitting, setSplitting] = useState<Account | null>(null);
  const [renaming, setRenaming] = useState<Account | null>(null);
  const [charging, setCharging] = useState<Account | null>(null);
  const manages = b.access.manage && !b.access.minor;
  const add = manages ? { label: "Add", onPress: () => setAdding(true) } : undefined;

  const run = (work: Promise<unknown>, done: string) => void work.then(() => { toast(done); onChanged(); }, (e) => toast(errorText(e)));
  const patch = (a: Account, body: Record<string, unknown>) => call(`${base}/accounts/${a.id}/`, { method: "PATCH", body: JSON.stringify(body) });

  function actionsFor({ account: a, parent }: { account: Account; parent?: Account }): SheetAction[] {
    const active = a.status === "active";
    const banks: SheetAction[] = a.may_move && active && (providerKind(a.account_type) || a.provider_id) ? [{ label: "Bank and charges", icon: Banknote, hint: "Which bank or network, and what it charges", onPress: () => setCharging(a) }] : [];
    if (parent) {
      return a.may_move && active ? [
        { label: "Rename it", onPress: () => setRenaming(a) },
        ...banks,
        { label: "Close this place", icon: X, destructive: true, hint: "Its balance must be zero", onPress: () => run(patch(a, { status: "closed" }), "Closed") },
      ] : [];
    }
    return [
      ...banks,
      ...(manages && !b.personal && active && a.id !== b.default_account_id ? [{ label: "Make this the default", icon: Star, hint: "Money requests are paid from it",
        onPress: () => run(call(`${base}/roles/`, { method: "PUT", body: JSON.stringify({ default_account_id: a.id }) }), `${a.name} is now the default`) }] : []),
      ...(a.may_move && active && a.account_type === "multi" ? [{ label: "Add a place", icon: Plus, onPress: () => setPlaceIn(a) }] : []),
      ...(a.may_move && active && ["cash", "bank", "savings", "mobile_money", "other"].includes(a.account_type)
        ? [{ label: "Make it a multi-account", icon: Layers, hint: "For money kept in more than one place", onPress: () => setSplitting(a) }] : []),
      ...(a.is_mine && !a.held_by && active && !a.handover ? [{ label: "Hand it over", icon: ArrowRightLeft, onPress: () => setHanding(a) }] : []),
    ];
  }

  const line = (a: Account, parent?: Account) => {
    const isDefault = !b.personal && !parent && a.id === b.default_account_id;
    const multi = a.account_type === "multi";
    const inside = (a.places || []).filter((p) => p.status !== "closed");
    const can = actionsFor({ account: a, parent }).length > 0;
    const keeper = b.personal || parent ? null : keptWords(a);
    const changing = !a.handover ? null : a.handover.immediate ? "Balance not confirmed yet" : `Waiting for ${a.handover.to} to confirm`;
    return (
      <Row key={a.id} icon={multi ? Layers : isDefault ? Star : Banknote} strong={!parent} title={parent ? `  ${a.name}` : a.name}
        meta={[isDefault ? "Default for payments" : null, keeper, multi ? `${inside.length} ${inside.length === 1 ? "place" : "places"}` : labelFor(a.account_type),
          a.institution_name !== a.name ? a.institution_name : null, a.masked_reference, changing, a.status !== "active" ? labelFor(a.status) : null].filter(Boolean).join(" · ")}
        aside={a.balance === null ? undefined : hidden.mask(money(a.balance, a.currency))}
        onPress={multi ? () => setOpen(open === a.id ? null : a.id) : can ? () => setMenu({ account: a, parent }) : undefined}
        accessibilityLabel={`${a.name}${isDefault ? ", default for payments" : ""}${multi ? `, ${inside.length} place${inside.length === 1 ? "" : "s"}, ${open === a.id ? "shown" : "tap to see them"}` : ""}${a.balance === null || hidden.shown ? "" : ", balance hidden"}`} />
    );
  };

  return (
    <>
      <SectionHead title="Accounts" aside={!b.accounts.length ? undefined : b.month || b.access.minor ? b.accounts.length : <EyeButton shown={hidden.shown} onToggle={hidden.toggle} />} action={add} />
      {b.accounts.length ? (
        <Rows>
          {b.accounts.flatMap((a) => [
            line(a),
            ...(open === a.id ? (a.places || []).map((p) => line(p, a)) : []),
            ...(open === a.id && actionsFor({ account: a }).length
              ? [<Row key={`${a.id}-more`} icon={open === a.id ? ChevronUp : ChevronDown} strong={false} title={`Change ${a.name}`} onPress={() => setMenu({ account: a })} />] : []),
          ])}
        </Rows>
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

      <ActionSheet open={Boolean(menu)} title={menu?.account.name || ""} onClose={() => setMenu(null)} actions={menu ? actionsFor(menu) : []} />
      <AddAccountSheet open={adding} base={base} personal={b.personal} currency={b.primary_currency} onClose={() => setAdding(false)} onDone={onChanged} />
      <AddPlaceSheet account={placeIn} base={base} onClose={() => setPlaceIn(null)} onDone={onChanged} />
      <BankCharges account={charging} base={base} onClose={() => setCharging(null)} onDone={onChanged} />
      <HandOverSheet account={handing} base={base} onClose={() => setHanding(null)} onDone={onChanged} />
      <FormSheet open={Boolean(splitting)} title="Make it a multi-account" submitLabel="Continue"
        intro={splitting ? `What's in ${splitting.name} now becomes its first place.` : undefined}
        fields={[{ name: "place", label: "Name of the first place", initial: splitting ? splitting.institution_name || labelFor(splitting.account_type) : "", required: true }]}
        onClose={() => setSplitting(null)}
        onSubmit={async (v) => {
          if (!splitting) return;
          await call(`/finance/accounts/${splitting.id}/make-multi/`, { method: "POST", body: JSON.stringify({ place_name: v.place }) });
          toast("Now add its other places");
          onChanged();
        }} />
      <FormSheet open={Boolean(renaming)} title="Rename this place" submitLabel="Save" fields={[{ name: "name", label: "Name", initial: renaming?.name || "", required: true }]}
        onClose={() => setRenaming(null)}
        onSubmit={async (v) => {
          if (!renaming) return;
          await patch(renaming, { name: v.name });
          onChanged();
        }} />
    </>
  );
}
