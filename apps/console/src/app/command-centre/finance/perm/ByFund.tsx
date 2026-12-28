"use client";

import { useMemo, useState } from "react";
import { Button } from "@/components/ui/Button";
import { text } from "@/components/ui/FormDialog";
import { formatDate } from "@/lib/format";
import { addEach } from "@/lib/addMany";
import { changeKeeper, keeperFields } from "../accounts";
import { send, type Who } from "../lib";
import styles from "./permissions.module.css";
import { nameList } from "./shared";
import { LEVELS, reasonField, ROLE_WORDS, type Change, type Data, type Fund, type Person } from "./types";

type Filter = "all" | "attention" | "ending" | "approver";

/** The people lists of a fund, in the order a reader looks for them. */
function groups(f: Fund) {
  return [
    { key: "managers", level: "manage", title: "Record money", empty: "Nobody records money here yet.", people: f.managers },
    { key: "approvers", level: "approve", title: "Approve releases", empty: "", people: f.own_approvers },
    { key: "members", level: "member", title: "Linked members", empty: "No linked members.", people: f.members },
    { key: "viewers", level: "view", title: "See the records", empty: "No viewers.", people: f.viewers },
    { key: "summary_only", level: "summary", title: "See totals only", empty: "Nobody sees totals only.", people: f.summary_only },
  ] as const;
}

function problems(f: Fund): string[] {
  const out: string[] = [];
  if (!f.approvers.length) out.push("Nobody approves");
  if (f.accounts.some((a) => !a.keeper)) out.push("An account has no keeper");
  if (f.accounts.some((a) => a.held_by && !a.recorders?.length)) out.push("Nobody records an account");
  if (f.ending_soon.length) out.push(`${f.ending_soon.length} access ending soon`);
  return out;
}

/** The screen change that follows a removal at once; the server's answer replaces it a moment later. */
const without = (fundId: string, grantId: string) => (d: Data): Data => ({
  ...d,
  funds: d.funds.map((f) => f.id !== fundId ? f : {
    ...f,
    managers: f.managers.filter((p) => p.grant_id !== grantId), members: f.members.filter((p) => p.grant_id !== grantId),
    viewers: f.viewers.filter((p) => p.grant_id !== grantId), summary_only: f.summary_only.filter((p) => p.grant_id !== grantId),
    own_approvers: f.own_approvers.filter((p) => p.grant_id !== grantId),
  }),
});

