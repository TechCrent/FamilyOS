"use client";

/** Disputes over what one approver decided about money: keep the decision, change it, or ask the family to vote. */
import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
import { ErrorText } from "@/components/ui/ErrorText";
import type { FieldSpec } from "@/components/ui/FormDialog";
import { LoadState } from "@/components/ui/LoadState";
import { Pager, useLocalPages } from "@/components/ui/Pager";
import { Status } from "@/components/ui/Status";
import { useToast } from "@/components/ui/Toast";
import { askConfirm, askForm } from "@/components/ui/ask";
import { VoteLine, type Vote } from "@/components/VoteLine";
import { apiFetch } from "@/lib/api";
import { formatMoney, formatRelative, type StatusTone } from "@/lib/format";
import { getFamilyGroupId, getToken } from "@/lib/session";

type MoneyDispute = {
  id: string; status: string; status_label: string; book: { id: string; name: string }; reference: string; amount: string; currency: string;
  description: string; asked_by: string | null; verdict: "approved" | "rejected"; decided_by: string | null; decision_reason: string;
  raised_by: string | null; reason: string; created_at: string; answer: string; paid: boolean; asked_again: boolean; vote: Vote; can_answer: boolean; can_ask_family: boolean;
  /** Which account pays, when a claim is approved. */
};

const TONE: Record<string, StatusTone> = { open: "warning", vote: "info", kept: "neutral", changed: "success", withdrawn: "neutral", lapsed: "neutral" };
const PATH = "/finance/disputes/";

function call<T>(path: string, body?: unknown) {
  return apiFetch<T>(path, { token: getToken(), familyGroupId: getFamilyGroupId(), method: body ? "POST" : undefined, body: body ? JSON.stringify(body) : undefined });
}

export function MoneyDisputes({ onCount }: { onCount: (n: number) => void }) {
  const [rows, setRows] = useState<MoneyDispute[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const pages = useLocalPages(rows ?? []);
  const toast = useToast();
  const load = useCallback(() => {
    call<MoneyDispute[]>(PATH)
      .then((r) => { setRows(r); setError(null); onCount(r.filter((d) => d.can_answer || d.can_ask_family).length); })
      .catch((err: Error) => setError(err.message));
  }, [onCount]);
  useEffect(() => { load(); }, [load]);

  function answer(d: MoneyDispute, action: "keep" | "change") {
    const other = d.verdict === "approved" ? "rejected" : "approved";
    const fields: FieldSpec[] = [
      { name: "reason", label: "Why?", type: "textarea", required: true },
    ];
    void askForm({
      title: action === "keep" ? `Keep it ${d.verdict}` : `Change it to ${other}`, submitLabel: action === "keep" ? "Keep" : "Change", fields,
      intro: action === "change" && d.paid ? "The money has already been sent. This records that the decision was wrong; the money has to be put right by hand." : undefined,
      onSubmit: async (v) => {
        await call(`${PATH}${d.id}/`, { action, reason: String(v.reason || "").trim() });
        toast(action === "keep" ? "Decision kept" : "Decision changed");
        load();
      },
    });
  }

  async function askFamily(d: MoneyDispute) {
    if (!(await askConfirm("The family votes, and their answer stands.", { title: "Ask the family?", confirmLabel: "Start the vote" }))) return;
    try {
      await call(`${PATH}${d.id}/`, { action: "vote" });
      toast("The family has been asked");
      load();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  if (error) return <ErrorText>{error}</ErrorText>;
  if (!rows) return <LoadState label="Loading disputes" />;
  if (!rows.length) return null;
  return (
    <section>
      <h2>Money decisions</h2>
      <ul className="record-cards">
        {pages.results.map((d) => (
          <li key={d.id} className="record-card">
            <div className="record-card-head">
              <strong>{formatMoney(d.amount, d.currency)} · {d.description}</strong>
              <Status tone={TONE[d.status] || "neutral"}>{d.status_label}</Status>
            </div>
            <p className="muted small">{[d.book.name, d.reference, d.asked_by ? `asked by ${d.asked_by}` : null, d.paid ? "already paid" : null].filter(Boolean).join(" · ")}</p>
            <p>{d.verdict === "approved" ? "Approved" : "Rejected"}{d.decided_by ? ` by ${d.decided_by}` : ""}{d.decision_reason ? `: ${d.decision_reason}` : ""}</p>
            <p>Disputed{d.raised_by ? ` by ${d.raised_by}` : ""} {formatRelative(d.created_at)}: {d.reason}</p>
            {d.asked_again ? <p><Status tone="warning">The same amount was asked for again since</Status></p> : null}
            {d.answer ? <p className="muted">Answer: {d.answer}</p> : null}
            <VoteLine vote={d.vote} />
            {d.can_answer || d.can_ask_family ? (
              <div className="row-actions">
                {d.can_answer ? <Button variant="secondary" size="small" onClick={() => answer(d, "keep")}>Keep it {d.verdict}</Button> : null}
                {d.can_answer ? <Button size="small" onClick={() => answer(d, "change")}>Change to {d.verdict === "approved" ? "rejected" : "approved"}</Button> : null}
                {d.can_ask_family ? <Button variant="secondary" size="small" onClick={() => void askFamily(d)}>Ask the family</Button> : null}
              </div>
            ) : null}
          </li>
        ))}
      </ul>
      <Pager page={pages} onChange={pages.setPage} />
    </section>
  );
}
