"use client";

import { Button } from "@/components/ui/Button";
import { Notice } from "@/components/ui/Notice";
import { ExpandableList } from "@/components/ui/Expandable";
import { Status } from "@/components/ui/Status";
import { useCallback, useEffect, useState } from "react";
import QRCode from "qrcode";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken, rememberUsername } from "@/lib/session";
import { askConfirm, askForm, askText } from "@/components/ui/ask";
import { ContactSection, RecoverySection } from "./sections";
import { formatDate, formatDateTime, labelFor, statusTone } from "@/lib/format";

type Device = {
  id: string;
  device_label: string;
  status: "pending" | "authorised" | "revoked" | "suspended";
  verification_method: string;
  last_seen_at: string | null;
};

type Session = {
  id: string;
  is_current: boolean;
  device_id?: string | null;
  device_label: string | null;
  auth_strength: string;
  last_activity_at: string;
  new_sign_in?: boolean;
};

type MfaStatus = {
  totp_enabled: boolean;
  totp_pending_confirmation: boolean;
  recovery_codes_remaining: number;
};

type Me = { username: string; username_change_from: string | null };

/** The console account's own devices, sessions, two-step sign-in, contact and recovery. */
export function ThisConsole() {
  const [devices, setDevices] = useState<Device[]>([]);
  const [sessions, setSessions] = useState<Session[]>([]);
  const [mfa, setMfa] = useState<MfaStatus | null>(null);
  const [setupSecret, setSetupSecret] = useState<string | null>(null);
  const [setupQr, setSetupQr] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [me, setMe] = useState<Me | null>(null);
  const [recoveryCodes, setRecoveryCodes] = useState<string[] | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const call = useCallback(<T,>(path: string, init: RequestInit = {}) => {
    return apiFetch<T>(path, { token: getToken(), familyGroupId: getFamilyGroupId(), ...init });
  }, []);

  const load = useCallback(() => {
    Promise.all([
      call<Device[]>("/auth/devices/"),
      call<Session[]>("/auth/sessions/"),
      call<MfaStatus>("/auth/mfa/"),
      call<Me>("/auth/session/"),
    ])
      .then(([d, s, m, who]) => {
        setMe(who);
        setDevices(d);
        setSessions(s);
        setMfa(m);
      })
      .catch((err: Error) => setError(err.message));
  }, [call]);

  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  async function run(action: () => Promise<unknown>, done: string) {
    setError(null);
    setMessage(null);
    try {
      await action();
      setMessage(done);
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    }
  }

  function notMe(id: string) {
    run(() => call(`/auth/sessions/${id}/not-me/`, { method: "POST" }),
      "That session is signed out. Change the console's password now, so it can't sign in again.");
  }

  function changeUsername() {
    void askForm({
      title: "Change the console's username",
      intro: "You sign in with the new one from now on. You can change it once a month.",
      submitLabel: "Change username",
      fields: [
        { name: "username", label: "New username", type: "text", required: true, help: "3 to 30 letters, numbers, dots, dashes or underscores." },
        { name: "password", label: "Password", type: "password", required: true },
      ],
      onSubmit: async (v) => {
        const out = await call<Me>("/auth/username/change/", {
          method: "POST", body: JSON.stringify({ username: v.username, password: v.password }),
        });
        rememberUsername(out.username);
        setMe(out);
        setMessage(`Username changed. Sign in as ${out.username} from now on.`);
      },
    });
  }

  function changePassword() {
    void askForm({
      title: "Change the console's password",
      intro: "Every other console session is signed out.",
      submitLabel: "Change password",
      fields: [
        { name: "current_password", label: "Current password", type: "password", required: true },
        { name: "new_password", label: "New password", type: "password", required: true, help: "At least 12 characters." },
        { name: "again", label: "New password again", type: "password", required: true },
      ],
      onSubmit: async (v) => {
        if (v.new_password !== v.again) throw new Error("The new passwords don't match.");
        await call("/auth/password/change/", {
          method: "POST",
          body: JSON.stringify({ current_password: v.current_password, new_password: v.new_password }),
        });
      },
    }).then((done) => {
      if (done) void load();
    });
  }

  async function askPassword() {
    const password = await askText("Enter your password to confirm", { title: "Confirm it is you", secret: true });
    return password?.trim() ? password : null;
  }

  const thisDevice = sessions.find((sv) => sv.is_current)?.device_id || null;

  // Confirmed with the password, and a reason.
  const revoke = (d: Device) => {
    const mine = d.id === thisDevice;
    void askForm({
      title: `Revoke ${d.device_label || "this device"}?`,
      intro: mine
        ? "This is the device you're using. Revoking it signs the console out here, and it needs approving again from another signed-in console or with your authenticator code."
        : "Its sessions end and it needs approving again before it can sign in.",
      submitLabel: "Revoke device",
      fields: [
        { name: "reason", label: "Reason", type: "text", required: true },
        { name: "password", label: "Your password", type: "password", required: true },
      ],
      onSubmit: async (v) => {
        await call(`/auth/devices/${d.id}/revoke/`, {
          method: "POST",
          body: JSON.stringify({ reason: String(v.reason).trim(), password: v.password }),
        });
      },
    }).then((done) => {
      if (!done) return;
      if (mine) {
        window.location.href = "/login?ended=1";
        return;
      }
      setMessage("Device revoked and its sessions ended.");
      load();
    });
  };

  // A new device of the console account is approved from here, from a console that's
  // already signed in. The server refuses it from the device itself.
  const approve = (id: string) => {
    void askPassword().then((password) => {
      if (!password) return;
      void run(
        () => call(`/auth/devices/${id}/authorise/`, { method: "POST", body: JSON.stringify({ password }) }),
        "Device approved. It can sign in now.",
      );
    });
  };

  const endSession = (sv: Session) => {
    void askConfirm(`Sign out ${sv.device_label || "this session"}?`, { title: "Sign out a session", confirmLabel: "Sign out", destructive: true })
      .then((ok) => {
        if (ok) void run(() => call(`/auth/sessions/${sv.id}/revoke/`, { method: "POST" }), "Session ended.");
      });
  };

  function endOthers() {
    void askText("Enter your password to sign out every other console session", { title: "Sign out everywhere else", secret: true })
      .then((password) => {
        if (!password?.trim()) return;
        setError(null);
        call<{ ended: number }>("/auth/sessions/end-others/", { method: "POST", body: JSON.stringify({ password }) })
          .then((out) => {
            setMessage(`${out.ended} other session${out.ended === 1 ? "" : "s"} signed out.`);
            load();
          })
          .catch((err: Error) => setError(err.message));
      });
  }

  // Turn off, or start again with a new key. Both need the password and a current code.
  function turnOff(thenSetUp: boolean) {
    void askForm({
      title: thenSetUp ? "Set up the authenticator again" : "Turn off the authenticator",
      intro: thenSetUp
        ? "The current key and recovery codes stop working. You'll add a new key to your authenticator app next."
        : "Signing in will need only the password until you set it up again.",
      submitLabel: thenSetUp ? "Continue" : "Turn off",
      fields: [
        { name: "password", label: "Your password", type: "password", required: true },
        { name: "code", label: "Code from your authenticator, or a recovery code", type: "text", required: true },
      ],
      onSubmit: async (v) => {
        await call("/auth/mfa/totp/disable/", { method: "POST", body: JSON.stringify({ password: v.password, code: String(v.code).trim() }) });
        if (thenSetUp) {
          const setup = await call<{ secret: string; otpauth_uri?: string }>("/auth/mfa/totp/setup/", {
            method: "POST",
            body: JSON.stringify({ password: v.password }),
          });
          await showSetup(setup);
        }
      },
    }).then((done) => {
      if (!done) return;
      setRecoveryCodes(null);
      setMessage(thenSetUp ? "Add the new key to your authenticator app, then enter the 6-digit code it shows." : "The authenticator is off.");
      load();
    });
  }

  async function showSetup(setup: { secret: string; otpauth_uri?: string }) {
    setSetupSecret(setup.secret);
    setSetupQr(setup.otpauth_uri ? await QRCode.toDataURL(setup.otpauth_uri, { margin: 1, width: 200 }) : null);
  }

  const startSetup = () => {
    void askPassword().then((password) => {
    if (!password) return;
    run(async () => {
      const setup = await call<{ secret: string; otpauth_uri?: string }>("/auth/mfa/totp/setup/", {
        method: "POST",
        body: JSON.stringify({ password }),
      });
      await showSetup(setup);
    }, "Add this key to your authenticator app, then enter the 6-digit code it shows.");
    });
  };

  const confirmSetup = () =>
    run(async () => {
      const result = await call<{ recovery_codes: string[] }>("/auth/mfa/totp/confirm/", {
        method: "POST",
        body: JSON.stringify({ code }),
      });
      setRecoveryCodes(result.recovery_codes);
      setSetupSecret(null);
      setSetupQr(null);
      setCode("");
    }, "Authenticator sign-in is on.");

  return (
    <div className="settings-page">
      <p className="muted">The console account&apos;s own devices, sessions and two-step sign-in, and how to reach you.</p>
      {message ? <Notice>{message}</Notice> : null}
      {error ? <Notice tone="error">{error}</Notice> : null}
      <div className="settings-shell">
        <nav className="settings-nav" aria-label="Security sections">
          <a href="#devices">Devices</a>
          <a href="#sessions">Signed-in sessions</a>
          <a href="#username">Username</a>
          <a href="#authenticator">Authenticator app</a>
          <a href="#contact">How to reach you</a>
          <a href="#recovery">Account recovery</a>
        </nav>
        <div className="settings-content">
          <section id="devices" className="settings-block" aria-label="Devices">
            <h2>Devices</h2>
            <p className="muted small">
              A new device can sign in to the console only after it&apos;s approved: here, from a console that&apos;s
              already signed in, or by signing in on it with your authenticator code.
            </p>
            {devices.length === 0 ? <p className="muted">No devices recorded.</p> : null}
            <ExpandableList
              items={[...devices].sort((a, b) => (b.last_seen_at ? Date.parse(b.last_seen_at) : 0) - (a.last_seen_at ? Date.parse(a.last_seen_at) : 0))}
              keyOf={(d) => d.id}
              noun={["device", "devices"]}
              render={(d) => (
                <>
                  <span>
                    <strong>{d.device_label}</strong>
                    {d.id === thisDevice ? <span className="badge">This device</span> : null}
                    {d.status === "pending" ? <span className="muted small block">Waiting for your approval.</span> : null}
                  </span>
                  <span className="cluster">
                    <Status tone={statusTone(d.status)}>{labelFor(d.status)}</Status>
                    {d.status === "authorised" ? <Button type="button" size="small" variant="destructive" onClick={() => revoke(d)}>Revoke</Button> : null}
                    {d.status === "pending" || d.status === "revoked" ? (
                      <Button type="button" size="small" onClick={() => approve(d.id)}>{d.status === "pending" ? "Approve" : "Approve again"}</Button>
                    ) : null}
                  </span>
                </>
              )}
            />
          </section>

          <section id="sessions" className="settings-block" aria-label="Signed-in sessions">
            <h2>Signed-in sessions</h2>
            {sessions.length > 1 ? (
              <p><Button type="button" size="small" variant="secondary" onClick={endOthers}>Sign out everywhere else</Button></p>
            ) : null}
            <ExpandableList
              items={sessions}
              keyOf={(sv) => sv.id}
              noun={["session", "sessions"]}
              render={(sv) => (
                <>
                  <span>
                    <strong>{sv.device_label || "Unknown device"}</strong>
                    <span className="muted small block">
                      {sv.auth_strength === "multi_factor" ? "Two-step sign-in" : "Password only"} · Last active {formatDateTime(sv.last_activity_at)}
                    </span>
                  </span>
                  {sv.is_current ? <span className="badge">This session</span> : sv.new_sign_in ? (
                    <span className="row-actions">
                      <Status tone="warning">New sign-in</Status>
                      <Button type="button" size="small" variant="destructive" onClick={() => notMe(sv.id)}>This wasn&apos;t me</Button>
                    </span>
                  ) : (
                    <Button type="button" size="small" variant="secondary" onClick={() => endSession(sv)}>Sign out</Button>
                  )}
                </>
              )}
            />
          </section>

          <section id="username" className="settings-block" aria-label="Username">
            <h2>Username</h2>
            <p className="muted small">
              {me ? me.username : ""}
              {me?.username_change_from ? ` · You can change it again on ${formatDate(me.username_change_from)}` : ""}
            </p>
            <Button type="button" variant="secondary" disabled={!me || Boolean(me.username_change_from)} onClick={changeUsername}>Change username</Button>
          </section>

          <section id="password" className="settings-block" aria-label="Password">
            <h2>Password</h2>
            <p className="muted small">Changing it signs the console out everywhere else.</p>
            <Button type="button" variant="secondary" onClick={changePassword}>Change password</Button>
          </section>

          <section id="authenticator" className="settings-block" aria-label="Authenticator app">
            <h2>Authenticator app</h2>
            {mfa?.totp_enabled ? (
              <>
                <p><Status tone="success">On</Status> <span className="muted small">{mfa.recovery_codes_remaining} recovery codes left</span></p>
                <span className="cluster">
                  <Button type="button" size="small" variant="secondary" onClick={() => turnOff(true)}>Set up again</Button>
                  <Button type="button" size="small" variant="destructive" onClick={() => turnOff(false)}>Turn off</Button>
                </span>
              </>
            ) : setupSecret ? (
              <>
                <p className="muted small">Scan this with your authenticator app (time-based), or type the key, then enter the code it shows.</p>
                {setupQr ? <img src={setupQr} alt="QR code for your authenticator app" width={200} height={200} /> : null}
                <p className="recovery-key">{setupSecret}</p>
                <label className="ui-field">
                  6-digit code
                  <input value={code} onChange={(e) => setCode(e.target.value)} inputMode="numeric" autoComplete="one-time-code" />
                </label>
                <Button type="button" onClick={confirmSetup}>Turn on</Button>
              </>
            ) : (
              <>
                <p className="muted small">Ask for a code from your phone as well as your password when you sign in.</p>
                <Button type="button" variant="secondary" onClick={startSetup}>Set up authenticator</Button>
              </>
            )}
            {recoveryCodes ? (
              <div className="codes">
                <p><strong>Recovery codes. Save these now; they will not be shown again.</strong></p>
                <ul className="code-grid">
                  {recoveryCodes.map((c) => <li key={c}><code>{c}</code></li>)}
                </ul>
              </div>
            ) : null}
          </section>
          <div id="contact"><ContactSection /></div>
          <div id="recovery"><RecoverySection /></div>
        </div>
      </div>
    </div>
  );
}
