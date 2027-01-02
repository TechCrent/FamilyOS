"use client";

/**
 * Finance → Banks and mobile money: the family's list of banks and mobile-money networks and what each charges to send money.
 * The server works out the charge on a form from this list. Anyone may read it; only those who may change roles edit it.
 */
import { useCallback, useEffect, useState } from "react";
import { askConfirm, askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { text } from "@/components/ui/FormDialog";
import { LoadState } from "@/components/ui/LoadState";
import { Notice } from "@/components/ui/Notice";
import { Status } from "@/components/ui/Status";
import {
  draftsFromRates, encodeDrafts, groupProviders, parseDrafts, ratesFromDrafts, ratesLines, ratesProblem, type Movement, type Provider, type ProviderList,
} from "@/lib/charges";
import { send } from "./lib";
import { RatesEditor } from "./ratesEditor";

const KINDS = [{ value: "mobile", label: "Mobile money" }, { value: "bank", label: "Bank" }];

export async function loadProviders(entityId?: string): Promise<ProviderList> {
  const got = await send<ProviderList>(`/charges/providers/${entityId ? `?entity_id=${entityId}` : ""}`, "GET");
  return { providers: got.providers || [], movements: { mobile: got.movements?.mobile || [], bank: got.movements?.bank || [] }, can_edit: Boolean(got.can_edit) };
}

const movementsOf = (list: ProviderList, kind: string): Movement[] => (kind === "bank" ? list.movements.bank : list.movements.mobile);

export function BanksAndWallets() {
  const [list, setList] = useState<ProviderList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try { setList(await loadProviders()); setError(null); } catch (err) { setError(err instanceof Error ? err.message : "Couldn't load the banks and networks."); }
  }, []);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);

  if (!list) return error ? <Notice tone="error">{error}</Notice> : <LoadState label="Loading banks and mobile money" />;
  const may = (p?: Provider) => list.can_edit && (p ? p.can_edit : true);
  const done = async (said: string) => { setNotice(said); await load(); };

  function form(p: Provider | null) {
    void askForm({
      title: p ? `Change ${p.name}` : "Add a bank or mobile money network", submitLabel: p ? "Save" : "Add",
      intro: "Enter what it charges for each kind of send. You can change it whenever its charges change.",
      fields: [
        { name: "name", label: "Name", type: "text", required: true, defaultValue: p?.name },
        ...(p ? [] : [{ name: "kind", label: "Kind", type: "select" as const, required: true, defaultValue: "mobile", options: KINDS }]),
        { name: "rates", label: "Charges", type: "custom", defaultValue: encodeDrafts(draftsFromRates(p?.rates, p ? movementsOf(list!, p.kind) : movementsOf(list!, "mobile"))),
          render: (value, onChange, v) => <RatesEditor value={value} onChange={onChange} movements={movementsOf(list!, p ? p.kind : text(v, "kind") || "mobile")} /> },
      ],
      onSubmit: async (v) => {
        const kind = p ? p.kind : text(v, "kind") || "mobile";
        const moves = movementsOf(list!, kind);
        const drafts = parseDrafts(String(v.rates || ""));
        const problem = ratesProblem(drafts, moves);
        if (problem) throw new Error(problem);
        const keep = new Set(moves.map((m) => m.key));
        const rates = Object.fromEntries(Object.entries(ratesFromDrafts(drafts)).filter(([k]) => keep.has(k)));
        if (p) await send(`/charges/providers/${p.id}/`, "PATCH", { name: text(v, "name"), rates });
        else await send("/charges/providers/", "POST", { name: text(v, "name"), kind, rates });
        await done(p ? "Saved." : "Added.");
      },
    });
  }
  async function looksRight(p: Provider) {
    try { await send(`/charges/providers/${p.id}/`, "PATCH", { checked: true }); await done(`${p.name} marked as checked.`); } catch (err) { setError(err instanceof Error ? err.message : "Couldn't save that."); }
  }
  async function remove(p: Provider) {
    if (!(await askConfirm(`${p.name} will no longer be offered. Accounts already using it keep their charges.`, { title: `Remove ${p.name}?`, confirmLabel: "Remove", destructive: true }))) return;
    try { await send(`/charges/providers/${p.id}/`, "PATCH", { archive: true }); await done(`${p.name} removed.`); } catch (err) { setError(err instanceof Error ? err.message : "Couldn't remove it."); }
  }

  const groups = groupProviders(list.providers);
  return (
    <section aria-label="Banks and mobile money">
      <div className="section-head">
        <h2>Banks and mobile money</h2>
        {may() ? <Button type="button" variant="secondary" size="small" onClick={() => form(null)}>Add one</Button> : null}
      </div>
      <p className="muted small">What each bank or network charges to send money. A charge is worked out from these when money goes out, and you can always change or remove it on the form.
        {list.can_edit ? "" : " Only people who give out roles can change this list."}</p>
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {notice ? <Notice onDismiss={() => setNotice(null)}>{notice}</Notice> : null}
      {groups.length ? groups.map((g) => (
        <div key={g.kind}>
          <div className="section-head"><h3>{g.title}</h3></div>
          <ul className="plain-list">
            {g.rows.map((p) => {
              const lines = ratesLines(p.rates, movementsOf(list, p.kind));
              return (
                <li key={p.id}>
                  <span>
                    <strong>{p.name}</strong>{" "}
                    {p.checked ? null : <Status tone="warning">Check this</Status>}
                    {lines.length ? lines.map((l) => <span key={l.key} className="muted small block">{`${l.label}: ${l.line}`}</span>) : <span className="muted small block">No charges set.</span>}
                    {p.source ? <span className="muted small block">{`Source: ${p.source}`}</span> : null}
                  </span>
                  {may(p) ? (
                    <span className="cluster">
                      {p.checked ? null : <Button type="button" size="small" variant="secondary" onClick={() => void looksRight(p)}>Looks right</Button>}
                      <Button type="button" size="small" variant="quiet" onClick={() => form(p)}>Edit</Button>
                      <Button type="button" size="small" variant="quiet" onClick={() => void remove(p)}>Remove</Button>
                    </span>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </div>
      )) : <p className="empty-line">No banks or networks yet.</p>}
    </section>
  );
}