export function ByFund({ data, change, personName }: { data: Data; change: Change; personName: (key: string) => string }) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [open, setOpen] = useState<string | null>(null);

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return data.funds.filter((f) => {
      if (q && !`${f.name} ${f.type}`.toLowerCase().includes(q)) return false;
      if (filter === "attention") return problems(f).length > 0;
      if (filter === "ending") return f.ending_soon.length > 0;
      if (filter === "approver") return !f.approvers.length;
      return true;
    });
  }, [data.funds, query, filter]);

  const chips: { id: Filter; label: string }[] = [
    { id: "all", label: `All funds (${data.funds.length})` },
    { id: "attention", label: `Needs attention (${data.funds.filter((f) => problems(f).length).length})` },
    { id: "ending", label: "Access ending soon" },
    { id: "approver", label: "Nobody approving" },
  ];

  function giveAccess(f: Fund) {
    change(`Give access to ${f.name}`, "Give access", [
      { name: "usernames", label: "Who", type: "people", valueKey: "username", required: true },
      { name: "level", label: "What they can do", type: "select", options: LEVELS, defaultValue: "member", required: true },
      { name: "expires_at", label: "Until (optional)", type: "date" },
      reasonField,
    ], (v) => addEach("usernames", Array.isArray(v.usernames) ? v.usernames : [], personName, (username) => send(`/entities/${f.id}/grants/`, "POST", {
      username, level: text(v, "level"), reason: text(v, "reason"), expires_at: text(v, "expires_at") ? `${text(v, "expires_at")}T23:59:59` : null,
    })), "Access given");
  }

  function changeKeepers(f: Fund) {
    change(`Who has ${f.name}'s money`, "Save", [
      { name: "account", label: "Account", type: "select", required: true, defaultValue: f.accounts.length === 1 ? f.accounts[0].id : undefined,
        options: f.accounts.map((a) => ({ value: a.id, label: `${a.name} (${a.keeper ? `${a.held_by ? "held" : "kept"} by ${a.keeper.name}` : "no keeper yet"})` })) },
      ...keeperFields(data),
    ], (v) => changeKeeper(text(v, "account"), v), "Saved");
  }

  function defaultAccount(f: Fund) {
    change(`Default account for ${f.name}`, "Save", [
      { name: "account", label: "Account", type: "select", options: f.accounts.map((a) => ({ value: a.id, label: `${a.name} (${a.currency})` })),
        defaultValue: f.default_account?.id || f.accounts[0].id, required: true },
      reasonField,
    ], (v) => send(`/entities/${f.id}/roles/`, "PUT", { default_account_id: text(v, "account"), reason: text(v, "reason") }), "Default account saved");
  }

  function remove(f: Fund, p: Person) {
    change(`Remove ${p.name}`, "Remove", [reasonField],
      (v) => send(`/entities/${f.id}/grants/${p.grant_id}/?reason=${encodeURIComponent(text(v, "reason"))}`, "DELETE"),
      `${p.name} removed from ${f.name}`, { destructive: true, patch: without(f.id, p.grant_id as string) });
  }

  /** Change one person's level in place: give the new level, then take the old one away. */
  function move(f: Fund, p: Person, to: string) {
    change(`${p.name}: ${ROLE_WORDS[to]?.toLowerCase() || to} in ${f.name}`, "Change", [reasonField], async (v) => {
      const reason = text(v, "reason");
      // The list of grants names each person's username; the permissions table does not.
      const { grants } = await send<{ grants: { id: string; username: string; level: string }[] }>(`/entities/${f.id}/grants/`, "GET");
      const username = grants.find((g) => g.id === p.grant_id)?.username;
      const already = grants.some((g) => g.username === username && g.level === to);
      if (!username) throw new Error("Couldn't find that person's access. Refresh and try again.");
      // Access they already have at that level is left as it is, with its own end date.
      if (!already) await send(`/entities/${f.id}/grants/`, "POST", { username, level: to, reason, expires_at: p.expires_at ? `${p.expires_at.slice(0, 10)}T23:59:59` : null });
      try {
        await send(`/entities/${f.id}/grants/${p.grant_id}/?reason=${encodeURIComponent(reason)}`, "DELETE");
      } catch (err) {
        throw new Error(`${p.name} still has the old access as well as the new. ${err instanceof Error ? err.message : ""}`.trim());
      }
    }, `${p.name} now has different access in ${f.name}`);
  }

  return (
    <div>
      <p className={styles.intro}>Open a fund to see who can do what in it, and change anyone&apos;s access right there.</p>
      <div className={styles.toolbar}>
        <label className="ui-field">
          <span>Find a fund</span>
          <input className={styles.search} type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Name or kind of fund" />
        </label>
        <div className={styles.chips} role="group" aria-label="Show">
          {chips.map((c) => (
            <button key={c.id} type="button" className={styles.chip} aria-pressed={filter === c.id} onClick={() => setFilter(c.id)}>{c.label}</button>
          ))}
        </div>
      </div>

      {shown.length ? (
        <div className={styles.list}>
          {shown.map((f) => {
            const isOpen = open === f.id;
            const issues = problems(f);
            const panel = `fund-${f.id}`;
            return (
              <article key={f.id} className={styles.card}>
                <h3 style={{ margin: 0 }}>
                  <button type="button" className={styles.head} aria-expanded={isOpen} aria-controls={panel} onClick={() => setOpen(isOpen ? null : f.id)}>
                    <span>
                      <span className={styles.title}>{f.name}</span>
                      <span className={styles.sub}> · {f.type}</span>
                      {issues.length ? (
                        <span className={styles.flags}>{issues.map((i) => <span key={i} className={`${styles.flag} ${styles.warn}`}>{i}</span>)}</span>
                      ) : null}
                    </span>
                    <span className={styles.caret} aria-hidden="true">▾</span>
                  </button>
                </h3>
                <dl className={styles.glance}>
                  <div><dt>Records money</dt><dd>{nameList(f.managers)}</dd></div>
                  <div><dt>Approves</dt><dd>{f.approvers_from === "family" ? <>Family-wide: {nameList(f.approvers)}</> : nameList(f.approvers)}</dd></div>
                  <div><dt>Keeps the accounts</dt><dd>{f.accounts.length ? nameList(f.accounts.map((a) => a.keeper).filter((k, i, all): k is Who => Boolean(k) && all.findIndex((x) => x?.id === k?.id) === i)) : <span className="muted">No accounts yet</span>}</dd></div>
                  <div><dt>Can see it</dt><dd>{f.viewers.length + f.members.length + f.summary_only.length + f.managers.length} people</dd></div>
                </dl>
                {isOpen ? (
                  <div id={panel} className={styles.body}>
                    <div className={styles.actions}>
                      <Button type="button" size="small" onClick={() => giveAccess(f)}>Give access</Button>
                      {f.accounts.length ? <Button type="button" variant="secondary" size="small" onClick={() => changeKeepers(f)}>Change keepers</Button> : null}
                      {f.accounts.length ? <Button type="button" variant="secondary" size="small" onClick={() => defaultAccount(f)}>Default account</Button> : null}
                    </div>
                    {f.ending_soon.length ? (
                      <p className={styles.note} style={{ margin: 0 }}>
                        Ending soon: {f.ending_soon.map((e) => `${e.name} (${formatDate(e.expires_at)})`).join(", ")}
                      </p>
                    ) : null}
                    <div className={styles.groups}>
                      <section className={styles.group} aria-label="Account keepers">
                        <h4>Keep the accounts</h4>
                        {f.accounts.length ? (
                          <ul className={styles.rows}>
                            {f.accounts.map((a) => (
                              <li key={a.id} className={styles.row}>
                                <span className={styles.who}>{a.keeper?.name || <span className="muted">No keeper yet</span>}<small>{a.name} · {a.currency}{a.held_by ? ` · recorded by ${nameList(a.recorders || [])}` : ""}{f.default_account?.id === a.id ? " · default" : ""}</small></span>
                              </li>
                            ))}
                          </ul>
                        ) : <p>No accounts yet.</p>}
                      </section>
                      {groups(f).map((g) => (
                        <section key={g.key} className={styles.group} aria-label={g.title}>
                          <h4>{g.title}</h4>
                          {g.key === "approvers" && f.approvers_from === "family" ? <p>Family-wide approvers: {nameList(f.approvers, 6)}</p> : null}
                          {g.people.length ? (
                            <ul className={styles.rows}>
                              {g.people.map((p) => (
                                <li key={p.grant_id || p.id} className={styles.row}>
                                  <span className={styles.who}>{p.name}{p.expires_at ? <small>Until {formatDate(p.expires_at)}</small> : null}</span>
                                  {p.grant_id ? (
                                    <span className={styles.rowTools}>
                                      {g.level !== "approve" ? (
                                        <select className={styles.pick} aria-label={`${p.name}'s access in ${f.name}`} value={g.level}
                                          onChange={(e) => move(f, p, e.target.value)}>
                                          {LEVELS.map((l) => <option key={l.value} value={l.value}>{ROLE_WORDS[l.value]}</option>)}
                                        </select>
                                      ) : null}
                                      <Button type="button" variant="quiet" size="small" aria-label={`Remove ${p.name}`} onClick={() => remove(f, p)}>Remove</Button>
                                    </span>
                                  ) : null}
                                </li>
                              ))}
                            </ul>
                          ) : g.key === "approvers" ? (f.approvers_from === "family" ? null : <p>Nobody approves yet. Add approvers in the Family-wide approvers tab.</p>) : <p>{g.empty}</p>}
                        </section>
                      ))}
                    </div>
                  </div>
                ) : null}
              </article>
            );
          })}
        </div>
      ) : <p className={styles.empty}>{data.funds.length ? "No fund matches. Clear the search or the filter." : "No family or purpose funds yet."}</p>}
      <p className={styles.note}>Personal, household, branch and trust books aren&apos;t shown: they stay closed to the console.</p>
    </div>
  );
}
