import { useEffect, useState } from "react";
import { View } from "react-native";
import { Body, Dropdown, Meta, PrimaryButton, Sheet, useToast } from "./ui";
import { errorText } from "@/lib/api";
import type { Entity } from "@/lib/finance";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { places } from "@/lib/accounts";

type Accounts = { accounts: import("@/lib/finance").Account[] };

/** The book and account a deal's money goes through. A family deal uses a family book; a private one, its owner's own book. */
export function BookPicker({ ownership, entityId, accountId, currency, onChange }: { ownership: "private" | "family"; entityId: string; accountId: string; currency?: string; onChange: (entityId: string, accountId: string) => void }) {
  const books = useApi<Entity[]>("/finance/entities/");
  const detail = useApi<Accounts>(entityId ? `/finance/entities/${entityId}/` : null);
  // Places that hold money (not a multi-account itself), in the deal's currency: the server refuses the others.
  const usable = places(detail.data?.accounts || []).filter((a) => !currency || a.currency === currency);
  const mine = (books.data || []).filter((b) => Boolean(b.personal) === (ownership === "private") && (b.access.manage || b.access.keeper));
  return (
    <View style={{ gap: 8 }}>
      <Dropdown label="Book" value={entityId} placeholder="Choose a book" onChange={(v) => onChange(v, "")} options={mine.map((b) => ({ id: b.id, label: b.name }))} />
      {entityId ? <Dropdown label="Account" value={accountId} placeholder="Choose an account" onChange={(v) => onChange(entityId, v)} options={usable.map((a) => ({ id: a.id, label: a.name }))} /> : null}
      {!books.loading && !mine.length ? <Meta>{ownership === "private" ? "You have no book of your own to use yet." : "There is no family book you can use yet."}</Meta> : null}
    </View>
  );
}

/** Which book and account a deal's money goes through: before any money is recorded, or when it came to a new owner. */
export function ChooseBookSheet({ open, dealId, ownership, hasMoney, currency, onClose, onDone }: { open: boolean; dealId: string; ownership: "private" | "family"; hasMoney: boolean; currency?: string; onClose: () => void; onDone: () => Promise<void> | void }) {
  const { call } = useSession();
  const toast = useToast();
  const [entity, setEntity] = useState("");
  const [account, setAccount] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { if (open) { setEntity(""); setAccount(""); setError(null); } }, [open]);
  async function save() {
    if (!entity || !account) return setError("Choose a book and an account.");
    setBusy(true);
    setError(null);
    try {
      await call(`/deals/${dealId}/`, { method: "PATCH", body: JSON.stringify({ entity_id: entity, account_id: account }) });
      toast("Saved.");
      onClose();
      await onDone();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet open={open} title="Choose the book" onClose={onClose}>
      <View style={{ paddingBottom: 8, gap: 10 }}>
        <Body tone="secondary">{hasMoney ? "This deal came to you with money in it. Choose the book and account it uses now." : "Choose the book and account this deal's money goes through."}</Body>
        <BookPicker ownership={ownership} entityId={entity} accountId={account} currency={currency} onChange={(e, a) => { setEntity(e); setAccount(a); }} />
        {error ? <Body tone="danger">{error}</Body> : null}
        <PrimaryButton label="Save" onPress={() => void save()} busy={busy} />
      </View>
    </Sheet>
  );
}
