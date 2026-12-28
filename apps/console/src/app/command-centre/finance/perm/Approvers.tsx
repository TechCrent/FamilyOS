"use client";

import { Button } from "@/components/ui/Button";
import { text } from "@/components/ui/FormDialog";
import { send } from "../lib";
import styles from "./permissions.module.css";
import { reasonField, type Change, type Data } from "./types";

export function Approvers({ data, change }: { data: Data; change: Change }) {
  const dependent = data.funds.filter((f) => f.approvers_from === "family");
  const options = data.candidates.map((c) => ({ value: c.id, label: c.name || c.id })).filter((c) => !data.family_approvers.some((a) => a.id === c.value));
  return (
    <div>
      <p className={styles.intro}>They approve releases for every family and purpose fund that names no approvers of its own. One approval is enough.</p>
      {dependent.length ? <p className={styles.note} style={{ margin: "0 0 12px" }}>Counting on them: {dependent.map((f) => f.name).join(", ")}.</p> : null}
      <div className={styles.card} style={{ padding: "4px 14px" }}>
        {data.family_approvers.length ? (
          <ul className={styles.rows}>
            {data.family_approvers.map((a) => (
              <li key={a.row_id || a.id} className={styles.row}>
                <span className={styles.who}>{a.name}</span>
                <Button type="button" variant="quiet" size="small" aria-label={`Remove ${a.name}`} onClick={() => change(`Remove ${a.name}`, "Remove", [reasonField],
                  (v) => send(`/approvers/${a.row_id}/?reason=${encodeURIComponent(text(v, "reason"))}`, "DELETE"), `${a.name} is no longer a family-wide approver`,
                  { destructive: true, patch: (d) => ({ ...d, family_approvers: d.family_approvers.filter((x) => x.row_id !== a.row_id) }) })}>
                  Remove
                </Button>
              </li>
            ))}
          </ul>
        ) : <p className={styles.empty}>No family-wide approvers yet.</p>}
      </div>
      <div style={{ marginTop: 12 }}>
        <Button type="button" onClick={() => change("Add a family-wide approver", "Add", [
          { name: "account", label: "Who", type: "select", options, required: true }, reasonField,
        ], (v) => send("/approvers/", "POST", { account_id: text(v, "account"), reason: text(v, "reason") }), "Approver added")}>
          Add an approver
        </Button>
      </div>
    </div>
  );
}
