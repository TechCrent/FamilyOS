"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { getFamilyGroupId, getToken } from "@/lib/session";

type Chain = { decisions: number; checked_at: string | null; ok: boolean; broken_at: number | null };
export type ExportFile = { filename: string; content_type: string; base64: string };

function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}

/** Save an export (A9, X.3) the server sent as base64. */
export function saveExport(file: ExportFile) {
  const bytes = Uint8Array.from(atob(file.base64), (c) => c.charCodeAt(0));
  const url = URL.createObjectURL(new Blob([bytes], { type: file.content_type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = file.filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

/**
 * The family's approval records (A9): whether the decision chain passes its check, and an export of every
 * request and decision. Titles of records the console can't see stay hidden in the export too.
 */
export function ApprovalRecords() {
  const [chain, setChain] = useState<Chain | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    apiFetch<Chain>("/approvals/chain/", ctx()).then(setChain).catch((err) => setError(err instanceof Error ? err.message : "Couldn't load"));
  }, []);
  useEffect(load, [load]);

  async function run(label: string, work: () => Promise<void>) {
    setBusy(label);
    setError(null);
    try {
      await work();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="section-card" aria-label="Approval records" style={{ marginBottom: 16 }}>
      <h2>Approval records</h2>
      {chain ? (
        <p role="status">
          {chain.ok ? (
            <span className="badge">Passed its check</span>
          ) : (
            <span className="badge" style={{ color: "var(--danger)" }}>Failed its check from decision {chain.broken_at}</span>
          )}{" "}
          <span className="muted">
            {chain.decisions} {chain.decisions === 1 ? "decision" : "decisions"} on record
            {chain.checked_at ? ` · last checked ${formatDateTime(chain.checked_at)}` : " · not checked yet"}
          </span>
        </p>
      ) : null}
      <p className="muted">
        Each decision is linked to the one before it, so a changed or removed decision is noticed. It&apos;s checked
        every night; you&apos;re told if it fails.
      </p>
      {error ? <p className="notice notice-error" role="alert">{error}</p> : null}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button className="ui-btn secondary small" type="button" disabled={Boolean(busy)}
          onClick={() => void run("check", async () => setChain(await apiFetch<Chain>("/approvals/chain/", { method: "POST", ...ctx() })))}>
          {busy === "check" ? "Checking" : "Check now"}
        </button>
        {(["csv", "pdf"] as const).map((format) => (
          <button key={format} className="ui-btn quiet small" type="button" disabled={Boolean(busy)}
            onClick={() => void run(format, async () => saveExport(await apiFetch<ExportFile>(`/approvals/export/?scope=all&file=${format}`, ctx())))}>
            {busy === format ? "Making the file" : `Export everything (${format.toUpperCase()})`}
          </button>
        ))}
      </div>
    </section>
  );
}
