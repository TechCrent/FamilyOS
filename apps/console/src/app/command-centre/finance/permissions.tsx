"use client";

/**
 * Finance → Permissions: who can
 * do what in each family and purpose fund, by fund or by person; the family-wide approvers; children's
 * money access (wider family access lives under Circle mode). Every change asks for a reason and goes
 * through the same server rules as everywhere else.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { text, type FormValues } from "@/components/ui/FormDialog";
import { LoadState } from "@/components/ui/LoadState";
import { TabStrip } from "@/components/ui/TabStrip";
import { Notice } from "@/components/ui/Notice";
import { formatDate } from "@/lib/format";
import { changeKeeper, keeperFields } from "./accounts";
import { keptWords, type FundAccount } from "@/lib/fundAccounts";
import { send, type Who } from "./lib";

type Person = Who & { grant_id?: string; expires_at?: string | null; reason?: string; row_id?: string };
type Fund = {
  id: string; name: string; type: string; currency: string;
  default_account: { id: string; name: string } | null; accounts: FundAccount[];
  approvers_from: "fund" | "family" | null; approvers: Who[]; own_approvers: Person[];
  managers: Person[]; members: Person[]; viewers: Person[]; summary_only: Person[];
  ending_soon: (Who & { level: string; expires_at: string })[];
};
type Child = {
  guardians: { id: string; account_id: string; name: string }[];
  child: { id: string; name: string }; can_manage: boolean; has_account?: boolean;
  all_funds: { grant_id: string; ends_on: string | null } | null;
  funds: { id: string; name: string; sees_amounts: boolean; grant_id: string | null }[];
};
type Data = { funds: Fund[]; family_approvers: Person[]; candidates: Who[]; holder_candidates: Who[]; children: Child[]; outsiders: null };
type View = "funds" | "people" | "approvers" | "children";

export const LEVELS = [
  { value: "member", label: "Linked member: may ask it for money" },
  { value: "view", label: "Viewer: sees its records" },
  { value: "summary", label: "Summary only: sees its totals" },
  { value: "manage", label: "Manager: records money" },
];

const reasonField = { name: "reason", label: "Why", type: "textarea" as const, required: true };

export function PermissionsPage() {
  const [data, setData] = useState<Data | null>(null);
  const [view, setView] = useState<View>("funds");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [person, setPerson] = useState("");

  const load = useCallback(async () => {
    try {
      setData(await send<Data>("/permissions/", "GET"));
      setError(null);
    } catch (err) {
      setError((err as Error).message || "Couldn't load the permissions.");
    }
  }, []);
  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  /** A dialog that writes, then reloads. Errors stay in the dialog. */
  function change(title: string, submitLabel: string, fields: Parameters<typeof askForm>[0]["fields"], run: (v: FormValues) => Promise<unknown>,
    done: string, destructive = false) {
    void askForm({
      title, submitLabel, fields, destructive,
      onSubmit: async (v) => {
        await run(v);
        setNotice(done);
        await load();
      },
    });
  }

  const people = useMemo(() => {
    // By person: everything each adult can do, fund by fund, and why.
    const out = new Map<string, { who: Who; rows: { fund: string; roles: string[] }[] }>();
    if (!data) return out;
    const add = (who: Who | null, fund: string, role: string) => {
      if (!who) return;
      const entry = out.get(who.id) || { who, rows: [] };
      const row = entry.rows.find((r) => r.fund === fund) || (entry.rows.push({ fund, roles: [] }), entry.rows[entry.rows.length - 1]);
      if (!row.roles.includes(role)) row.roles.push(role);
      out.set(who.id, entry);
    };
    for (const f of data.funds) {
      for (const a of f.accounts) {
        add(a.keeper || null, f.name, `${a.held_by ? "Holds" : "Keeps"} ${a.name}`);
        for (const r of a.recorders || []) add(r, f.name, `Records ${a.name}`);
      }
      for (const a of f.approvers) add(a, f.name, f.approvers_from === "family" ? "Approver (family-wide)" : "Approver (this fund)");
      for (const p of f.managers) add(p, f.name, "Manager");
      for (const p of f.members) add(p, f.name, "Linked member");
      for (const p of f.viewers) add(p, f.name, "Viewer");
      for (const p of f.summary_only) add(p, f.name, "Summary only");
    }
    return out;
  }, [data]);

  if (!data) return error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : <LoadState label="Loading permissions" />;

  const names = (list: Person[], fund: Fund) =>
    list.length ? (
      <ul className="plain-list">
        {list.map((p) => (
          <li key={p.grant_id || p.id}>
            {p.name}
            {p.expires_at ? <span className="muted"> · until {formatDate(p.expires_at)}</span> : null}
            {p.grant_id ? (
              <Button type="button" variant="quiet" size="small" aria-label={`Remove ${p.name}`}
                onClick={() => change(`Remove ${p.name}`, "Remove", [reasonField],
                  (v) => send(`/entities/${fund.id}/grants/${p.grant_id}/?reason=${encodeURIComponent(text(v, "reason"))}`, "DELETE"),
                  `${p.name} removed from ${fund.name}`, true)}>
                Remove
              </Button>
            ) : null}
          </li>
        ))}
      </ul>
    ) : <span className="muted">Nobody</span>;

  const candidateOptions = data.candidates.map((c) => ({ value: c.id, label: c.name || c.id }));

  return (
    <section aria-label="Finance permissions" data-tour="finance-permissions">
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {notice ? <Notice onDismiss={() => setNotice(null)}>{notice}</Notice> : null}
      <TabStrip label="Permissions views" value={view} onChange={(id) => setView(id as View)}
        tabs={[{ id: "funds", label: "By fund" }, { id: "people", label: "By person" }, { id: "approvers", label: "Family-wide approvers" }, { id: "children", label: "Children" }]} />

      {view === "funds" ? (
        <div className="ui-table-wrap">
          <table className="ui-table">
            <thead>
              <tr><th>Fund</th><th>Managers</th><th>Account keepers</th><th>Approves</th><th>Linked members</th><th>Viewers</th><th>Default account</th><th /></tr>
            </thead>
            <tbody>
              {data.funds.map((f) => (
                <tr key={f.id}>
                  <td><strong>{f.name}</strong><div className="muted">{f.type}</div>
                    {f.ending_soon.length ? <div className="muted">Ending soon: {f.ending_soon.map((e) => `${e.name} (${formatDate(e.expires_at)})`).join(", ")}</div> : null}
                  </td>
                  <td>{names(f.managers, f)}</td>
                  <td>{f.accounts.length ? f.accounts.map((a) => <div key={a.id}>{a.held_by ? keptWords(a) : a.keeper?.name || <span className="muted">No keeper yet</span>} <span className="muted">{a.name}</span></div>) : <span className="muted">No accounts yet</span>}</td>
                  <td>
                    {f.approvers_from === "family" ? <span className="muted">Family-wide approvers</span> : names(f.own_approvers, f)}
                    {!f.approvers.length ? <span className="muted">Nobody</span> : null}
                  </td>
                  <td>{names(f.members, f)}{f.summary_only.length ? <div className="muted">Totals only: {f.summary_only.map((p) => p.name).join(", ")}</div> : null}</td>
                  <td>{names(f.viewers, f)}</td>
                  <td>{f.default_account?.name || <span className="muted">The first account</span>}</td>
                  <td style={{ whiteSpace: "nowrap" }}>
                    <Button type="button" variant="quiet" size="small" onClick={() => change(`Give access to ${f.name}`, "Give access", [
                      { name: "username", label: "Who", type: "person", valueKey: "username", required: true },
                      { name: "level", label: "What they can do", type: "select", options: LEVELS, defaultValue: "member", required: true },
                      { name: "expires_at", label: "Until (optional)", type: "date" },
                      reasonField,
                    ], (v) => send(`/entities/${f.id}/grants/`, "POST", { username: text(v, "username"), level: text(v, "level"), reason: text(v, "reason"),
                      expires_at: text(v, "expires_at") ? `${text(v, "expires_at")}T23:59:59` : null }), "Access given")}>
                      Give access
                    </Button>
                    {f.accounts.length ? (
                      <Button type="button" variant="quiet" size="small" onClick={() => change(`Who has ${f.name}'s money`, "Save", [
                        { name: "account", label: "Account", type: "select", required: true, defaultValue: f.accounts.length === 1 ? f.accounts[0].id : undefined,
                          options: f.accounts.map((a) => ({ value: a.id, label: `${a.name} (${keptWords(a)})` })) },
                        ...keeperFields(data, f.accounts.length === 1 ? f.accounts[0] : undefined),
                      ], (v) => changeKeeper(text(v, "account"), v), "Saved")}>
                        Keepers
                      </Button>
                    ) : null}
                    {f.accounts.length ? (
                      <Button type="button" variant="quiet" size="small" onClick={() => change(`Default account for ${f.name}`, "Save", [
                        { name: "account", label: "Account", type: "select", options: f.accounts.map((a) => ({ value: a.id, label: `${a.name} (${a.currency})` })),
                          defaultValue: f.default_account?.id || f.accounts[0].id, required: true },
                        reasonField,
                      ], (v) => send(`/entities/${f.id}/roles/`, "PUT", { default_account_id: text(v, "account"), reason: text(v, "reason") }), "Default account saved")}>
                        Default account
                      </Button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!data.funds.length ? <p className="muted">No family or purpose funds yet.</p> : null}
          <p className="muted" style={{ marginTop: 10 }}>Personal, household, branch and trust books aren&apos;t shown: they stay closed to the console.</p>
        </div>
      ) : view === "people" ? (
        <div>
          <label className="ui-field" style={{ maxWidth: 360 }}>
            <span>Person</span>
            <select value={person} onChange={(e) => setPerson(e.target.value)}>
              <option value="">Choose someone</option>
              {[...people.values()].sort((a, b) => (a.who.name || "").localeCompare(b.who.name || "")).map((p) => (
                <option key={p.who.id} value={p.who.id}>{p.who.name}</option>
              ))}
            </select>
          </label>
          {person && people.get(person) ? (
            <table className="ui-table" style={{ marginTop: 12 }}>
              <thead><tr><th>Fund</th><th>What they can do</th></tr></thead>
              <tbody>
                {people.get(person)!.rows.map((r) => <tr key={r.fund}><td>{r.fund}</td><td>{r.roles.join(", ")}</td></tr>)}
              </tbody>
            </table>
          ) : person ? <p className="muted">They have no role in any family fund.</p> : null}
          {(() => {
            const kid = data.children.find((c) => c.child.id && people.get(person)?.who.name === c.child.name);
            return kid ? <p className="muted">Under 18: amounts {kid.all_funds ? "shown in every fund" : `shown in ${kid.funds.filter((f) => f.sees_amounts).length} fund(s)`}.</p> : null;
          })()}
        </div>
      ) : view === "approvers" ? (
        <div>
          <p className="muted">They approve releases for every family and purpose fund that names no approvers of its own. One approval is enough.</p>
          <ul className="plain-list">
            {data.family_approvers.map((a) => (
              <li key={a.row_id}>
                {a.name}
                <Button type="button" variant="quiet" size="small" onClick={() => change(`Remove ${a.name}`, "Remove", [reasonField],
                  (v) => send(`/approvers/${a.row_id}/?reason=${encodeURIComponent(text(v, "reason"))}`, "DELETE"), `${a.name} is no longer a family-wide approver`, true)}>
                  Remove
                </Button>
              </li>
            ))}
          </ul>
          {!data.family_approvers.length ? <p className="muted">No family-wide approvers yet.</p> : null}
          <Button type="button" onClick={() => change("Add a family-wide approver", "Add", [
            { name: "account", label: "Who", type: "select", options: candidateOptions.filter((c) => !data.family_approvers.some((a) => a.id === c.value)), required: true },
            reasonField,
          ], (v) => send("/approvers/", "POST", { account_id: text(v, "account"), reason: text(v, "reason") }), "Approver added")}>
            Add an approver
          </Button>
        </div>
      ) : (
        <div>
          <p className="muted">Under 18, children see that money moved but not how much. Their parents or guardians, or you, can let them see the amounts sooner. They never manage a family fund. Their own money is theirs to run, with whoever looks after it.</p>
          {data.children.length ? data.children.map((c) => (
            <div key={c.child.id} className="ui-card" style={{ padding: 14, marginBottom: 12 }}>
              <h4 style={{ margin: 0 }}>{c.child.name}</h4>
              <table className="ui-table" style={{ marginTop: 8 }}>
                <tbody>
                  <tr>
                    <td>Every fund</td>
                    <td>{c.all_funds ? "Amounts shown" : "Amounts hidden"}</td>
                    <td>{childButton(c, null, "every fund", c.all_funds?.grant_id || null)}</td>
                  </tr>
                  {c.funds.map((f) => (
                    <tr key={f.id}>
                      <td>{f.name}</td>
                      <td>{f.sees_amounts ? (f.grant_id ? "Amounts shown" : "Shown, through every fund") : "Amounts hidden"}</td>
                      <td>{f.grant_id || !f.sees_amounts ? childButton(c, f.id, f.name, f.grant_id) : null}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <h5 style={{ margin: "14px 0 4px" }}>Looks after their money</h5>
              {c.guardians.length ? (
                <ul style={{ margin: "0 0 8px", paddingLeft: 18 }}>
                  {c.guardians.map((g) => (
                    <li key={g.id}>
                      {g.name}
                      <Button type="button" variant="quiet" size="small" onClick={() => change(`Remove ${g.name}`, "Remove", [reasonField],
                        (v) => send(`/children/guardians/${g.id}/?reason=${encodeURIComponent(text(v, "reason"))}`, "DELETE"),
                        `${g.name} no longer looks after ${c.child.name}'s money`, true)}>
                        Remove
                      </Button>
                    </li>
                  ))}
                </ul>
              ) : <p className="muted">Nobody yet.</p>}
              <Button type="button" variant="quiet" size="small" onClick={() => change(`Who looks after ${c.child.name}'s money?`, "Add", [
                { name: "account", label: "Any adult in the family", type: "select", required: true,
                  options: candidateOptions.filter((o) => !c.guardians.some((g) => g.account_id === o.value)) },
                reasonField,
              ], (v) => send(`/children/${c.child.id}/guardians/`, "POST", { account_id: text(v, "account"), reason: text(v, "reason") }),
              `They now look after ${c.child.name}'s money`)}>
                Add someone
              </Button>
              {!c.funds.length ? <p className="muted">{c.has_account === false ? "Not using the app yet, so there's nothing for them to see." : "Not linked to any fund yet."}</p> : null}
            </div>
          )) : <p className="muted">No members under 18.</p>}
        </div>
      )}
    </section>
  );

  function childButton(c: Child, fundId: string | null, label: string, grantId: string | null) {
    const first = c.child.name.split(" ")[0];
    return grantId ? (
      <Button type="button" variant="quiet" size="small" onClick={() => change(`Hide amounts from ${first}`, "Hide them", [reasonField],
        (v) => send(`/children/access/${grantId}/?reason=${encodeURIComponent(text(v, "reason"))}`, "DELETE"), `Amounts hidden from ${first} in ${label}`, true)}>
        Hide
      </Button>
    ) : (
      <Button type="button" variant="quiet" size="small" onClick={() => change(`Show ${first} the amounts in ${label}`, "Show them", [
        { name: "ends_on", label: "Until (optional)", type: "date" },
        reasonField,
      ], (v) => send(`/children/${c.child.id}/access/`, "POST", { fund_id: fundId, reason: text(v, "reason"), ends_on: text(v, "ends_on") || null }),
      `${first} can see the amounts in ${label}`)}>
        Show
      </Button>
    );
  }
}
