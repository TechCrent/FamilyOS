"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";
import { Power } from "lucide-react";
import { Mark } from "@/components/brand/Mark";
import { Button } from "@/components/ui/Button";
import { ErrorText } from "@/components/ui/ErrorText";
import { TextField } from "@/components/ui/TextField";
import { apiFetch } from "@/lib/api";
import { cleanCode, setPaused, TURN_ON_WORD, wordMatches } from "@/lib/paused";

/**
 * The locked page that turns the service back on. It needs no session: the office may have been signed
 * out. One plain error for any wrong detail, so it never says which one was wrong.
 */
export default function PausedPage() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [word, setWord] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  const ready = Boolean(username.trim() && password && cleanCode(code) && wordMatches(word, TURN_ON_WORD));

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || !ready) return;
    setBusy(true);
    setError(null);
    try {
      await apiFetch("/ops/shutdown/lift/", {
        method: "POST",
        body: JSON.stringify({ username: username.trim(), password, code: cleanCode(code), word: TURN_ON_WORD }),
      });
      setPaused(false);
      setPassword("");
      setCode("");
      setDone(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "That didn't work. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login-page">
      <div className="panel login-card paused-lift">
        <p className="login-brand"><Mark size={24} />FamilyOS</p>
        {done ? (
          <div className="paused-done" role="status">
            <span className="paused-tick" aria-hidden="true"><Power size={22} /></span>
            <h1>Turned back on</h1>
            <p className="muted">Everything is running again.</p>
            <Link href="/login" className="ui-btn">Sign in</Link>
          </div>
        ) : (
          <>
            <h1>Paused</h1>
            <p className="muted">Turn everything back on. Only the family affairs manager can do this.</p>
            <form onSubmit={submit} className="login-form" noValidate>
              <TextField label="Username" name="username" autoComplete="username" autoCapitalize="none" value={username} onChange={(e) => setUsername(e.target.value)} />
              <TextField label="Password" name="password" type="password" reveal autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
              <TextField label="Authenticator code" name="code" inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} />
              <TextField label={`Type ${TURN_ON_WORD}`} name="word" autoComplete="off" autoCapitalize="characters" spellCheck={false} value={word} onChange={(e) => setWord(e.target.value)} />
              {error ? <ErrorText>{error}</ErrorText> : null}
              <Button type="submit" disabled={busy || !ready} className="login-submit">{busy ? "Turning on" : "Turn back on"}</Button>
            </form>
          </>
        )}
      </div>
    </div>
  );
}
