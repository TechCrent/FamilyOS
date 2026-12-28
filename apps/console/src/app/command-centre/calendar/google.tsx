"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { CalendarCheck, CalendarClock } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { askConfirm } from "@/components/ui/ask";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { Notice } from "@/components/ui/Notice";
import { formatRelative } from "@/lib/format";

type Choice = { id: string; name: string };
type Status =
  | { available: false }
  | { available: true; state: "off" | "on" | "needs_reconnect"; last_synced_at: string | null; problem: boolean; default_calendar: Choice | null; calendars: Choice[] };

const auth = () => ({ token: getToken(), familyGroupId: getFamilyGroupId() });
const PENDING = "google_pending";

/**
 * "Google Calendar": the optional two-way link, beside the read-only calendar links. Nothing shows until the server has a
 * Google client. Google opens in a new tab; this page finishes the connection once it is done there.
 */
export function GoogleCalendarPart() {
  const [status, setStatus] = useState<Status | null>(null);
  const [waiting, setWaiting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const claim = useRef<string | null>(null);

  const load = useCallback(async () => {
    try {
      setStatus(await apiFetch<Status>("/calendar/google/", auth()));
    } catch {
      setStatus({ available: false }); // can't tell: show nothing rather than a broken part
    }
  }, []);
  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  const finish = useCallback(async (loud: boolean) => {
    if (!claim.current) return;
    try {
      await apiFetch("/calendar/google/claim/", { method: "POST", ...auth(), body: JSON.stringify({ claim: claim.current }) });
      claim.current = null;
      setWaiting(false);
      setError(null);
      setSaved("Google Calendar connected");
      void load();
    } catch (err) {
      if ((err as { code?: string }).code === PENDING) {
        if (loud) setError("Not finished yet. Finish in Google, then come back.");
        return;
      }
      claim.current = null;
      setWaiting(false);
      setError(err instanceof Error ? err.message : "That did not work. Try again.");
    }
  }, [load]);

  // While waiting for Google: look again when this tab is shown again, and every few seconds.
  useEffect(() => {
    if (!waiting) return;
    const look = () => void finish(false);
    const timer = window.setInterval(look, 3000);
    document.addEventListener("visibilitychange", look);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", look);
    };
  }, [waiting, finish]);

  if (!status || !status.available) return null;

  async function connect() {
    setBusy(true);
    setError(null);
    setSaved(null);
    try {
      const started = await apiFetch<{ url: string; claim: string }>("/calendar/google/start/", { method: "POST", ...auth() });
      claim.current = started.claim;
      setWaiting(true);
      window.open(started.url, "_blank", "noopener,noreferrer");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start. Try again.");
    } finally {
      setBusy(false);
    }
  }

  async function act(path: string, init: RequestInit, done: string) {
    setError(null);
    try {
      await apiFetch(path, { ...init, ...auth() });
      setSaved(done);
      void load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong. Try again.");
    }
  }

  async function leave(removeCalendar: boolean) {
    const ok = await askConfirm(
      removeCalendar ? "The Family calendar in your Google account is deleted too." : "Your Google calendar stays, but stops being updated.",
      { title: "Disconnect Google Calendar?", confirmLabel: "Disconnect", destructive: true });
    if (ok) await act(`/calendar/google/${removeCalendar ? "?remove_calendar=true" : ""}`, { method: "DELETE" }, "Disconnected");
  }

  const choose = (id: string | null) => act("/calendar/google/", { method: "PATCH", body: JSON.stringify({ default_calendar: id }) }, "Saved");
  const on = status.state !== "off";
  const words = status.state === "needs_reconnect" ? "Needs connecting again"
    : status.problem ? "Google is busy. Trying again soon."
    : status.last_synced_at ? `Synced ${formatRelative(status.last_synced_at)}` : "Not synced yet";

  return (
    <section className="links links-rise" aria-label="Google Calendar">
      <h3>Google Calendar</h3>
      {saved ? <Notice tone="done" onDismiss={() => setSaved(null)}>{saved}</Notice> : null}
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {!on ? (
        <>
          <p className="muted">Keep your family calendar and your Google Calendar in step, both ways.</p>
          {waiting ? (
            <div className="cluster">
              <span className="muted" role="status">Finish in Google, then come back here.</span>
              <Button type="button" variant="secondary" onClick={() => void finish(true)}>I have finished</Button>
            </div>
          ) : (
            <div className="cluster"><Button type="button" disabled={busy} onClick={() => void connect()}>{busy ? "Opening Google…" : "Connect Google Calendar"}</Button></div>
          )}
        </>
      ) : (
        <>
          <ul className="links-list">
            <li className="links-row links-rise">
              <span className="links-tick" aria-hidden="true">{status.state === "on" ? <CalendarCheck size={22} /> : <CalendarClock size={22} />}</span>
              <div><strong>{status.state === "on" ? "Connected" : "Connect again"}</strong><span className="muted">{words}</span></div>
              <ActionMenu label="Google Calendar actions" actions={[
                { label: "Sync now", hidden: status.state !== "on", onSelect: () => void act("/calendar/google/sync/", { method: "POST" }, "Syncing") },
                { label: "Disconnect", destructive: true, onSelect: () => void leave(false) },
                { label: "Disconnect and delete the Google calendar", destructive: true, onSelect: () => void leave(true) },
              ]} />
            </li>
          </ul>
          {status.state === "on" ? (
            <label className="ui-field">
              <span>New Google events go to</span>
              <select value={status.default_calendar?.id ?? ""} onChange={(e) => void choose(e.target.value || null)}>
                <option value="">My personal calendar</option>
                {status.calendars.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
            </label>
          ) : (
            <div className="cluster">
              {waiting ? <Button type="button" variant="secondary" onClick={() => void finish(true)}>I have finished</Button>
                : <Button type="button" disabled={busy} onClick={() => void connect()}>Connect again</Button>}
            </div>
          )}
        </>
      )}
    </section>
  );
}
