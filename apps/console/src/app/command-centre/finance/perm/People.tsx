"use client";

import { useMemo, useState } from "react";
import styles from "./permissions.module.css";
import type { Data } from "./types";

type Entry = { id: string; name: string; rows: { fund: string; roles: string[] }[] };

/** Everything each adult can do, fund by fund. */
function build(data: Data): Entry[] {
  const out = new Map<string, Entry>();
  const add = (who: { id: string; name: string | null } | null, fund: string, role: string) => {
    if (!who) return;
    const entry = out.get(who.id) || { id: who.id, name: who.name || "Someone", rows: [] };
    let row = entry.rows.find((r) => r.fund === fund);
    if (!row) { row = { fund, roles: [] }; entry.rows.push(row); }
    if (!row.roles.includes(role)) row.roles.push(role);
    out.set(who.id, entry);
  };
  for (const f of data.funds) {
    for (const a of f.accounts) {
      add(a.keeper, f.name, `${a.held_by ? "Holds" : "Keeps"} ${a.name}`);
      for (const r of a.recorders || []) add(r, f.name, `Records ${a.name}`);
    }
    for (const a of f.approvers) add(a, f.name, f.approvers_from === "family" ? "Approves (family-wide)" : "Approves");
    for (const p of f.managers) add(p, f.name, "Records money");
    for (const p of f.members) add(p, f.name, "Linked member");
    for (const p of f.viewers) add(p, f.name, "Sees the records");
    for (const p of f.summary_only) add(p, f.name, "Sees totals only");
  }
  return [...out.values()].sort((a, b) => a.name.localeCompare(b.name));
}

export function People({ data }: { data: Data }) {
  const entries = useMemo(() => build(data), [data]);
  const [picked, setPicked] = useState("");
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  const list = entries.filter((e) => !q || e.name.toLowerCase().includes(q));
  const current = entries.find((e) => e.id === picked);
  const kid = current ? data.children.find((c) => c.child.name === current.name) : undefined;

  return (
    <div>
      <p className={styles.intro}>Pick someone to see what they can do in each fund.</p>
      <div className={styles.split}>
        <div>
          <label className="ui-field">
            <span>Find a person</span>
            <input className={styles.search} type="search" value={query} onChange={(e) => setQuery(e.target.value)} />
          </label>
          <div className={styles.names} style={{ marginTop: 8 }} role="group" aria-label="People">
            {list.map((e) => (
              <button key={e.id} type="button" className={styles.nameBtn} aria-pressed={picked === e.id} onClick={() => setPicked(e.id)}>
                <span>{e.name}</span><span className="muted">{e.rows.length} {e.rows.length === 1 ? "fund" : "funds"}</span>
              </button>
            ))}
            {!list.length ? <p className={styles.empty}>Nobody matches.</p> : null}
          </div>
        </div>
        <div aria-live="polite">
          {current ? (
            <div className={styles.list}>
              {current.rows.map((r) => (
                <section key={r.fund} className={styles.card} style={{ padding: "10px 14px" }} aria-label={r.fund}>
                  <div className={styles.title}>{r.fund}</div>
                  <div className={styles.roleList}>{r.roles.map((role) => <span key={role} className={styles.flag}>{role}</span>)}</div>
                </section>
              ))}
              {kid ? <p className={styles.note} style={{ margin: 0 }}>Under 18: amounts {kid.all_funds ? "shown in every fund" : `shown in ${kid.funds.filter((f) => f.sees_amounts).length} fund(s)`}.</p> : null}
            </div>
          ) : <p className={styles.empty}>{entries.length ? "Choose someone on the left." : "Nobody has a role in a family fund yet."}</p>}
        </div>
      </div>
    </div>
  );
}
