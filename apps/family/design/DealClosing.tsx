import { useEffect, useState } from "react";
import { View } from "react-native";
import { Body, Dropdown, Meta, PrimaryButton, Row, Rows, SecondaryButton, Sheet, useToast } from "./ui";
import { ReasonSheet } from "./forms";
import { errorText } from "@/lib/api";
import { amountText, dealCan, proofChoices, signTone, toned, type ClosingFigures, type DealDetail } from "@/lib/deals";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

/** What each side put in, gets back, and gained or lost (green or red, with its sign). `mask` hides them on a page; the sheets where
 * someone answers show them. A null amount is "Hidden". */
export function Figures({ figures, currency, mask }: { figures: ClosingFigures; currency: string; mask?: { shown: boolean; mask: (t: string) => string } }) {
  const say = (t: string) => (mask ? mask.mask(t) : t);
  const tone = (v: string | null) => (mask && !mask.shown ? "move" : signTone(v));
  const plain = (v: string | null) => (v === null ? "Hidden" : say(amountText(v, currency)));
  const gained = (v: string | null) => (v === null ? "Hidden" : say(toned(v, currency, signTone(v))));
  return (
    <View style={{ gap: 8 }}>
      <Rows>
        {figures.sides.map((s) => (
          <Row key={s.partner_id} title={s.name} arrow={false} aside={gained(s.share)} asideTone={tone(s.share)}
            meta={`put in ${plain(s.put_in)} · gets ${plain(s.gets)}`} />
        ))}
        <Row title={mask && !mask.shown ? "Profit or loss" : Number(figures.profit) < 0 ? "Loss" : "Profit"} arrow={false} aside={gained(figures.profit)} asideTone={tone(figures.profit)}
          meta={`${plain(figures.put_in_total)} put in, ${plain(figures.money_back)} came back`} />
      </Rows>
    </View>
  );
}

/** Writing down the figures to close the deal. It shows what would happen; the last button does it. */
export function ProposeCloseSheet({ open, d, onClose, onDone }: { open: boolean; d: DealDetail; onClose: () => void; onDone: () => Promise<void> | void }) {
  const { call } = useSession();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const privately = d.ownership === "private";
  const others = d.partners.some((p) => !p.ours);
  useEffect(() => { if (open) setError(null); }, [open]);
  async function go() {
    setBusy(true);
    setError(null);
    try {
      await call(`/deals/${d.id}/propose-close/`, { method: "POST", body: "{}" });
      toast(privately && !others ? "The deal is closed." : "The figures are sent.");
      onClose();
      await onDone();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet open={open} title="Close the deal?" onClose={onClose}>
      <View style={{ gap: 12, paddingBottom: 8 }}>
        <Body tone="secondary">{`Record all the money that came back first.${others ? " Then each partner's share is confirmed." : ""}${privately ? "" : " An adult who isn't a partner approves the figures."}`}</Body>
        {d.if_closed_now ? <Figures figures={d.if_closed_now} currency={d.currency} /> : <Body tone="secondary">The figures are hidden from you.</Body>}
        {error ? <Body tone="danger">{error}</Body> : null}
        <PrimaryButton label={privately && !others ? "Close the deal" : "Send the figures"} onPress={() => void go()} busy={busy} />
      </View>
    </Sheet>
  );
}

/** Confirming the figures: your own share, or (the owner of a private deal) an outside partner's, with a proof document. */
export function ConfirmSheet({ open, d, onClose, onDone }: { open: boolean; d: DealDetail; onClose: () => void; onDone: () => Promise<void> | void }) {
  const { call } = useSession();
  const toast = useToast();
  const [partner, setPartner] = useState("");
  const [proof, setProof] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const mine = d.partners.some((p) => p.mine && !p.confirmed);
  const outside = d.partners.filter((p) => p.needs_proof);
  const docs = useApi<{ documents?: { document: { id: string; title: string } }[] }>(open && outside.length ? `/documents/records/Deal/${d.id}/` : null);
  useEffect(() => { if (open) { setPartner(""); setProof(""); setError(null); } }, [open]);
  const figures = d.closing?.figures || null;
  async function go(forOutside: boolean) {
    if (forOutside && (!partner || !proof)) return setError("Choose the partner and the document that proves what they agreed to.");
    setBusy(true);
    setError(null);
    try {
      await call(`/deals/${d.id}/confirm/`, { method: "POST", body: JSON.stringify(forOutside ? { partner_id: partner, proof_document_id: proof } : {}) });
      toast("Confirmed.");
      onClose();
      await onDone();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet open={open} title="Confirm the figures" onClose={onClose}>
      <View style={{ gap: 12, paddingBottom: 8 }}>
        {figures ? <Figures figures={figures} currency={d.currency} /> : <Body tone="secondary">The figures are hidden from you.</Body>}
        {mine && dealCan(d, "confirm") ? <PrimaryButton label="Yes, these are right" onPress={() => void go(false)} busy={busy} /> : null}
        {outside.length && dealCan(d, "confirm") ? (
          <View style={{ gap: 8 }}>
            <Meta>For a partner who can't confirm in the app, attach what proves they agreed. Add it under Documents first, marked Confidential.</Meta>
            <Dropdown label="Which partner?" value={partner} onChange={setPartner} options={outside.map((p) => ({ id: p.id, label: p.name }))} />
            <Dropdown label="Proof document" value={proof} onChange={setProof} placeholder="Choose a document" options={proofChoices(docs.data).map((c) => ({ id: c.id, label: c.label }))} />
            <SecondaryButton label="Confirm for them" onPress={() => void go(true)} disabled={busy} />
          </View>
        ) : null}
        {error ? <Body tone="danger">{error}</Body> : null}
      </View>
    </Sheet>
  );
}

/** "Something is wrong": the figures stay open and everyone reads why. */
export function DisputeSheet({ open, d, onClose, onDone }: { open: boolean; d: DealDetail; onClose: () => void; onDone: () => Promise<void> | void }) {
  const { call } = useSession();
  const toast = useToast();
  return (
    <ReasonSheet open={open} title="Something is wrong" intro="The deal stays open and everyone in it reads what you say." prompt="What is wrong?" submitLabel="Send" destructive onClose={onClose}
      onSubmit={async (reason) => {
        await call(`/deals/${d.id}/dispute/`, { method: "POST", body: JSON.stringify({ reason }) });
        toast("Sent.");
        await onDone();
      }} />
  );
}
