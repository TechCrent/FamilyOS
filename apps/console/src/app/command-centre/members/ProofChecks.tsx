"use client";

/** A death that only one other adult could report: the console opens their proof and accepts it, or says what is wrong. */
import { useCallback, useEffect, useState } from "react";
import { FileLook } from "@/components/FilePreview";
import { askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { DetailSection } from "@/components/ui/Detail";
import { Drawer } from "@/components/ui/Drawer";
import { text } from "@/components/ui/FormDialog";
import { Notice } from "@/components/ui/Notice";
import { API_BASE, apiFetch, authFetch } from "@/lib/api";
import { errorMessage } from "@/lib/useApi";
import { formatDate } from "@/lib/format";
import { getFamilyGroupId, getToken } from "@/lib/session";

type Report = { id: string; person: string; details: string; reported_by: string; created_at: string; can_check_proof?: boolean; proof_id?: string | null };
type Proof = { name: string; blob: Blob };

const BASE = "/families/life-status/";

export function ProofChecks() {
  const [rows, setRows] = useState<Report[]>([]);
  const [open, setOpen] = useState<Report | null>(null);
  const [proof, setProof] = useState<Proof | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const all = await apiFetch<Report[]>(`${BASE}?status=pending`, { token: getToken() || undefined, familyGroupId: getFamilyGroupId() || undefined });
      setRows(all.filter((r) => r.can_check_proof));
    } catch (e) {
      setError(errorMessage(e, "The reports couldn't be loaded."));
    }
  }, []);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);

  async function look(r: Report) {
    setError(null);
    setBusy(true);
    try {
      const got = await authFetch(`${API_BASE}${BASE}${r.id}/proof/`, { headers: { "X-Family-Group-Id": getFamilyGroupId() || "" } });
      if (!got.ok) throw new Error("The proof couldn't be opened.");
      const name = /filename="?([^";]+)/.exec(got.headers.get("Content-Disposition") || "")?.[1] || "proof";
      setProof({ name, blob: await got.blob() });
      setOpen(r);
    } catch (e) {
      setError(errorMessage(e, "The proof couldn't be opened."));
    } finally {
      setBusy(false);
    }
  }

  function close() {
    setOpen(null);
    setProof(null);
  }

  async function answer(r: Report, accept: boolean, reason = "") {
    await apiFetch(`${BASE}${r.id}/proof/check/`, {
      method: "POST", token: getToken() || undefined, familyGroupId: getFamilyGroupId() || undefined,
      body: JSON.stringify({ accept, proof_id: r.proof_id, reason }),
    });
    close();
    await load();
  }

  async function accept(r: Report) {
    setBusy(true);
    setError(null);
    try {
      await answer(r, true);
    } catch (e) {
      close();
      setError(errorMessage(e, "That couldn't be saved."));
      await load();
    } finally {
      setBusy(false);
    }
  }

  function refuse(r: Report) {
    void askForm({
      title: "Don't accept this proof",
      submitLabel: "Send",
      destructive: true,
      fields: [{ name: "reason", label: "What is wrong with it?", type: "textarea", required: true }],
      onSubmit: (v) => answer(r, false, text(v, "reason")),
    });
  }

  if (!rows.length && !error) return null;
  return (
    <DetailSection title="Proof of a death to check">
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {rows.map((r) => (
        <div className="cluster" key={r.id}>
          <span>{r.person}, reported by {r.reported_by} on {formatDate(r.created_at)}</span>
          <Button onClick={() => void look(r)} disabled={busy}>Open the proof</Button>
        </div>
      ))}
      <Drawer open={Boolean(open && proof)} title={open ? `Proof: ${open.person}` : "Proof"} onClose={close} wide>
        {open && proof ? (
          <>
            <p>{open.details}</p>
            <FileLook file={proof.blob} name={proof.name} tall />
            <div className="cluster">
              <Button onClick={() => void accept(open)} disabled={busy}>Accept the proof</Button>
              <Button variant="secondary" onClick={() => refuse(open)} disabled={busy}>Don&apos;t accept</Button>
            </div>
          </>
        ) : null}
      </Drawer>
    </DetailSection>
  );
}
