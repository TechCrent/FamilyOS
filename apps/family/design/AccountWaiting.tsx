/**
 * What waits for a keeper's yes: money recorded in, or moved to, an
 * account they keep, and accounts being handed to them. Used on Finance and on the fund itself.
 */
import { useState } from "react";
import { Banknote, CircleCheck, KeyRound, X } from "lucide-react-native";
import { ActionSheet, Row, Rows, SectionHead, useToast } from "./ui";
import { ReasonSheet } from "./forms";
import { CountSheet } from "./AccountForms";
import { errorText } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { money, type Handover, type WaitingTx } from "@/lib/finance";
import { useSession } from "@/lib/session";
import { chargeNote } from "@/lib/charges";

export function MoneyToConfirm({ rows, showFund, onChanged }: { rows: WaitingTx[]; showFund?: boolean; onChanged: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const [menu, setMenu] = useState<WaitingTx | null>(null);
  const [refusing, setRefusing] = useState<WaitingTx | null>(null);
  if (!rows.length) return null;
  const answer = (t: WaitingTx, body: Record<string, unknown>) =>
    call(`/finance/entities/${t.entity_id}/transactions/${t.id}/`, { method: "POST", body: JSON.stringify(body) });
  const where = (t: WaitingTx) => t.to_account || t.account;
  return (
    <>
      <SectionHead title="Money to confirm" aside={rows.length} />
      <Rows>
        {rows.map((t) => (
          <Row key={t.id} icon={Banknote} title={`${money(t.amount, t.currency)}: ${t.description}`}
            meta={[showFund ? t.fund : null, t.kind === "expense" ? `out of ${where(t)}` : `into ${where(t)}`, t.by ? `from ${t.by}` : null, formatDate(t.date), t.charge ? chargeNote(t.charge.amount, t.currency) : null].filter(Boolean).join(" · ")}
            onPress={() => setMenu(t)} accessibilityLabel={`${money(t.amount, t.currency)}, ${t.description}. Tap to confirm or decline.`} />
        ))}
      </Rows>
      <ActionSheet open={Boolean(menu)} title={menu ? `${money(menu.amount, menu.currency)}: ${menu.description}` : ""} onClose={() => setMenu(null)}
        actions={menu ? [
          { label: menu.kind === "expense" ? "Yes, it was paid" : "Yes, it arrived", icon: CircleCheck, onPress: () => {
            void answer(menu, { action: "confirm" }).then(() => { toast("Confirmed"); onChanged(); }, (e) => toast(errorText(e)));
          } },
          ...(menu.actions.decline ? [{ label: menu.kind === "expense" ? "No, it wasn't" : "No, it hasn't arrived", icon: X, destructive: true, onPress: () => setRefusing(menu) }] : []),
        ] : []} />
      <ReasonSheet open={Boolean(refusing)} title="Not confirmed" prompt="What should they know?" submitLabel="Send" destructive onClose={() => setRefusing(null)}
        onSubmit={async (reason) => {
          if (!refusing) return;
          await answer(refusing, { action: "decline", reason });
          toast("They've been told");
          onChanged();
        }} />
    </>
  );
}

export function Handovers({ rows, showFund, onChanged }: { rows: Handover[]; showFund?: boolean; onChanged: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const [menu, setMenu] = useState<Handover | null>(null);
  const [counting, setCounting] = useState<Handover | null>(null);
  const [refusing, setRefusing] = useState<Handover | null>(null);
  if (!rows.length) return null;
  const end = (h: Handover, action: "decline" | "cancel", reason = "") =>
    call(`/finance/handovers/${h.id}/`, { method: "POST", body: JSON.stringify({ action, reason }) });
  const about = (h: Handover) => h.can_cancel ? `Waiting for ${h.to} to confirm` : h.immediate ? "Check how much is in it" : `${h.from} is handing it to you`;
  return (
    <>
      <SectionHead title="Accounts changing hands" aside={rows.length} />
      <Rows>
        {rows.map((h) => (
          <Row key={h.id} icon={KeyRound} title={h.account} meta={[showFund ? h.fund : null, about(h), h.reason].filter(Boolean).join(" · ")}
            onPress={() => setMenu(h)} accessibilityLabel={`${h.account}. ${about(h)}. Tap for options.`} />
        ))}
      </Rows>
      <ActionSheet open={Boolean(menu)} title={menu?.account || ""} onClose={() => setMenu(null)}
        actions={menu ? [
          ...(menu.can_confirm ? [{ label: "Count and confirm", icon: CircleCheck, onPress: () => setCounting(menu) }] : []),
          ...(menu.can_decline ? [{ label: "I won't keep it", icon: X, destructive: true, onPress: () => setRefusing(menu) }] : []),
          ...(menu.can_cancel ? [{ label: "Stop handing it over", icon: X, destructive: true, onPress: () => {
            void end(menu, "cancel").then(() => { toast("Stopped. You still keep it"); onChanged(); }, (e) => toast(errorText(e)));
          } }] : []),
        ] : []} />
      <CountSheet handover={counting} onClose={() => setCounting(null)} onDone={onChanged} />
      <ReasonSheet open={Boolean(refusing)} title="I won't keep it" prompt="Why?" submitLabel="Send" destructive onClose={() => setRefusing(null)}
        onSubmit={async (reason) => {
          if (!refusing) return;
          await end(refusing, "decline", reason);
          toast("They've been told");
          onChanged();
        }} />
    </>
  );
}
