"use client";

/**
 * D13 password reset and assisted recovery (signed out). Three ways in:
 *  - ask for a reset link by username (sent to verified emails only);
 *  - open the link from the email (?token=...) and choose a new password,
 *    with an authenticator code if the account uses one;
 *  - use a recovery code a family security officer handed over in person.
 */
import { Mark } from "@/components/brand/Mark";
import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { deviceLabel, getDeviceId } from "@/lib/device";

type Mode = "request" | "link" | "assisted";

/** The emailed link carries the token after "#", which browsers never send to
 * a server, so it can't end up in any access log. */
function tokenFromHash() {
  if (typeof window === "undefined") return "";
  return new URLSearchParams(window.location.hash.slice(1)).get("token") || "";
}

export default function ResetPage() {
  const [token, setToken] = useState("");
  const [mode, setMode] = useState<Mode>("request");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [code, setCode] = useState("");
  const [needsCode, setNeedsCode] = useState(false);
  const [linkUser, setLinkUser] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    // On load, and if the link is opened in a tab already on this page (only the hash changes).
    const pick = () => {
      const t = tokenFromHash();
      if (!t) return;
      setToken(t);
      setMode("link");
    };
    void Promise.resolve().then(pick);
    window.addEventListener("hashchange", pick);
    return () => window.removeEventListener("hashchange", pick);
  }, []);

  useEffect(() => {
    if (!token) return;
    apiFetch<{ username: string; needs_code: boolean }>("/auth/password/reset/complete/", {
      method: "POST",
      body: JSON.stringify({ token, check: true }),
    })
      .then((r) => {
        setLinkUser(r.username);
        setNeedsCode(r.needs_code);
      })
      .catch((err: Error) => setError(err.message));
  }, [token]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setMessage(null);
    if (mode !== "request" && password !== confirm) {
      setError("The two passwords don't match.");
      return;
    }
    setBusy(true);
    try {
      if (mode === "request") {
        const r = await apiFetch<{ detail: string }>("/auth/password/reset/", { method: "POST", body: JSON.stringify({ username }) });
        setMessage(r.detail);
      } else if (mode === "link") {
        const r = await apiFetch<{ detail: string }>("/auth/password/reset/complete/", {
          method: "POST",
          body: JSON.stringify({ token, new_password: password, code }),
        });
        setMessage(r.detail);
        setDone(true);
      } else {
        const r = await apiFetch<{ detail: string }>("/auth/recovery/complete/", {
          method: "POST",
          body: JSON.stringify({ username, code, new_password: password, device_fingerprint: getDeviceId(), device_label: deviceLabel() }),
        });
        setMessage(r.detail);
        setDone(true);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login-page">
      <div className="panel login-card">
        <p className="login-brand"><Mark size={24} />FamilyOS</p>
        <h1>{mode === "request" ? "Forgot your password?" : mode === "link" ? "Choose a new password" : "Recover with a code"}</h1>
        {done ? (
          <>
            <p role="status">{message}</p>
            <Link className="btn" href="/login">Sign in</Link>
          </>
        ) : (
          <form onSubmit={submit} style={{ marginTop: 16 }}>
            {mode === "request" ? (
              <p className="muted">We&apos;ll email a single-use link to the verified addresses on your account. It works for 30 minutes.</p>
            ) : null}
            {mode === "assisted" ? (
              <p className="muted">Use the code a family security officer gave you in person. This device will be trusted afterwards.</p>
            ) : null}
            {mode === "link" && linkUser ? <p className="muted">Resetting the password for <strong>{linkUser}</strong>.</p> : null}
            {mode !== "link" ? (
              <label className="field">
                Username
                <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required />
              </label>
            ) : null}
            {mode !== "request" ? (
              <>
                {mode === "assisted" || needsCode ? (
                  <label className="field">
                    {mode === "assisted" ? "Recovery code from the officer" : "Authenticator or recovery code"}
                    <input value={code} onChange={(e) => setCode(e.target.value)} autoComplete="one-time-code" required />
                  </label>
                ) : null}
                <label className="field">
                  New password
                  <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" required minLength={12} />
                </label>
                <label className="field">
                  New password again
                  <input type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="new-password" required />
                </label>
              </>
            ) : null}
            {message ? <p role="status" className="muted">{message}</p> : null}
            {error ? <p role="alert" style={{ color: "var(--danger)" }}>{error}</p> : null}
            <button className="btn" type="submit" disabled={busy || (mode === "link" && !linkUser)}>
              {busy ? "Working…" : mode === "request" ? "Send reset link" : "Set new password"}
            </button>
          </form>
        )}
        <p className="muted" style={{ marginTop: 16, display: "flex", flexDirection: "column", alignItems: "flex-start", gap: 8 }}>
          {mode !== "request" && !token ? <button className="btn ghost" onClick={() => setMode("request")}>Email me a link instead</button> : null}
          {mode !== "assisted" && !token ? <button className="btn ghost" onClick={() => setMode("assisted")}>I have a code from a security officer</button> : null}{" "}
          <Link className="link" href="/login">Back to sign in</Link>
        </p>
      </div>
    </div>
  );
}
