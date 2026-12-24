"use client";

import { useEffect, useState } from "react";
import { askConfirm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";

type Person = {
  account: string; name: string; on: boolean; blocked: boolean; own_limit: boolean; limit_usd: string; used_usd: string;
};

const auth = () => ({ token: getToken(), familyGroupId: getFamilyGroupId() });

/** Who may use FamilyAI, and how much of the monthly limit each person gets (ADR 0005 C66, C68). */
export function People() {
  const [people, setPeople] = useState<Person[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<{ people: Person[] }>("/assistant/usage/", auth())
      .then((d) => setPeople(d.people))
      .catch((err) => setError(err instanceof Error ? err.message : "Couldn't load the people"));
  }, []);

  async function save(p: Person, change: { blocked?: boolean; monthly_limit_usd?: string }, done: string) {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      setPeople(await apiFetch<Person[]>(`/assistant/people/${p.account}/`, { method: "PUT", body: JSON.stringify(change), ...auth() }));
      setMessage(done);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't save");
    } finally {
      setBusy(false);
    }
  }

  async function block(p: Person) {
    if (!(await askConfirm(`${p.name} won't be able to use FamilyAI in any app until you unblock them.`,
      { title: `Block ${p.name}?`, confirmLabel: "Block", destructive: true }))) return;
    await save(p, { blocked: true }, `${p.name} is blocked from FamilyAI.`);
  }

  return (
    <section className="section-card">
      <h2>People</h2>
      <p className="muted">The monthly limit is shared equally between everyone who has FamilyAI on. Give someone their own limit to change that.</p>
      {message ? <p className="notice notice-done" role="status">{message}</p> : null}
      {error ? <p className="notice notice-error" role="alert">{error}</p> : null}
      {!people ? (error ? null : <p className="muted" role="status">Loading</p>) : !people.length ? <p className="muted">Nobody has an account yet.</p> : (
        <div className="ui-table-wrap people-table">
          <table className="ui-table">
            <thead>
              <tr>
                <th scope="col">Person</th><th scope="col">FamilyAI</th><th scope="col" className="num">Used this month</th>
                <th scope="col">Monthly limit, US dollars</th><th scope="col"><span className="sr-only">Block</span></th>
              </tr>
            </thead>
            <tbody>
              {people.map((p) => (
                <tr key={p.account}>
                  <td>{p.name}</td>
                  <td>{p.blocked ? <span className="badge">Blocked</span> : p.on ? "On" : <span className="muted">Off</span>}</td>
                  <td className="num">${Number(p.used_usd).toFixed(2)}</td>
                  <td><Limit key={`${p.limit_usd}:${p.own_limit}`} p={p} busy={busy}
                    onSave={(v) => void save(p, { monthly_limit_usd: v }, v ? `${p.name}'s limit is saved.` : `${p.name} is back to an equal share.`)} /></td>
                  <td>
                    {p.blocked
                      ? <Button variant="secondary" size="small" disabled={busy} onClick={() => void save(p, { blocked: false }, `${p.name} can use FamilyAI again.`)}>Unblock</Button>
                      : <Button variant="destructive" size="small" disabled={busy} onClick={() => void block(p)}>Block</Button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function Limit({ p, busy, onSave }: { p: Person; busy: boolean; onSave: (value: string) => void }) {
  const was = p.own_limit ? p.limit_usd : "";
  const [value, setValue] = useState(was);
  return (
    <form style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }} onSubmit={(e) => { e.preventDefault(); onSave(value); }}>
      <input type="number" min="0" max="1000" step="0.01" value={value} aria-label={`${p.name}'s monthly limit in US dollars`}
        placeholder={p.on ? `Equal share, ${p.limit_usd}` : "Equal share"} onChange={(e) => setValue(e.target.value)} style={{ width: 170 }} />
      {value !== was ? <Button variant="secondary" size="small" type="submit" disabled={busy}>Save</Button> : null}
    </form>
  );
}
