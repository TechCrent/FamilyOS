"use client";

/**
 * "Waiting for you" on the Finance page: money other people sent to be recorded that the console may answer (only when no
 * family member can). Shows nothing when there is none. Amounts stay hidden until "Show amounts"; the sheet that decides shows it.
 */
import { useCallback, useEffect, useState } from "react";
import { Eye, EyeOff } from "lucide-react";
import { askConfirm, askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { Notice } from "@/components/ui/Notice";
import { text } from "@/components/ui/FormDialog";
import { formatDate } from "@/lib/format";
import { toneClass, toned } from "@/lib/moneyPages";
import { useAmountsShown } from "@/lib/amountsShown";
import { chargeField, chargeToSend } from "./charges";
import { confirmProblem, declineProblem, isDuplicate, onlyOne, sentAmount, sentTone, type Submission } from "@/lib/submissions";
import { errorMessage } from "@/lib/useApi";
import { send } from "./lib";

const LIST = { listStyle: "none", padding: 0, margin: 0 } as const;
const ROW = { padding: "10px 0", borderTop: "1px solid var(--line)", display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" } as const;

export function WaitingForYou() {
  const [rows, setRows] = useState<Submission[]>([]);
  const [shown, setShown] = useAmountsShown();
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setRows(await send<Submission[]>("/submissions/waiting/", "GET"));
    } catch {
      setRows([]); // nothing to answer, or not for the console to know
    }
  }, []);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);

  function confirm(s: Submission) {
    const accounts = s.accounts || [];
    const categories = s.categories || [];
    let duplicate = false;
    void askForm({
      title: "Record it", submitLabel: "Confirm",
      intro: `${s.sender ? `${s.sender}: ` : ""}${s.description} \u00b7 ${s.amount === null ? "Hidden" : toned(s.amount, s.currency, s.direction)} \u00b7 ${s.place.name}`,
      fields: [
        { name: "account_id", label: "Which account", type: "select", required: true, defaultValue: onlyOne(accounts), placeholder: "Choose",
          options: accounts.map((a) => ({ value: a.id, label: `${a.name} (${a.currency})${a.waiting_for ? `, ${a.waiting_for} confirms` : ""}` })) },
        ...(categories.length ? [{ name: "category_id", label: "Category", type: "select" as const, required: true, defaultValue: s.category_id || onlyOne(categories), placeholder: "Choose", options: categories.map((c) => ({ value: c.id, label: c.name })) }] : []),
        { name: "allow_duplicate", label: "Record it anyway", type: "checkbox", help: "It looks like something already recorded.", when: () => duplicate },
        // Only money going out pays a charge, and only now that an account is chosen.
        ...(s.direction === "out" ? [chargeField({ account: (v) => text(v, "account_id"), amount: () => s.amount ?? "", currency: s.currency })] : []),
      ],
      onSubmit: async (v) => {
        const problem = confirmProblem(text(v, "account_id"), text(v, "category_id"), categories.length > 0);
        if (problem) throw new Error(problem);
        try {
          await send(`/submissions/${s.id}/confirm/`, "POST", { account_id: text(v, "account_id"), ...(text(v, "category_id") ? { category_id: text(v, "category_id") } : {}), ...(v.allow_duplicate === true ? { allow_duplicate: true } : {}),
            ...(s.direction === "out" ? chargeToSend(v, text(v, "account_id")) : {}) });
        } catch (err) {
          if (isDuplicate(err)) duplicate = true;
          throw err;
        }
        await load();
        setInfo("Recorded.");
      },
    });
  }
  function decline(s: Submission) {
    void askForm({
      title: "Don't record it", submitLabel: "Don't record it", destructive: true,
      fields: [{ name: "reason", label: "Why?", type: "textarea", required: true }],
      onSubmit: async (v) => {
        const problem = declineProblem(text(v, "reason"));
        if (problem) throw new Error(problem);
        await send(`/submissions/${s.id}/decline/`, "POST", { reason: text(v, "reason") });
        await load();
        setInfo("Not recorded. The sender is told why.");
      },
    });
  }
  async function takeBack(s: Submission) {
    if (!(await askConfirm("It will not be recorded.", { title: "Take it back?", confirmLabel: "Take it back", destructive: true }))) return;
    try {
      await send(`/submissions/${s.id}/withdraw/`, "POST");
      await load();
    } catch (err) {
      setError(errorMessage(err, "Could not take it back"));
    }
  }

  if (!rows.length) return info ? <Notice onDismiss={() => setInfo(null)}>{info}</Notice> : null;
  const I = shown ? Eye : EyeOff;
  return (
    <section aria-label="Waiting for you">
      <div className="section-head">
        <h2>Waiting for you</h2>
        <Button type="button" variant="quiet" size="small" onClick={() => setShown((v) => !v)} aria-pressed={shown}><I size={16} aria-hidden /> {shown ? "Hide amounts" : "Show amounts"}</Button>
      </div>
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {info ? <Notice onDismiss={() => setInfo(null)}>{info}</Notice> : null}
      <ul style={LIST}>
        {rows.map((s) => (
          <li key={s.id} style={ROW}>
            <span><strong>{s.description || "Money"}</strong> <span className="muted small">{[s.place.name, s.sender, formatDate(s.date), s.direction === "in" ? "Money in" : "Money out"].filter(Boolean).join(" \u00b7 ")}</span>
              <span className="block">
                {s.can?.confirm ? <Button type="button" size="small" onClick={() => confirm(s)}>Confirm</Button> : null}{" "}
                {s.can?.decline ? <Button type="button" size="small" variant="secondary" onClick={() => decline(s)}>Don&apos;t record it</Button> : null}{" "}
                {s.can?.withdraw ? <Button type="button" size="small" variant="quiet" onClick={() => void takeBack(s)}>Take it back</Button> : null}
              </span></span>
            <strong className={`num ${shown ? toneClass(sentTone(s)) : ""}`}>{sentAmount(s, shown)}</strong>
          </li>
        ))}
      </ul>
    </section>
  );
}
