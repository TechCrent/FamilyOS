"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Power, TriangleAlert } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { ErrorText } from "@/components/ui/ErrorText";
import { TextArea } from "@/components/ui/TextArea";
import { TextField } from "@/components/ui/TextField";
import { apiFetch } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { cleanCode, setPaused, SHUT_DOWN_WORD, wordMatches } from "@/lib/paused";
import { getFamilyGroupId, getToken } from "@/lib/session";

type Last = { started_at: string; started_by: string; ended_at: string | null; ended_by: string | null; reason: string } | null;

function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}

/**
 * Emergency shutdown: a red control kept apart from everything else on the page. Only people the server
 * lets in see it (a refusal hides it). The dialog says plainly what stops.
 */
export function ShutdownControl() {
  const [allowed, setAllowed] = useState(false);
  const [last, setLast] = useState<Last>(null);
  const [open, setOpen] = useState(false);

  const load = useCallback(() => {
    apiFetch<{ paused: boolean; last: Last }>("/ops/shutdown/", ctx())
      .then((answer) => {
        setAllowed(true);
        setLast(answer.last);
      })
      .catch(() => setAllowed(false));
  }, []);
  useEffect(load, [load]);

  if (!allowed) return null;
  return (
    <section className="shutdown-zone" aria-labelledby="shutdown-title">
      <div className="shutdown-text">
        <h2 id="shutdown-title"><TriangleAlert size={18} aria-hidden="true" /> Emergency shutdown</h2>
        <p className="muted">Stops all three apps and this console for everyone. Nothing is deleted.</p>
        {last ? (
          <p className="muted shutdown-last">
            Last used {formatDateTime(last.started_at)}{last.started_by ? ` by ${last.started_by}` : ""}
            {last.ended_at ? `, turned back on ${formatDateTime(last.ended_at)}` : ""}.
          </p>
        ) : null}
      </div>
      <Button type="button" variant="destructive-solid" onClick={() => setOpen(true)}>
        <Power size={16} aria-hidden="true" /> Shut down
      </Button>
      <ShutdownDialog open={open} onClose={() => { setOpen(false); load(); }} />
    </section>
  );
}

function ShutdownDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Dialog open={open} title="Shut everything down?" onClose={onClose}>
      {open ? <ShutdownForm onClose={onClose} /> : null}
    </Dialog>
  );
}

function ShutdownForm({ onClose }: { onClose: () => void }) {
  const [reason, setReason] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [word, setWord] = useState("");
  const [signOut, setSignOut] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const ready = Boolean(reason.trim() && password && cleanCode(code) && wordMatches(word, SHUT_DOWN_WORD));

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || !ready) return;
    setBusy(true);
    setError(null);
    try {
      await apiFetch("/ops/shutdown/", {
        method: "POST",
        ...ctx(),
        body: JSON.stringify({ password, code: cleanCode(code), word: SHUT_DOWN_WORD, reason: reason.trim(), sign_out_everyone: signOut }),
      });
      setPassword("");
      setCode("");
      setPaused(true); // The Paused screen takes over at once.
    } catch (err) {
      setError(err instanceof Error ? err.message : "That didn't work. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="form-dialog shutdown-form" noValidate>
      <div className="form-intro">
        <ul className="shutdown-list">
          <li>All three apps and this console stop for everyone.</li>
          <li>Family emergency alerts stop too.</li>
          <li>Phones that are offline stop only when they reconnect.</li>
          <li>Nothing is deleted.</li>
        </ul>
      </div>
      <TextArea label="Why" name="reason" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} autoFocus />
      <TextField label="Password" name="password" type="password" reveal autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
      <TextField label="Authenticator code" name="code" inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} />
      <TextField label={`Type ${SHUT_DOWN_WORD}`} name="word" autoComplete="off" autoCapitalize="characters" spellCheck={false} value={word} onChange={(e) => setWord(e.target.value)} />
      <label className="shutdown-tick">
        <input type="checkbox" checked={signOut} onChange={(e) => setSignOut(e.target.checked)} />
        Also sign everyone out
      </label>
      {error ? <ErrorText>{error}</ErrorText> : null}
      <div className="dialog-actions">
        <Button type="button" variant="secondary" onClick={onClose} disabled={busy}>Cancel</Button>
        <Button type="submit" variant="destructive-solid" disabled={busy || !ready}>{busy ? "Shutting down" : "Shut down"}</Button>
      </div>
    </form>
  );
}
