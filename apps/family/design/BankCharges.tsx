/** "Bank and charges" for one account: which bank or network it is with, and what each kind of payment costs. Kept simple: the usual charges unless changed here. */
import { useEffect, useState } from "react";
import { View } from "react-native";
import { Body, LinkButton, Meta, PrimaryButton, Row, Rows, SecondaryButton, Sheet, useToast } from "./ui";
import { ChargeSteps } from "./ChargeSteps";
import { NO_PROVIDER, ProviderPick, useProviders, type ProviderChoice } from "./ProviderPick";
import { errorText } from "@/lib/api";
import { NEW_PROVIDER, draftToRates, providerFields, providerKind, ratesProblem, ratesToDraft, stepWords, type RatesDraft } from "@/lib/charges";
import type { Account } from "@/lib/finance";
import { useSession } from "@/lib/session";

export function BankCharges({ account, base, onClose, onDone }: { account: Account | null; base: string; onClose: () => void; onDone: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const entityId = base.split("/").filter(Boolean).pop() || null;
  const { list, providers } = useProviders(entityId, Boolean(account));
  const [pick, setPick] = useState<ProviderChoice>(NO_PROVIDER);
  // What was changed is kept for each bank looked at, so going back to the first one brings its changes back.
  const [drafts, setDrafts] = useState<Record<string, RatesDraft>>({});
  const [editing, setEditing] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!account) return;
    setPick({ id: account.provider_id || "", name: account.institution_name || "" });
    setDrafts({ [account.provider_id || ""]: ratesToDraft(account.charge_rates) });
    setEditing(null);
    setError(null);
  }, [account]);
  if (!account) return null;
  const draft = drafts[pick.id] || {};
  const setDraft = (f: (d: RatesDraft) => RatesDraft) => setDrafts((all) => ({ ...all, [pick.id]: f(all[pick.id] || {}) }));
  const provider = providers.find((p) => p.id === pick.id) || null;
  const kind = provider?.kind || providerKind(account.account_type);
  const movements = kind ? list?.movements?.[kind] || [] : [];
  const usual = ratesToDraft(provider?.rates);
  const shown = (m: string) => draft[m] || usual[m] || [];
  const changed = pick.id !== (account.provider_id || "");

  async function save(rates: "keep" | "usual") {
    if (!account) return;
    const problem = rates === "keep" ? ratesProblem(draft) : null;
    if (problem) return setError(problem);
    if (pick.id === NEW_PROVIDER && !pick.name.trim()) return setError(kind === "mobile" ? "Give the network's name." : "Give the bank's name.");
    setBusy(true);
    setError(null);
    try {
      const body: Record<string, unknown> = {};
      if (changed) {
        body.provider_id = providerFields(pick.id, pick.name).provider_id ?? null;
        if (pick.name.trim()) body.institution_name = pick.name.trim();
      }
      if (rates === "usual") body.charge_rates = null;
      else if (!changed) body.charge_rates = Object.keys(draft).length ? draftToRates(draft) : null;
      else if (Object.keys(draft).length) body.charge_rates = draftToRates(draft);
      await call(`${base}/accounts/${account.id}/`, { method: "PATCH", body: JSON.stringify(body) });
      toast("Saved");
      onClose();
      onDone();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet open title={`${account.name}: bank and charges`} onClose={onClose}>
      {kind ? <ProviderPick kind={kind} providers={providers} value={pick} onChange={(c) => { setPick(c); setEditing(null); }} /> : null}
      {provider?.source ? <Meta style={{ marginBottom: 10 }}>{`From ${provider.source}${provider.checked === false ? ". Check this." : ""}`}</Meta> : null}
      {pick.id === NEW_PROVIDER ? <Meta style={{ marginBottom: 10 }}>You can set its charges once it is saved.</Meta> : null}
      {movements.length && pick.id && pick.id !== NEW_PROVIDER ? (
        editing ? (
          <>
            <Body style={{ marginBottom: 8 }}>{movements.find((m) => m.key === editing)?.label}</Body>
            <ChargeSteps steps={draft[editing] || usual[editing] || []} onChange={(s) => setDraft((d) => ({ ...d, [editing]: s }))} />
            <View style={{ flexDirection: "row", gap: 12 }}>
              <LinkButton label="Done" onPress={() => setEditing(null)} />
              <LinkButton label="Use the usual ones for this" onPress={() => { setDraft(({ [editing]: _gone, ...rest }) => rest); setEditing(null); }} />
            </View>
          </>
        ) : (
          <>
            <Meta style={{ marginBottom: 6 }}>{account.charge_rates || Object.keys(draft).length ? "Charges for this account" : "The usual charges. Tap one to change it for this account."}</Meta>
            <Rows>
              {movements.map((m) => {
                const steps = shown(m.key);
                const rows = (provider?.rates?.[m.key] && !draft[m.key] ? provider.rates[m.key] : draftToRates({ [m.key]: steps })[m.key]) || [];
                return (
                  <Row key={m.key} title={m.label} strong={false} aside={draft[m.key] ? "Changed" : undefined}
                    meta={rows.length ? rows.map((s, i) => stepWords(s, i ? String(rows[i - 1].up_to) : null)).join(" · ") : "Nothing set"}
                    onPress={() => setEditing(m.key)} />
                );
              })}
            </Rows>
          </>
        )
      ) : null}
      {error ? <Body tone="danger" style={{ marginVertical: 8 }}>{error}</Body> : null}
      <View style={{ height: 8 }} />
      <PrimaryButton label="Save" busy={busy} onPress={() => void save("keep")} />
      {account.charge_rates || Object.keys(draft).length ? <View style={{ marginTop: 12 }}><SecondaryButton label="Use the usual ones" onPress={() => void save("usual")} disabled={busy} /></View> : null}
    </Sheet>
  );
}
