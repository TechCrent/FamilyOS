"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { deviceLabel, getDeviceId } from "@/lib/device";
import { applyDocumentTheme, readAccountPreference } from "@/design/appearance";
import { newSessionKey } from "@/lib/deviceKey";
import { pageToReturnTo } from "@/lib/returnTo";
import { clearSession, setFamilyGroupId as rememberFamily, setSession } from "@/lib/session";
import { Mark } from "@/components/brand/Mark";
import { Button } from "@/components/ui/Button";
import { ErrorText } from "@/components/ui/ErrorText";
import { TextField } from "@/components/ui/TextField";

type LoginResponse = {
  session_id: string;
  family_group_id: string | null;
  account: { username: string };
};

type FamilyMembership = {
  family_group_id: string;
  name: string;
};

export default function LoginPage() {
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [familyGroupId, setFamilyGroupId] = useState("");
  // Shown once the server asks for a second factor (authenticator or recovery code).
  const [needsCode, setNeedsCode] = useState(false);
  const [otpCode, setOtpCode] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [ended, setEnded] = useState(false);
  useEffect(() => {
    // Read after mount so server and browser render the same first page.
    void Promise.resolve().then(() => setEnded(new URLSearchParams(window.location.search).has("ended")));
  }, []);

  useEffect(() => {
    // A brand-new server has nobody to sign in: its first-run page comes first.
    apiFetch<{ needed: boolean }>("/auth/setup/")
      .then((setup) => { if (setup.needed) router.replace("/setup"); })
      .catch(() => undefined); // signing in reports a connection problem itself
  }, [router]);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setLoading(true);
    setError(null);
    setNotice(null);
    try {
      // A new key for this sign-in, made here and never sent: only its public half goes (§3b).
      clearSession();
      const proofKey = await newSessionKey();
      const login = await apiFetch<LoginResponse>("/auth/login/", {
        method: "POST",
        body: JSON.stringify({
          username,
          password,
          family_group_id: familyGroupId || undefined,
          device_label: deviceLabel(),
          device_fingerprint: getDeviceId(),
          surface: "console",
          otp_code: needsCode ? otpCode : undefined,
          proof_key: proofKey,
        }),
      });

      // The session is now a cookie this page can't read; it keeps only the session's id.
      setSession({ sessionId: login.session_id, familyGroupId: login.family_group_id, username: login.account.username });
      if (!login.family_group_id) {
        const families = await apiFetch<FamilyMembership[]>("/families/mine/");
        rememberFamily(families[0]?.family_group_id || null);
      }
      applyDocumentTheme(readAccountPreference());
      router.push(pageToReturnTo());
    } catch (err) {
      const code = (err as Error & { code?: string }).code;
      if (code === "mfa_required") {
        setNeedsCode(true);
        setNotice("Enter the code from your authenticator app, or a recovery code.");
      } else if (code === "device_pending") {
        setNotice(
          "This device is new, so it has to be approved first. On a console that's already signed in, open " +
            "Security, then Devices, and approve it. Or open More options and sign in with your authenticator code.",
        );
      } else {
        setError(err instanceof Error ? err.message : "Sign-in failed");
      }
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="login-page">
      <div className="panel login-card">
        <p className="login-brand">
          <Mark size={22} />
          FamilyOS
        </p>
        <h1>Sign in</h1>
        <p className="muted">The console is for the family affairs manager. Family members use the FamilyOS app on their phone.</p>
        {ended ? (
          <p role="status" className="muted">Your session was ended (for example after a password change). Please sign in again.</p>
        ) : null}
        <form onSubmit={onSubmit} className="login-form">
          <TextField label="Username" name="username" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" />
          <TextField label="Password" name="password" type="password" reveal value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
          <details className="login-more" open={familyGroupId ? true : undefined}>
            <summary>More options</summary>
            <TextField
              label="Family group ID (optional)"
              name="family"
              value={familyGroupId}
              onChange={(e) => setFamilyGroupId(e.target.value)}
              placeholder="Leave blank to use your family"
            />
          </details>
          {needsCode ? (
            <TextField
              label="Authenticator or recovery code"
              name="otp"
              value={otpCode}
              onChange={(e) => setOtpCode(e.target.value)}
              inputMode="numeric"
              autoComplete="one-time-code"
              autoFocus
            />
          ) : null}
          {notice ? <p className="login-notice" role="status">{notice}</p> : null}
          {error ? <ErrorText>{error}</ErrorText> : null}
          <Button type="submit" disabled={loading} className="login-submit">
            {loading ? "Signing in" : "Sign in"}
          </Button>
        </form>
        <p className="muted login-foot">
          <Link className="link" href="/reset">Forgot your password?</Link>
        </p>
      </div>
    </div>
  );
}
