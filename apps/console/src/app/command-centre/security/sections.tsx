"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { askText } from "@/components/ui/ask";
import { SearchSelect } from "@/components/ui/SearchSelect";

function call<T>(path: string, init: RequestInit = {}) {
  return apiFetch<T>(path, { token: getToken(), familyGroupId: getFamilyGroupId(), ...init });
}

type Contact = { id: string; kind: "email" | "push"; address: string; label: string; verified: boolean };
type Channels = { in_app: boolean; email: boolean; push: boolean };

/** Where you can be reached outside the app, and which channels you want. */
export function ContactSection() {
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [channels, setChannels] = useState<Channels>({ in_app: true, email: false, push: false });
  const [address, setAddress] = useState("");
  const [codes, setCodes] = useState<Record<string, string>>({});
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const r = await call<{ contacts: Contact[]; channels_enabled: Channels }>("/notifications/contacts/");
      setContacts(r.contacts);
      setChannels(r.channels_enabled);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load contact methods");
    }
  }, []);

  useEffect(() => {
    if (getToken()) void Promise.resolve().then(load);
  }, [load]);

  async function run(fn: () => Promise<unknown>, done: string) {
    setError(null);
    setNote(null);
    try {
      await fn();
      setNote(done);
      await load();
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
      return false;
    }
  }

  /** Shows the change at once (the box lagged until the reload), then saves; reverts if saving fails. */
  async function setChannel(name: "email" | "push", on: boolean) {
    const before = channels;
    const next = { ...channels, [name]: on };
    setChannels(next);
    setError(null);
    try {
      await call("/notifications/preferences/", { method: "PATCH", body: JSON.stringify({ channels_enabled: next }) });
      setNote(on ? `${name === "email" ? "Email" : "Phone"} notifications on.` : `${name === "email" ? "Email" : "Phone"} notifications off.`);
    } catch (err) {
      setChannels(before);
      setError(err instanceof Error ? err.message : "Could not save");
    }
  }

  const verifiedEmail = contacts.some((c) => c.kind === "email" && c.verified);
  const hasPush = contacts.some((c) => c.kind === "push");

  return (
    <section className="settings-block property-module" aria-label="Contact methods">
      <h2>How to reach you</h2>
      <p className="muted">
        A verified email lets you reset a forgotten password and, if you choose, get reminders. Emails never include details, only a hint of what it is about and a link back here.
        Phone notices also name who sent you a message, never what it says, and tell family news in full. In the phone app&apos;s settings you
        can hide the name, or show more on the lock screen.
      </p>
      {note ? <p role="status" className="muted">{note}</p> : null}
      {error ? <p role="alert" style={{ color: "var(--danger)" }}>{error}</p> : null}
      <ul className="list">
        {contacts.map((c) => (
          <li key={c.id}>
            <strong>{c.kind === "email" ? c.address : c.label || "Phone"}</strong>{" "}
            <span className="badge">{c.kind === "push" ? "phone" : c.verified ? "verified" : "not verified"}</span>{" "}
            {c.kind === "email" && !c.verified ? (
              <>
                <input aria-label={`Code for ${c.address}`} value={codes[c.id] ?? ""} onChange={(e) => setCodes({ ...codes, [c.id]: e.target.value })} placeholder="6-digit code" style={{ width: 120 }} inputMode="numeric" />{" "}
                <button className="btn ghost" onClick={() => void run(() => call(`/notifications/contacts/${c.id}/`, { method: "POST", body: JSON.stringify({ action: "verify", code: codes[c.id] ?? "" }) }), "Email verified.")}>Verify</button>{" "}
                <button className="btn ghost" onClick={() => void run(() => call(`/notifications/contacts/${c.id}/`, { method: "POST", body: JSON.stringify({ action: "resend" }) }), "New code sent.")}>Resend code</button>{" "}
              </>
            ) : null}
            <button className="btn ghost" onClick={() => void run(() => call(`/notifications/contacts/${c.id}/`, { method: "DELETE" }), "Removed.")}>Remove</button>
          </li>
        ))}
      </ul>
      <form
        style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 8 }}
        onSubmit={(e) => {
          e.preventDefault();
          void run(() => call("/notifications/contacts/", { method: "POST", body: JSON.stringify({ address }) }), `A code was sent to ${address}.`).then((ok) => { if (ok) setAddress(""); });
        }}
      >
        <input aria-label="Email address" type="email" value={address} onChange={(e) => setAddress(e.target.value)} placeholder="you@example.com" required />
        <button className="btn" type="submit">Add email</button>
      </form>
      <h3>Notify me by</h3>
      <label style={{ marginRight: 16 }}><input type="checkbox" checked disabled /> In the app (always)</label>
      <label style={{ marginRight: 16 }}>
        <input type="checkbox" aria-label="Email notifications" checked={channels.email} disabled={!verifiedEmail && !channels.email}
          onChange={(e) => void setChannel("email", e.target.checked)} />{" "}
        Email{verifiedEmail ? "" : " (verify an address first)"}
      </label>
      <label>
        <input type="checkbox" aria-label="Phone notifications" checked={channels.push} disabled={!hasPush && !channels.push}
          onChange={(e) => void setChannel("push", e.target.checked)} />{" "}
        Phone{hasPush ? "" : " (sign in on the mobile app first)"}
      </label>
    </section>
  );
}

