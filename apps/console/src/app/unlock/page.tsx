"use client";

import { Mark } from "@/components/brand/Mark";
import { FormEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { applyDocumentTheme, readAccountPreference } from "@/design/appearance";
import { forgetPage, pageToReturnTo } from "@/lib/returnTo";
import { clearSession, getToken } from "@/lib/session";
import { Button } from "@/components/ui/Button";
import { ErrorText } from "@/components/ui/ErrorText";
import { TextField } from "@/components/ui/TextField";

export default function UnlockPage() {
  const router = useRouter();
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [minutes, setMinutes] = useState<number | null>(null);

  // The real timeout for this session, from the server.
  useEffect(() => {
    apiFetch<{ idle_timeout_seconds?: number | null }>("/auth/session/", { token: getToken() })
      .then((s) => setMinutes(s.idle_timeout_seconds ? Math.round(s.idle_timeout_seconds / 60) : null))
      .catch(() => undefined);
  }, []);

  async function signOut() {
    const token = getToken();
    try {
      if (token) await apiFetch("/auth/logout/", { method: "POST", token });
    } catch {
      // Local clear still required.
    }
    forgetPage();
    clearSession();
    applyDocumentTheme("system");
    router.replace("/login");
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    const token = getToken();
    if (!token) {
      router.replace("/login");
      return;
    }
    try {
      await apiFetch("/auth/reauthenticate/", {
        method: "POST",
        token,
        body: JSON.stringify({ password }),
      });
      applyDocumentTheme(readAccountPreference());
      router.replace(pageToReturnTo());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unlock failed");
    }
  }

  return (
    <div className="login-page">
      <div className="panel login-card">
        <p className="login-brand"><Mark size={24} />FamilyOS</p>
        <h1>Your session is locked</h1>
        <p className="muted">
          {minutes ? `Protected information stays concealed after ${minutes} minutes of inactivity.` : "Protected information stays concealed after a period of inactivity."}
          Refreshing or navigating cannot bypass this lock.
        </p>
        <form onSubmit={onSubmit} style={{ marginTop: 24 }}>
          <TextField
            label="Password"
            name="password"
            type="password"
            reveal
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
          />
          {error ? <ErrorText>{error}</ErrorText> : null}
          <Button type="submit">Unlock</Button>
        </form>
        <p style={{ marginTop: 16 }}>
          <Button variant="secondary" type="button" onClick={() => void signOut()}>Sign out</Button>
        </p>
      </div>
    </div>
  );
}
