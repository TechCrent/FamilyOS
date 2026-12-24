"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { DEPARTMENT_LABELS } from "@/components/shell/navigation";
import { NoticeIcon, noticeFrom } from "@/components/NoticeIcon";
import { hrefOfNotice, type NoticeTarget } from "@/lib/noticeHref";
import { PageHeader } from "@/components/ui/PageHeader";
import { ErrorText } from "@/components/ui/ErrorText";
import { Button } from "@/components/ui/Button";
import { Notice } from "@/components/ui/Notice";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { formatDate, formatRelative, labelFor } from "@/lib/format";
import { useEvery } from "@/lib/useEvery";

type Notification = {
  id: string;
  title: string;
  body: string;
  priority: string;
  status: string;
  department: string;
  created_at: string;
  requires_acknowledgement?: boolean;
  tag?: string;
  app?: string;
  source_object_type?: string;
  source_object_id?: string;
  /** How many notices there are about this record, in the grouped inbox (Batch 15, G2). */
  group_count?: number;
  group_unread?: number;
  /** Emergencies and security alerts can't be muted. */
  can_mute?: boolean;
  /** What it's about can't be seen: it leads nowhere. */
  restricted?: boolean;
  /** Its own picture: "briefing", "office" and so on. */
  look?: string;
};

/** One record's notices, opened from a grouped row. */
type Group = { type: string; id: string; title: string };

/** Which app a notice belongs to (console Family and Circle modes). */
type App = "" | "family" | "circle";
const APPS: { id: App; label: string }[] = [
  { id: "", label: "Every app" },
  { id: "family", label: "Family app" },
  { id: "circle", label: "Family Circle" },
];

/** What a notification is about. */
const TAGS: { id: string; label: string }[] = [
  { id: "family", label: "Family" },
  { id: "private", label: "Private" },
  { id: "approvals", label: "Approvals" },
  { id: "emergencies", label: "Emergencies" },
  { id: "votes", label: "Votes" },
  { id: "security", label: "Security" },
  { id: "mentions", label: "Mentions" },
];
const TAG_LABEL: Record<string, string> = Object.fromEntries(TAGS.map((t) => [t.id, t.label]));

type Filter = "all" | "unread" | "read";

const FILTERS: { id: Filter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "unread", label: "Unread" },
  { id: "read", label: "Read" },
];

function queryFor(filter: Filter, tags: string[], app: App, before?: string, group?: Group | null) {
  const params = new URLSearchParams();
  if (group) {
    params.set("source_object_type", group.type);
    params.set("source_object_id", group.id);
    if (before) params.set("before", before);
    return `?${params.toString()}`;
  }
  // Notices about the same record show as one row (Batch 15, G2).
  params.set("grouped", "true");
  if (tags.length) params.set("tag", tags.join(","));
  if (app) params.set("app", app);
  if (filter === "unread") params.set("read", "false");
  if (filter === "read") params.set("read", "true");
  if (before) params.set("before", before);
  const q = params.toString();
  return q ? `?${q}` : "";
}

/**
 * The console's inbox. Family mode shows every notice, with an App filter; Circle mode (`circle`)
 * shows Family Circle's only.
 */
