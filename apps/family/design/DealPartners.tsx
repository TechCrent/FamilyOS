import { useEffect, useState } from "react";
import { View } from "react-native";
import { UserRound } from "lucide-react-native";
import { ActionSheet, Body, Dropdown, Empty, Meta, PrimaryButton, Row, Rows, SecondaryButton, Sheet, TextField, useToast } from "./ui";
import { ReasonSheet } from "./forms";
import { errorText } from "@/lib/api";
import { amountText, dealCan, partnerStatus, percentProblem, type DealDetail, type DealPartner, type PartnerDraft } from "@/lib/deals";
import type { Member } from "@/lib/people";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import type { useHiddenAmounts } from "./HiddenAmounts";

/** Add a partner: someone in the family (they are asked to say yes), or a name only. The percentage is asked only when the split is agreed. */
export function PartnerSheet({ open, title, needPercent, taken, initial, nameOnly, percentOnly, onClose, onSave }: {
  open: boolean; title: string; needPercent: boolean; taken?: string[]; initial?: PartnerDraft | null; nameOnly?: boolean; percentOnly?: boolean; onClose: () => void; onSave: (p: PartnerDraft) => Promise<void> | void;
}) {
  const members = useApi<Member[]>(open && !nameOnly && !percentOnly ? "/families/members/?with_generation=false" : null);
  const [person, setPerson] = useState("");
  const [name, setName] = useState("");
  const [percent, setPercent] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open) { setPerson(initial?.person_id || ""); setName(initial?.name || ""); setPercent(initial?.percent || ""); setError(null); }
  }, [open, initial]);
  const choices = (members.data || []).filter((m) => !m.is_deceased && !(taken || []).includes(m.person_id)).map((m) => ({ id: m.person_id, label: m.display_name }));
  async function save() {
    if (!percentOnly && !nameOnly && !person && !name.trim()) return setError("Choose someone in the family, or type a name.");
    if (nameOnly && !percentOnly && !name.trim()) return setError("Type the partner's name.");
    const problem = needPercent && percent.trim() ? percentProblem([percent]) : null;
    if (problem) return setError(problem);
    setBusy(true);
    setError(null);
    try {
      await onSave({ key: initial?.key || String(Date.now()), person_id: person, name: person ? "" : name, percent });
      onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet open={open} title={title} onClose={onClose}>
      <View style={{ paddingBottom: 8 }}>
        {!nameOnly && !percentOnly ? (
          <>
            <Meta style={{ marginBottom: 6 }}>Someone in the family</Meta>
            <Dropdown label="Someone in the family" value={person} onChange={(v) => { setPerson(v); setName(""); }} placeholder="Choose a family member" options={choices} />
            <Meta style={{ marginVertical: 8 }}>Or someone outside, by name</Meta>
          </>
        ) : null}
        {percentOnly ? null : !person ? <TextField label="Name" value={name} onChangeText={setName} /> : <Body tone="secondary" style={{ marginBottom: 12 }}>They are asked to say yes.</Body>}
        {needPercent ? <TextField label="Their share of the profit (%)" hint="Optional for now." value={percent} onChangeText={setPercent} keyboardType="decimal-pad" /> : null}
        {error ? <Body tone="danger">{error}</Body> : null}
        <PrimaryButton label="Save" onPress={() => void save()} busy={busy} />
      </View>
    </Sheet>
  );
}

/** The Partners page: each partner and where they stand, with add, edit and remove from the server's `can`. */
export function PartnersPage({ d, eye, reload }: { d: DealDetail; eye: ReturnType<typeof useHiddenAmounts>; reload: () => Promise<void> | void }) {
  const { call } = useSession();
  const toast = useToast();
  const [menu, setMenu] = useState<DealPartner | null>(null);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<DealPartner | null>(null);
  const [removing, setRemoving] = useState<DealPartner | null>(null);
  const closing = d.status === "closing";
  const needPercent = d.profit_split === "agreed" || d.loss_split === "agreed";
  const canEdit = dealCan(d, "add_partner");
  const base = `/deals/${d.id}/partners/`;
  const draft = (p: DealPartner): PartnerDraft => ({ key: p.id, person_id: "", name: p.name, percent: p.percent || "" });
  return (
    <>
      {d.partners.length ? (
        <Rows>
          {d.partners.map((p) => {
            const st = partnerStatus(p, closing);
            return (
              <Row key={p.id} icon={UserRound} title={p.name + (p.mine ? " (you)" : "")}
                meta={[p.ours ? "Our side" : p.family ? "In the family" : "Outside the family", p.percent ? `${p.percent}%` : null, `put in ${p.put_in === null ? "Hidden" : eye.mask(amountText(p.put_in, d.currency))}`].filter(Boolean).join(" · ")}
                status={st} onPress={canEdit && !p.ours ? () => setMenu(p) : undefined} arrow={canEdit && !p.ours} />
            );
          })}
        </Rows>
      ) : <Empty icon={UserRound}>No partners yet.</Empty>}
      {d.disputes?.length ? <View style={{ marginTop: 12, gap: 6 }}>{d.disputes.map((x, i) => <Body key={i} tone="secondary">{`${x.partner} says: ${x.note}`}</Body>)}</View> : null}
      {canEdit ? <View style={{ marginTop: 12 }}><SecondaryButton label="Add a partner" onPress={() => setAdding(true)} /></View> : null}
      <PartnerSheet open={adding} title="Add a partner" needPercent={needPercent} taken={d.partners.map((p) => p.person_id || "")} onClose={() => setAdding(false)}
        onSave={async (p) => {
          await call(base, { method: "POST", body: JSON.stringify({ ...(p.person_id ? { person_id: p.person_id } : { name: p.name.trim() }), ...(p.percent.trim() ? { percent: p.percent.trim() } : {}) }) });
          toast(p.person_id ? "Added. They are asked to say yes." : "Added.");
          await reload();
        }} />
      <PartnerSheet open={Boolean(editing)} title={`Change ${editing?.name || "the partner"}`} needPercent initial={editing ? draft(editing) : null} nameOnly={Boolean(editing && !editing.family)} percentOnly={Boolean(editing?.family)} onClose={() => setEditing(null)}
        onSave={async (p) => {
          if (!editing) return;
          await call(`${base}${editing.id}/`, { method: "PATCH", body: JSON.stringify({ percent: p.percent.trim() || null, ...(editing.family ? {} : { name: p.name.trim() }) }) });
          toast("Saved.");
          await reload();
        }} />
      <ActionSheet open={Boolean(menu)} title={menu?.name || ""} onClose={() => setMenu(null)}
        actions={menu ? [{ label: "Change", onPress: () => setEditing(menu) }, { label: "Remove", destructive: true, onPress: () => setRemoving(menu) }] : []} />
      <ReasonSheet open={Boolean(removing)} title={`Remove ${removing?.name || "the partner"}?`} intro="They are taken out of the deal. Nothing else changes." prompt="Note (optional)" required={false} submitLabel="Remove" destructive
        onClose={() => setRemoving(null)}
        onSubmit={async () => {
          if (!removing) return;
          await call(`${base}${removing.id}/`, { method: "DELETE" });
          toast("Removed.");
          await reload();
        }} />
    </>
  );
}
