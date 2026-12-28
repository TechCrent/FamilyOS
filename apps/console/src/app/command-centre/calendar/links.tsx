"use client";

import { useCallback, useEffect, useState } from "react";
import { CalendarCheck, CalendarSync, Check, Copy, Link2 } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { askConfirm, askText } from "@/components/ui/ask";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { NewButton } from "@/components/ui/NewButton";
import { Notice } from "@/components/ui/Notice";
import { formatRelative } from "@/lib/format";
import { GoogleCalendarPart } from "./google";

type Feed = {
  id: string; name: string; details: "full" | "busy"; include_tasks: boolean; include_reminders: boolean;
  include_birthdays: boolean; last_used_at: string | null;
};
type Made = Feed & { url: string; webcal_url: string };
type Choice = { name: string; details: "full" | "busy"; birthdays: boolean; tasks: boolean; reminders: boolean };
const FRESH: Choice = { name: "My Google Calendar", details: "full", birthdays: true, tasks: false, reminders: false };

const auth = () => ({ token: getToken(), familyGroupId: getFamilyGroupId() });
/** Google Calendar's "add this calendar" page for a link. */
const googleAdd = (webcal: string) => `https://calendar.google.com/calendar/r?cid=${webcal}`;

/** "Calendar on other apps": private links Google Calendar, Apple Calendar and others follow by themselves. */
export function CalendarLinks() {
  const [feeds, setFeeds] = useState<Feed[] | null>(null);
  const [view, setView] = useState<"list" | "new">("list");
  const [choice, setChoice] = useState<Choice>(FRESH);
  const [made, setMade] = useState<Made | null>(null);
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setFeeds(await apiFetch<Feed[]>("/calendar/feeds/", auth()));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load your links.");
      setFeeds([]);
    }
  }, []);
  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  async function make(path: string, body?: object) {
    setBusy(true);
    setError(null);
    try {
      const done = await apiFetch<Made>(path, { method: "POST", ...auth(), ...(body ? { body: JSON.stringify(body) } : {}) });
      setMade(done);
      setCopied(false);
      setView("list");
      void load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not make the link. Try again.");
    } finally {
      setBusy(false);
    }
  }

  const busyOnly = choice.details === "busy";
  const create = () => make("/calendar/feeds/", {
    name: choice.name, details: choice.details, include_birthdays: choice.birthdays && !busyOnly,
    include_tasks: choice.tasks && !busyOnly, include_reminders: choice.reminders && !busyOnly,
  });

  async function rename(feed: Feed) {
    const name = await askText("Name", { title: "Rename the link", defaultValue: feed.name });
    if (!name) return;
    try {
      await apiFetch(`/calendar/feeds/${feed.id}/`, { method: "PATCH", ...auth(), body: JSON.stringify({ name }) });
      void load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not rename it.");
    }
  }

  async function stop(feed: Feed) {
    if (!(await askConfirm(`${feed.name} stops working at once. Apps that use it will stop showing your calendar.`, { title: "Stop this link?", confirmLabel: "Stop it", destructive: true }))) return;
    try {
      await apiFetch(`/calendar/feeds/${feed.id}/`, { method: "DELETE", ...auth() });
      void load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not stop it. Try again.");
    }
  }

  async function copy(url: string) {
    await navigator.clipboard.writeText(url);
    setCopied(true);
  }

  if (made) return <Ready made={made} copied={copied} onCopy={() => void copy(made.url)} onDone={() => setMade(null)} />;

  if (view === "new") {
    return (
      <form className="links-form links-rise" onSubmit={(e) => { e.preventDefault(); void create(); }}>
        <label className="ui-field">
          <span>Name</span>
          <input value={choice.name} maxLength={60} onChange={(e) => setChoice({ ...choice, name: e.target.value })} required />
        </label>
        <fieldset className="links-choice">
          <legend>What to show</legend>
          {(["full", "busy"] as const).map((d) => (
            <label key={d} className={choice.details === d ? "on" : ""}>
              <input type="radio" name="details" checked={choice.details === d} onChange={() => setChoice({ ...choice, details: d })} />
              {d === "full" ? "Full details" : "Busy only"}
            </label>
          ))}
        </fieldset>
        <p className="muted">{busyOnly ? "Every event shows only as Busy." : "Events kept private still show only as Busy."}</p>
        {busyOnly ? null : (
          <div className="links-extras links-rise">
            <label><input type="checkbox" checked={choice.birthdays} onChange={(e) => setChoice({ ...choice, birthdays: e.target.checked })} /> Birthdays</label>
            <label><input type="checkbox" checked={choice.tasks} onChange={(e) => setChoice({ ...choice, tasks: e.target.checked })} /> My tasks with a due date</label>
            <label><input type="checkbox" checked={choice.reminders} onChange={(e) => setChoice({ ...choice, reminders: e.target.checked })} /> My reminders from the assistant</label>
          </div>
        )}
        {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
        <div className="cluster">
          <Button type="submit" disabled={busy || !choice.name.trim()}>{busy ? "Making it…" : "Make the link"}</Button>
          <Button type="button" variant="quiet" onClick={() => setView("list")}>Back</Button>
        </div>
      </form>
    );
  }

  return (
    <div className="links">
      <p className="muted">Show your calendar in Google Calendar, Apple Calendar or any other calendar app. It keeps itself up to date, though some apps take a few hours to notice a change.</p>
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {feeds === null ? <p className="muted" role="status">Loading…</p> : feeds.length ? (
        <>
          <ul className="links-list">
            {feeds.map((f, i) => (
              <li key={f.id} className="links-row links-rise" style={{ animationDelay: `${Math.min(i, 6) * 35}ms` }}>
                <Link2 size={18} aria-hidden="true" />
                <div>
                  <strong>{f.name}</strong>
                  <span className="muted">{f.details === "busy" ? "Busy times only" : "Full details"} · {f.last_used_at ? `Last used ${formatRelative(f.last_used_at)}` : "Not used yet"}</span>
                </div>
                <ActionMenu label={`Actions for ${f.name}`} actions={[
                  { label: "Rename", onSelect: () => void rename(f) },
                  { label: "Make a new link", onSelect: () => void make(`/calendar/feeds/${f.id}/renew/`) },
                  { label: "Stop this link", destructive: true, onSelect: () => void stop(f) },
                ]} />
              </li>
            ))}
          </ul>
          <NewButton onClick={() => { setChoice(FRESH); setView("new"); }}>Add a link</NewButton>
        </>
      ) : (
        <div className="links-empty links-rise">
          <CalendarSync size={36} aria-hidden="true" />
          <p>No links yet.</p>
          <NewButton onClick={() => { setChoice(FRESH); setView("new"); }}>Add a link</NewButton>
        </div>
      )}
      <GoogleCalendarPart />
    </div>
  );
}

function Ready({ made, copied, onCopy, onDone }: { made: Made; copied: boolean; onCopy: () => void; onDone: () => void }) {
  return (
    <div className="links-ready links-rise">
      <span className="links-tick" aria-hidden="true"><CalendarCheck size={30} /></span>
      <h3>Your link is ready</h3>
      <p>Add it to the calendar app you use. You only see this link now, so add it or copy it before you close this.</p>
      <div className="links-buttons">
        <a className="ui-btn" href={googleAdd(made.webcal_url)} target="_blank" rel="noopener noreferrer">Add to Google Calendar</a>
        <a className="ui-btn secondary" href={made.webcal_url}>Add to Apple Calendar or another app</a>
        <Button type="button" variant="secondary" onClick={onCopy} aria-live="polite">
          {copied ? <Check size={16} aria-hidden="true" /> : <Copy size={16} aria-hidden="true" />}
          {copied ? "Copied" : "Copy the link"}
        </Button>
      </div>
      <p className="muted">Google only checks every few hours, and does not show reminder alarms from a linked calendar. Anyone with this link can see what you chose to show, so keep it to yourself.</p>
      <Button type="button" variant="quiet" onClick={onDone}>Done</Button>
    </div>
  );
}