export function NotificationsInbox({ circle = false }: { circle?: boolean }) {
  const router = useRouter();
  const [app, setApp] = useState<App>(circle ? "circle" : "");
  const [notice, setNotice] = useState<string | null>(null);
  const [items, setItems] = useState<Notification[]>([]);
  const [filter, setFilter] = useState<Filter>("all");
  const [tags, setTags] = useState<string[]>([]);
  const [more, setMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [group, setGroup] = useState<Group | null>(null);
  const [undo, setUndo] = useState<{ id: string; ids: string[] } | null>(null);

  const load = useCallback((next: Filter, chosen: string[], which: App, before?: string, inGroup?: Group | null) => {
    const token = getToken();
    const familyGroupId = getFamilyGroupId();
    if (!token) return;
    apiFetch<Notification[]>(`/notifications/${queryFor(next, chosen, which, before, inGroup)}`, { token, familyGroupId })
      .then((rows) => {
        setMore(rows.length === 100);
        setItems((current) => (before ? [...current, ...rows] : rows));
      })
      .catch((err: Error) => setError(err.message));
  }, []);

  useEffect(() => {
    void Promise.resolve().then(() => load(filter, tags, app, undefined, group));
  }, [filter, tags, app, group, load]);
  // New notices appear by themselves while the inbox is open, unless older pages were loaded on purpose.
  useEvery(() => { if (!more || items.length <= 100) load(filter, tags, app, undefined, group); });

  const reload = () => {
    load(filter, tags, app, undefined, group);
    window.dispatchEvent(new Event("fos:notifications"));
  };

  /** Dismiss, snooze and mute (Batch 15, G1). */
  async function act<T = unknown>(path: string, body: object | undefined, done: string): Promise<T | null> {
    const token = getToken();
    if (!token) return null;
    setError(null);
    try {
      const result = await apiFetch<T>(path, { method: "POST", token, familyGroupId: getFamilyGroupId(), body: body ? JSON.stringify(body) : undefined });
      setNotice(done);
      reload();
      return result;
    } catch (err) {
      setError((err as Error).message);
      return null;
    }
  }
  /** A grouped row dismisses its whole group; Undo brings back exactly those. */
  async function dismiss(item: Notification) {
    const whole = !group && (item.group_count || 1) > 1 && Boolean(item.source_object_id);
    const done = await act<{ ids: string[] }>(`/notifications/${item.id}/dismiss/`, whole ? { group: true } : undefined,
      whole ? `Dismissed ${item.group_count} updates.` : "Dismissed.");
    if (done) setUndo({ id: item.id, ids: done.ids });
  }
  async function restore(target: { id: string; ids: string[] }) {
    setUndo(null);
    await act(`/notifications/${target.id}/restore/`, { ids: target.ids }, "Back in your notifications.");
  }
  const area = (code: string) => DEPARTMENT_LABELS[code] || "this area";

  /** Opening a grouped row lists that record's notices, and they're all read now. */
  async function openGroup(item: Notification) {
    if (!item.source_object_type || !item.source_object_id) return;
    const token = getToken();
    if (token) {
      await apiFetch("/notifications/read-all/", {
        method: "POST", token, familyGroupId: getFamilyGroupId(),
        body: JSON.stringify({ source_object_type: item.source_object_type, source_object_id: item.source_object_id }),
      }).catch(() => undefined);
      window.dispatchEvent(new Event("fos:notifications"));
    }
    setGroup({ type: item.source_object_type, id: item.source_object_id, title: item.title });
  }

  /** Mark every unread notice read, within the app and tags chosen. Ones needing an answer stay. */
  async function readAll() {
    const token = getToken();
    if (!token) return;
    try {
      const body: Record<string, string> = {};
      if (app) body.app = app;
      if (tags.length) body.tag = tags.join(",");
      const done = await apiFetch<{ marked: number; need_acknowledging: number }>("/notifications/read-all/", {
        method: "POST", token, familyGroupId: getFamilyGroupId(), body: JSON.stringify(body),
      });
      setNotice(!done.marked && !done.need_acknowledging ? "Nothing unread." : `Marked ${done.marked} as read.${done.need_acknowledging ? ` ${done.need_acknowledging} still need acknowledging.` : ""}`);
      load(filter, tags, app);
      window.dispatchEvent(new Event("fos:notifications"));
    } catch (err) {
      setError((err as Error).message);
    }
  }

  function toggleTag(id: string) {
    setTags((current) => (current.includes(id) ? current.filter((t) => t !== id) : [...current, id]));
  }

  async function openNotice(item: Notification, go = true) {
    const token = getToken();
    const familyGroupId = getFamilyGroupId();
    if (!token) return;
    const now = await apiFetch<NoticeTarget>(`/notifications/${item.id}/`, { token, familyGroupId }).catch(() => null);
    if (!now) return setError("That didn't open. Try again.");
    // Asked each time: what it's about may have been closed since the list loaded.
    const href = go ? hrefOfNotice(now) : undefined;
    if (href) router.push(href);
    setItems((current) =>
      current.map((row) => (row.id === item.id ? { ...row, status: "read" } : row)),
    );
    window.dispatchEvent(new Event("fos:notifications"));
  }

  async function acknowledge(id: string) {
    const token = getToken();
    const familyGroupId = getFamilyGroupId();
    if (!token) return;
    await apiFetch(`/notifications/${id}/acknowledge/`, {
      method: "POST",
      token,
      familyGroupId,
    });
    load(filter, tags, app);
    window.dispatchEvent(new Event("fos:notifications"));
  }

  const oldest = items[items.length - 1]?.created_at;
  const groups = groupByDay(items);

  return (
    <div className="inbox">
      <PageHeader
        title={circle ? "Circle notifications" : "Notifications"}
        intro={circle ? "Notices about Family Circle: the wider family's accounts and phones. Kept apart from the family's." : "What each department has sent you, from the family app and Family Circle."}
        action={<Button type="button" variant="secondary" onClick={() => void readAll()}>Mark all as read</Button>}
        note="Notifications are deliveries. They are separate from the activity feed and the audit record."
      />
      {error ? <ErrorText>{error}</ErrorText> : null}
      {notice ? (
        <Notice onDismiss={() => { setNotice(null); setUndo(null); }}>
          {notice}
          {undo ? <> <button className="ui-btn small secondary" type="button" onClick={() => void restore(undo)}>Undo</button></> : null}
        </Notice>
      ) : null}
      {group ? (
        <div className="filters">
          <p className="muted" style={{ margin: 0 }}>Updates about {group.title}</p>
          <button className="ui-btn secondary small" type="button" onClick={() => setGroup(null)}>All notifications</button>
        </div>
      ) : (
      <div className="filters">
        <div className="segmented" role="radiogroup" aria-label="Show">
          {FILTERS.map((item) => (
            <button key={item.id} type="button" role="radio" aria-checked={filter === item.id} onClick={() => setFilter(item.id)}>
              {item.label}
            </button>
          ))}
        </div>
        {circle ? null : (
          <div className="segmented" role="radiogroup" aria-label="App">
            {APPS.map((a) => (
              <button key={a.id || "all"} type="button" role="radio" aria-checked={app === a.id} onClick={() => setApp(a.id)}>
                {a.label}
              </button>
            ))}
          </div>
        )}
        <div className="tag-filter" role="group" aria-label="Tags">
          <button type="button" className="tag-chip" aria-pressed={tags.length === 0} onClick={() => setTags([])}>
            Every tag
          </button>
          {TAGS.map((t) => (
            <button key={t.id} type="button" className="tag-chip" aria-pressed={tags.includes(t.id)} onClick={() => toggleTag(t.id)}>
              {t.label}
            </button>
          ))}
        </div>
      </div>
      )}
      {items.length === 0 && !error ? <p className="empty-line">{group ? "No notifications about this." : filter === "unread" ? "Nothing unread." : filter === "read" ? "Nothing read yet." : "Inbox empty."}</p> : null}
      {groups.map(([day, rows]) => (
        <section key={day} className="inbox-day" aria-label={day}>
          <h2 className="inbox-day-title">{day}</h2>
          <ul className="inbox-list">
            {rows.map((item) => {
              const href = hrefOfNotice(item);
              const unread = item.status === "pending" || item.status === "delivered" || (!group && (item.group_unread || 0) > 0);
              const needsAck = item.requires_acknowledgement && item.status !== "acknowledged";
              const many = !group && (item.group_count || 1) > 1 && Boolean(item.source_object_id);
              const body = (
                <>
                  <span className="inbox-title">{many ? `${item.group_count} updates · ${item.title}` : item.title}</span>
                  {item.body && !many ? <span className="inbox-body">{item.body}</span> : null}
                  <span className="inbox-meta">
                    <NoticeIcon look={item.look} />
                    {!circle && item.app === "circle" ? <span className="tag-label">Family Circle</span> : null}
                    {item.tag ? <span className={`tag-label tag-${item.tag}`}>{TAG_LABEL[item.tag] || item.tag}</span> : null}
                    {(noticeFrom(item.look) ?? DEPARTMENT_LABELS[item.department]) || "General"} · <time dateTime={item.created_at}>{formatRelative(item.created_at)}</time>
                    {item.priority && !["normal", "low"].includes(item.priority) ? ` · ${labelFor(item.priority)} priority` : ""}
                  </span>
                </>
              );
              return (
                <li key={item.id} className={unread ? "inbox-item unread" : "inbox-item"}>
                  <span className="inbox-dot" {...(unread ? { role: "img", "aria-label": "Unread" } : { "aria-hidden": true })} />
                  {many ? (
                    <button type="button" className="inbox-main" onClick={() => void openGroup(item)}>{body}</button>
                  ) : href ? (
                    <Link href={href} className="inbox-main" onClick={(e) => {
                      const elsewhere = e.metaKey || e.ctrlKey || e.shiftKey; // a new tab opens the link itself
                      if (!elsewhere) e.preventDefault();
                      void openNotice(item, !elsewhere);
                    }}>{body}</Link>
                  ) : (
                    <button type="button" className="inbox-main" onClick={() => void openNotice(item)}>{body}</button>
                  )}
                  {needsAck ? (
                    <button className="ui-btn small" type="button" onClick={() => acknowledge(item.id)}>Acknowledge</button>
                  ) : item.status === "acknowledged" ? (
                    <span className="muted small">Acknowledged</span>
                  ) : null}
                  <ActionMenu
                    label={`More for ${item.title}`}
                    actions={[
                      { label: "Dismiss", hidden: needsAck, onSelect: () => void dismiss(item) },
                      { label: "Snooze for an hour", hidden: item.can_mute === false || needsAck, onSelect: () => void act(`/notifications/${item.id}/snooze/`, { until: "1h" }, "Snoozed for an hour.") },
                      { label: "Snooze until tonight (20:00)", hidden: item.can_mute === false || needsAck, onSelect: () => void act(`/notifications/${item.id}/snooze/`, { until: "tonight" }, "Snoozed until tonight.") },
                      { label: "Snooze until tomorrow (08:00)", hidden: item.can_mute === false || needsAck, onSelect: () => void act(`/notifications/${item.id}/snooze/`, { until: "morning" }, "Snoozed until tomorrow morning.") },
                      { label: "Mute this record", hidden: item.can_mute === false || !item.source_object_id,
                        onSelect: () => void act("/notifications/mutes/", { notification_id: item.id, scope: "record" }, "Muted. Switch it back on under Muted.") },
                      { label: `Mute ${area(item.department)}`, hidden: item.can_mute === false,
                        onSelect: () => void act("/notifications/mutes/", { notification_id: item.id, scope: "area" }, `${area(item.department)} muted. Switch it back on under Muted.`) },
                    ]}
                  />
                </li>
              );
            })}
          </ul>
        </section>
      ))}
      {more && oldest ? (
        <button className="ui-btn secondary" type="button" onClick={() => load(filter, tags, app, oldest, group)}>
          Earlier notices
        </button>
      ) : null}
    </div>
  );
}

function groupByDay(items: Notification[]): [string, Notification[]][] {
  const map = new Map<string, Notification[]>();
  const today = new Date().toDateString();
  const yesterday = new Date(Date.now() - 86_400_000).toDateString();
  for (const item of items) {
    const d = new Date(item.created_at);
    const key = d.toDateString() === today ? "Today" : d.toDateString() === yesterday ? "Yesterday" : formatDate(d, { weekday: true });
    map.set(key, [...(map.get(key) || []), item]);
  }
  return [...map.entries()];
}