type Recovery = {
  id: string;
  username: string;
  status: string;
  initiated_by: string;
  approved_by: string | null;
  verification_method: string;
  verification_notes: string;
  reset_authenticator: boolean;
  expires_at: string | null;
  can_approve: boolean;
  cancelled_reason: string;
};

/** Shown only to family security officers (the API refuses everyone else). */
export function RecoverySection() {
  const [items, setItems] = useState<Recovery[] | null>(null);
  const [form, setForm] = useState({ username: "", verification_method: "in_person", verification_notes: "", reset_authenticator: false });
  const [issued, setIssued] = useState<{ username: string; code: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setItems(await call<Recovery[]>("/auth/recovery/"));
      setLoadError(null);
    } catch (err) {
      // Not a security officer: the section stays hidden. Any other failure says so.
      const e = err as Error & { status?: number };
      if (e.status === 403) setItems(null);
      else setLoadError(e.message || "Couldn't load account recoveries.");
    }
  }, []);

  useEffect(() => {
    if (getToken()) void Promise.resolve().then(load);
  }, [load]);

  async function run(fn: () => Promise<unknown>, message?: string) {
    setError(null);
    setDone(null);
    try {
      await fn();
      if (message) setDone(message);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    }
  }

  if (loadError) {
    return (
      <section className="settings-block property-module" aria-label="Assisted recovery">
        <h2>Assisted account recovery</h2>
        <p role="alert" style={{ color: "var(--danger)" }}>{loadError}</p>
        <button className="btn ghost" onClick={() => void load()}>Try again</button>
      </section>
    );
  }
  if (items === null) return null;
  return (
    <section className="settings-block property-module" aria-label="Assisted recovery">
      <h2>Assisted account recovery</h2>
      <p className="muted">
        For a member with no verified email or authenticator. Check who they are yourself, record how, then issue the one-time code.
        The code is shown once, hand it over in person. Nobody recovers their own account.
      </p>
      {error ? <p role="alert" style={{ color: "var(--danger)" }}>{error}</p> : null}
      {done ? <p role="status" className="muted">{done}</p> : null}
      {issued ? (
        <div className="panel" role="status" style={{ borderColor: "var(--accent)" }}>
          Recovery code for <strong>{issued.username}</strong>: <code style={{ fontSize: 20 }}>{issued.code}</code>
          <p className="muted">Valid for 24 hours. It won&apos;t be shown again.</p>
          <button className="btn ghost" onClick={() => setIssued(null)}>I&apos;ve handed it over</button>
        </div>
      ) : null}
      <ul className="list">
        {items.map((r) => (
          <li key={r.id}>
            <strong>{r.username}</strong> <span className="badge">{r.status}</span>
            <span className="muted"> · started by {r.initiated_by}{r.approved_by ? `, approved by ${r.approved_by}` : ""} · {r.verification_method.replaceAll("_", " ")}: {r.verification_notes}{r.reset_authenticator ? " · removes authenticator" : ""}{r.cancelled_reason ? ` · ${r.cancelled_reason}` : ""}</span>{" "}
            {r.can_approve ? (
              <button className="btn ghost" onClick={() => void run(async () => {
                const res = await call<{ code: string }>(`/auth/recovery/${r.id}/`, { method: "POST", body: JSON.stringify({ action: "approve" }) });
                setIssued({ username: r.username, code: res.code });
              })}>Issue code</button>
            ) : null}{" "}
            {r.status === "pending" || r.status === "approved" ? (
              <button className="btn ghost" onClick={() => {
                void askText("Why cancel this recovery?").then((reason) => {
                  if (reason?.trim()) void run(() => call(`/auth/recovery/${r.id}/`, { method: "POST", body: JSON.stringify({ action: "cancel", reason: reason.trim() }) }), "Recovery cancelled.");
                });
              }}>Cancel</button>
            ) : null}
          </li>
        ))}
      </ul>
      <form style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 8 }} onSubmit={(e) => { e.preventDefault(); void run(async () => {
        await call("/auth/recovery/", { method: "POST", body: JSON.stringify(form) });
        setForm({ username: "", verification_method: "in_person", verification_notes: "", reset_authenticator: false });
      }, "Recovery started. Issue the code once you're ready to hand it over."); }}>
        <input aria-label="Username" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} placeholder="Username (a member or a Circle person)" required />
        <SearchSelect aria-label="How you checked" value={form.verification_method} onChange={(e) => setForm({ ...form, verification_method: e.target.value })}>
          <option value="in_person">In person</option>
          <option value="video_call">Video call</option>
          <option value="known_family_member">Vouched by a known family member</option>
          <option value="other">Other</option>
        </SearchSelect>
        <input aria-label="What you checked" value={form.verification_notes} onChange={(e) => setForm({ ...form, verification_notes: e.target.value })} placeholder="What you checked (e.g. met in person, saw their ID)" required style={{ flex: 1, minWidth: 260 }} />
        <label><input type="checkbox" checked={form.reset_authenticator} onChange={(e) => setForm({ ...form, reset_authenticator: e.target.checked })} /> They lost their authenticator too</label>
        <button className="btn" type="submit">Start recovery</button>
      </form>
    </section>
  );
}
