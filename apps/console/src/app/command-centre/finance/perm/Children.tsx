"use client";

import { Button } from "@/components/ui/Button";
import { text } from "@/components/ui/FormDialog";
import { formatDate } from "@/lib/format";
import { send } from "../lib";
import styles from "./permissions.module.css";
import { nameList, firstName } from "./shared";
import { reasonField, type Change, type Child, type Data } from "./types";

export function Children({ data, change }: { data: Data; change: Change }) {
  const candidateOptions = data.candidates.map((c) => ({ value: c.id, label: c.name || c.id }));
  const approversOf = (fundId: string) => data.funds.find((f) => f.id === fundId)?.approvers || [];

  /** One switch: on shows the amounts, off hides them. Both ask for a reason. */
  function toggle(c: Child, fundId: string | null, label: string, grantId: string | null) {
    const first = firstName(c.child.name);
    if (grantId) {
      change(`Hide amounts from ${first}`, "Hide them", [reasonField],
        (v) => send(`/children/access/${grantId}/?reason=${encodeURIComponent(text(v, "reason"))}`, "DELETE"),
        `Amounts hidden from ${first} in ${label}`, { destructive: true });
      return;
    }
    change(`Show ${first} the amounts in ${label}`, "Show them", [{ name: "ends_on", label: "Until (optional)", type: "date" }, reasonField],
      (v) => send(`/children/${c.child.id}/access/`, "POST", { fund_id: fundId, reason: text(v, "reason"), ends_on: text(v, "ends_on") || null }),
      `${first} can see the amounts in ${label}`);
  }

  function addGuardian(c: Child) {
    change(`Who looks after ${c.child.name}'s money?`, "Add", [
      { name: "account", label: "Any adult in the family", type: "select", required: true, options: candidateOptions.filter((o) => !c.guardians.some((g) => g.account_id === o.value)) },
      reasonField,
    ], (v) => send(`/children/${c.child.id}/guardians/`, "POST", { account_id: text(v, "account"), reason: text(v, "reason") }), `They now look after ${c.child.name}'s money`);
  }

  function removeGuardian(c: Child, g: Child["guardians"][number]) {
    change(`Remove ${g.name}`, "Remove", [reasonField],
      (v) => send(`/children/guardians/${g.id}/?reason=${encodeURIComponent(text(v, "reason"))}`, "DELETE"),
      `${g.name} no longer looks after ${c.child.name}'s money`,
      { destructive: true, patch: (d) => ({ ...d, children: d.children.map((k) => k.child.id !== c.child.id ? k : { ...k, guardians: k.guardians.filter((x) => x.id !== g.id) }) }) });
  }

  function row(c: Child, key: string, name: string, shown: boolean, grantId: string | null, fundId: string | null, note?: string, locked?: boolean) {
    const first = firstName(c.child.name);
    return (
      <li key={key} className={styles.switchRow}>
        <span className={styles.who}>
          {name}
          <small>{shown ? "Amounts shown" : "Amounts hidden"}{note ? ` · ${note}` : ""}</small>
        </span>
        <span className={styles.switchHit}>
          <button type="button" role="switch" className={styles.switch} aria-checked={shown} disabled={locked}
            aria-label={`${first} sees amounts in ${name}`} onClick={() => toggle(c, fundId, name === "Every fund" ? "every fund" : name, grantId)} />
        </span>
      </li>
    );
  }

  return (
    <div>
      <p className={styles.intro}>
        Under 18, children see that money moved but not how much. Their parents or guardians, or you, can let them see the amounts sooner.
        They never manage a family fund. Their own money is theirs to run, with whoever looks after it.
      </p>
      {data.children.length ? (
        <div className={styles.kids}>
          {data.children.map((c) => (
            <article key={c.child.id} className={styles.card} aria-label={c.child.name}>
              <div className={styles.kidHead}>
                <h3 className={styles.title} style={{ margin: 0 }}>{c.child.name}</h3>
                <p className={styles.sub} style={{ margin: "2px 0 0" }}>
                  {c.all_funds ? `Sees amounts in every fund${c.all_funds.ends_on ? ` until ${formatDate(c.all_funds.ends_on)}` : ""}` : "Amounts hidden unless you switch them on"}
                  {c.has_account === false ? " · Not using the app yet" : ""}
                </p>
              </div>
              <div className={styles.kidBody}>
                <section aria-label="Looks after their money">
                  <h4 style={{ margin: "0 0 6px" }}>Looks after their money</h4>
                  {c.guardians.length ? (
                    <div className={styles.people}>
                      {c.guardians.map((g) => (
                        <span key={g.id} className={styles.person}>
                          {g.name}
                          <Button type="button" variant="quiet" size="small" aria-label={`Remove ${g.name}`} onClick={() => removeGuardian(c, g)}>Remove</Button>
                        </span>
                      ))}
                    </div>
                  ) : <p className={styles.sub} style={{ margin: 0 }}>Nobody yet.</p>}
                  <div style={{ marginTop: 8 }}><Button type="button" variant="secondary" size="small" onClick={() => addGuardian(c)}>Add someone</Button></div>
                </section>
                <section aria-label="What they can see">
                  <h4 style={{ margin: "0 0 2px" }}>What they can see</h4>
                  <ul className={styles.rows}>
                    {row(c, "all", "Every fund", Boolean(c.all_funds), c.all_funds?.grant_id || null, null)}
                    {c.funds.map((f) => {
                      const approvers = approversOf(f.id);
                      const through = f.sees_amounts && !f.grant_id;
                      return row(c, f.id, f.name, f.sees_amounts, f.grant_id, f.id,
                        `${through ? "through every fund · " : ""}approval from ${approvers.length ? String(nameList(approvers, 2)) : "nobody yet"}`, through);
                    })}
                  </ul>
                  {!c.funds.length ? <p className={styles.sub} style={{ margin: 0 }}>{c.has_account === false ? "Not using the app yet, so there's nothing for them to see." : "Not linked to any fund yet."}</p> : null}
                </section>
              </div>
            </article>
          ))}
        </div>
      ) : <p className={styles.empty}>No members under 18.</p>}
    </div>
  );
}
