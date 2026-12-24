"use client";

import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { TextField } from "@/components/ui/TextField";
import { apiFetch } from "@/lib/api";
import { registerStepUp } from "@/lib/stepUp";

/** Mounted once in the shell: asks for the password and code before a risky console action. */
export function StepUpDialog() {
  const [message, setMessage] = useState<string | null>(null);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const settle = useRef<((ok: boolean) => void) | null>(null);

  useEffect(() => {
    registerStepUp(
      (text) =>
        new Promise<boolean>((resolve) => {
          settle.current = resolve;
          setPassword("");
          setCode("");
          setError(null);
          setMessage(text);
        }),
    );
    return () => {
      registerStepUp(null);
      // Don't leave a waiting request hanging if the shell goes away.
      settle.current?.(false);
      settle.current = null;
    };
  }, []);

  function finish(ok: boolean) {
    settle.current?.(ok);
    settle.current = null;
    setMessage(null);
    setPassword("");
    setCode("");
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await apiFetch("/auth/step-up/", { method: "POST", body: JSON.stringify({ password, code: code.replace(/\s+/g, "") }) });
      finish(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "That didn't work. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={message !== null} title="Confirm it's you" onClose={() => finish(false)}>
      <form onSubmit={submit} className="form-dialog" noValidate>
        <div className="form-intro">{message} You won't be asked again for 5 minutes.</div>
        <TextField label="Password" type="password" reveal autoComplete="current-password" value={password}
          onChange={(e) => setPassword(e.target.value)} autoFocus required />
        <TextField label="Authenticator code" inputMode="numeric" autoComplete="one-time-code" value={code}
          onChange={(e) => setCode(e.target.value)} error={error} />
        <div className="dialog-actions">
          <Button type="button" variant="secondary" onClick={() => finish(false)} disabled={busy}>Cancel</Button>
          <Button type="submit" disabled={busy || !password}>{busy ? "Checking" : "Confirm"}</Button>
        </div>
      </form>
    </Dialog>
  );
}
