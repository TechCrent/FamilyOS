"use client";

/**
 * The family's sign-in safety, for the console.
 *
 * Devices, sessions, two-step sign-in and sign-in alerts for every member. Never passwords,
 * codes or vault contents. Ending sessions, approving or revoking devices and clearing
 * lockouts ask for the console's password every time. The steward's family-app devices and
 * sessions are listed like anyone's; the console account's own are under "This console".
 */
import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { Button } from "@/components/ui/Button";
import { ErrorText } from "@/components/ui/ErrorText";
import { LoadState } from "@/components/ui/LoadState";
import { PeopleField, usePeopleFilter } from "@/components/ui/PeopleFilter";
import { ExpandableList } from "@/components/ui/Expandable";
import { Status } from "@/components/ui/Status";
import { askText } from "@/components/ui/ask";
import { useToast } from "@/components/ui/Toast";
import { formatDate, formatDateTime, formatRelative, labelFor, statusTone, type StatusTone } from "@/lib/format";
import { SearchSelect } from "@/components/ui/SearchSelect";

function call<T>(path: string, body?: unknown) {
  return apiFetch<T>(path, {
    token: getToken(),
    familyGroupId: getFamilyGroupId(),
    method: body === undefined ? "GET" : "POST",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

function withPeople(path: string, people: string[], extra: Record<string, string> = {}) {
  const params = new URLSearchParams(extra);
  if (people.length) params.set("person", people.join(","));
  const q = params.toString();
  return q ? `${path}?${q}` : path;
}

/** Ask for the console's password, then act. */
async function withPassword(title: string, act: (password: string) => Promise<unknown>) {
  const password = await askText("Your console password", { title, secret: true });
  if (!password?.trim()) return false;
  await act(password);
  return true;
}

/** Shared loading, error and toast handling for each section. */
function useSection<T>(path: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const toast = useToast();
  const load = useCallback(() => {
    call<T>(path).then((d) => { setData(d); setError(null); }).catch((e: Error) => setError(e.message));
  }, [path]);
  useEffect(() => { load(); }, [load]);
  const act = useCallback(async (fn: () => Promise<unknown>, done: string) => {
    setError(null);
    try {
      const ok = await fn();
      if (ok === false) return;
      toast(done);
      load();
    } catch (e) {
      setError((e as Error).message);
    }
  }, [load, toast]);
  return { data, error, act };
}

function PeopleFilterRow({ children }: { children?: React.ReactNode }) {
  return <div className="filters">{children}</div>;
}

// ---------------------------------------------------------------- phones

type Phone = { id: string; device_label: string; platform: string; status: string; last_seen_at: string | null; created_at: string; phone_lock?: { since: string; last_used_at: string | null } | null; same_phone?: { label: string; old_device_id: string; old_label: string } | null };
type PersonPhones = { username: string; person_id: string | null; steward: boolean; name: string; realm: string; count: number; devices: Phone[] };

/** The last used phone first; phones never used come after, newest added first. */
function latestFirst(a: Phone, b: Phone) {
  const used = (p: Phone) => (p.last_seen_at ? Date.parse(p.last_seen_at) : 0);
  return used(b) - used(a) || Date.parse(b.created_at) - Date.parse(a.created_at);
}

export function Devices({ app }: { app?: Mode } = {}) {
  const [familyPeople, setPeople] = usePeopleFilter();
  const people = app === "circle" ? [] : familyPeople;
  const [appFilter, setAppFilter] = useState("");
  // Waiting phones on their own by default whenever any are waiting.
  const [choice, setWaitingOnly] = useState<boolean | null>(null);
  const { data, error, act } = useSection<{ people: PersonPhones[] }>(withPeople("/auth/console/devices/", people, (app || appFilter) ? { app: app || appFilter } : {}));
  const waiting = (data?.people || []).reduce((n, p) => n + p.devices.filter((d) => d.status === "pending").length, 0);
  const waitingOnly = choice ?? waiting > 0;
  const rows = (data?.people || [])
    .map((p) => ({ ...p, devices: waitingOnly ? p.devices.filter((d) => d.status === "pending") : p.devices }))
    .filter((p) => p.devices.length)
    // People with a waiting phone come first.
    .sort((a, b) => Number(b.devices.some((d) => d.status === "pending")) - Number(a.devices.some((d) => d.status === "pending")));

  return (
    <>
      <PeopleFilterRow>
        {app === "circle" ? null : <PeopleField value={people} onChange={setPeople} />}
        {app ? null : (
          <SearchSelect aria-label="App" value={appFilter} onChange={(e) => setAppFilter(e.target.value)}>
            {APPS.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}
          </SearchSelect>
        )}
        <label className="inline-check">
          <input type="checkbox" checked={waitingOnly} onChange={(e) => setWaitingOnly(e.target.checked)} /> Waiting for approval only{waiting ? ` (${waiting})` : ""}
        </label>
      </PeopleFilterRow>
      {error ? <ErrorText>{error}</ErrorText> : null}
      {!data && !error ? <LoadState label="Loading devices" /> : null}
      {data && !rows.length ? <p className="empty-line">{waitingOnly ? "No devices waiting." : "No devices yet."}</p> : null}
      <ul className="record-cards">
        {rows.map((p) => (
          <li key={p.username} className="record-card">
            <div className="record-card-head">
              <strong>{p.name}</strong>
              <span className="muted small">{p.username}{p.steward ? " · the steward (family app)" : ""}</span>
            </div>
            <ExpandableList
              items={[...p.devices].sort(latestFirst)}
              keyOf={(d) => d.id}
              noun={["device", "devices"]}
              render={(d) => (
                <>
                  <span>
                    <strong>{d.device_label || "Unnamed device"}</strong>
                    <span className="muted small block">
                      {d.platform || "Unknown type"} · added {formatDate(d.created_at)}{d.last_seen_at ? ` · last used ${formatRelative(d.last_seen_at)}` : ""}
                    </span>
                  </span>
                  <span className="cluster">
                    {d.status === "pending" && d.same_phone ? <Status tone="info">{d.same_phone.label}</Status> : null}
                    <Status tone={statusTone(d.status)}>{labelFor(d.status)}</Status>
                    {d.phone_lock ? <Status tone="success">Phone lock on</Status> : null}
                    {d.status === "pending" || d.status === "revoked" ? (
                      <Button size="small" onClick={() => void act(() => withPassword(d.status === "pending" && d.same_phone ? `Approve, and remove the old entry (${d.same_phone.old_label || "same phone"})` : "Approve this device", (password) => call(`/auth/devices/${d.id}/authorise/`, { password, replace_old: d.status === "pending" && !!d.same_phone })), d.status === "pending" && d.same_phone ? "Approved. The old entry for this phone is gone." : "Device approved.")}>
                        {d.status === "pending" ? "Approve" : "Approve again"}
                      </Button>
                    ) : null}
                    {d.status === "authorised" ? (
                      <Button size="small" variant="destructive" onClick={() => void act(async () => {
                        const reason = await askText("Why are you revoking this device? They are told.", { title: "Revoke device" });
                        if (!reason?.trim()) return false;
                        return withPassword("Revoke device", (password) => call(`/auth/devices/${d.id}/revoke/`, { password, reason }));
                      }, "Device revoked. Its sessions have ended.")}>
                        Revoke
                      </Button>
                    ) : null}
                  </span>
                </>
              )}
            />
          </li>
        ))}
      </ul>
    </>
  );
}

// ---------------------------------------------------------------- sessions

type Session = { id: string; person_id: string | null; name: string; username: string; surface: string; device: string | null; started_at: string; last_active_at: string; locked: boolean; ip_address: string | null; steward: boolean };
const SURFACES = [{ id: "", label: "Any app" }, { id: "family", label: "Family app" }, { id: "outsider", label: "Family Circle" }];
/** What a session's app is called (the server's surface values stay internal). */
const SURFACE_LABEL: Record<string, string> = { family: "Family app", outsider: "Family Circle", console: "Console" };
/** Family or Circle management: Circle mode fixes the app. */
export type Mode = "family" | "circle";
const APPS = [{ id: "", label: "Any app" }, { id: "family", label: "Family app" }, { id: "circle", label: "Family Circle" }];

export function Sessions({ app }: { app?: Mode } = {}) {
  const [familyPeople, setPeople] = usePeopleFilter();
  const people = app === "circle" ? [] : familyPeople;
  const [chosen, setSurface] = useState("");
  const surface = app ? (app === "circle" ? "outsider" : "family") : chosen;
  const { data, error, act } = useSection<Session[]>(withPeople("/auth/console/sessions/", people, surface ? { surface } : {}));
  const byPerson = new Map<string, Session[]>();
  for (const s of data || []) byPerson.set(s.username, [...(byPerson.get(s.username) || []), s]);

  return (
    <>
      <PeopleFilterRow>
        {app === "circle" ? null : <PeopleField value={people} onChange={setPeople} />}
        {app ? null : <SearchSelect aria-label="App" value={surface} onChange={(e) => setSurface(e.target.value)}>
          {SURFACES.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
        </SearchSelect>}
      </PeopleFilterRow>
      {error ? <ErrorText>{error}</ErrorText> : null}
      {!data && !error ? <LoadState label="Loading sessions" /> : null}
      {data && !data.length ? <p className="empty-line">Nobody is signed in.</p> : null}
      <ul className="record-cards">
        {[...byPerson.entries()].map(([username, list]) => {
          const first = list[0];
          return (
            <li key={username} className="record-card">
              <div className="record-card-head">
                <strong>{first.name}</strong>
                {first.person_id ? (
                  <Button size="small" variant="destructive" onClick={() => void act(() => withPassword(`Sign ${first.name} out everywhere`, (password) => call(`/auth/console/people/${first.person_id}/end-sessions/`, { password })), "Signed out everywhere. They have been told.")}>
                    Sign out everywhere
                  </Button>
                ) : null}
              </div>
              {first.steward ? <p className="muted small">The steward. Only their family-app sessions are listed; the console&apos;s are separate.</p> : null}
              <ExpandableList
                items={list}
                keyOf={(s) => s.id}
                noun={["session", "sessions"]}
                render={(s) => (
                  <>
                    <span>
                      <strong>{s.device || "Unknown device"}</strong>
                      <span className="muted small block">
                        {SURFACE_LABEL[s.surface] || labelFor(s.surface)} · last active {formatRelative(s.last_active_at)} · since {formatDateTime(s.started_at)}
                        {s.ip_address ? ` · ${s.ip_address}` : ""}
                      </span>
                    </span>
                    <span className="cluster">
                      {s.locked ? <Status tone="warning">Locked</Status> : null}
                      <Button size="small" variant="secondary" onClick={() => void act(() => withPassword("End this session", (password) => call(`/auth/console/sessions/${s.id}/end/`, { password })), "Session ended. They have been told.")}>
                        End session
                      </Button>
                    </span>
                  </>
                )}
              />
            </li>
          );
        })}
      </ul>
    </>
  );
}

// ---------------------------------------------------------------- sign-in protection

type Protection = { person_id: string | null; name: string; username: string; child: boolean; two_step: "on" | "due" | "overdue" | "not_set" | "exempt"; due_at: string | null; backup_codes_left: number; password_changed_at: string | null; phones: number };
const TWO_STEP: Record<Protection["two_step"], [string, StatusTone]> = {
  on: ["On", "success"], due: ["Due", "warning"], overdue: ["Overdue: blocked until set up", "danger"], not_set: ["Off", "warning"], exempt: ["Not required (child)", "neutral"],
};

export function SignInProtection() {
  const [people, setPeople] = usePeopleFilter();
  const [missingOnly, setMissingOnly] = useState(false);
  const { data, error, act } = useSection<Protection[]>(withPeople("/auth/console/protection/", people));
  const rows = (data || []).filter((r) => !missingOnly || ["due", "overdue", "not_set"].includes(r.two_step));
  const missing = (data || []).filter((r) => ["due", "overdue", "not_set"].includes(r.two_step)).length;

  return (
    <>
      <p className="muted">
        Two-step sign-in is required for every adult. Each adult has 14 days from when it first reaches them; after that they can
        only set it up or sign out until it&apos;s on. Children are exempt.
      </p>
      <PeopleFilterRow>
        <PeopleField value={people} onChange={setPeople} />
        <label className="inline-check">
          <input type="checkbox" checked={missingOnly} onChange={(e) => setMissingOnly(e.target.checked)} /> Without two-step only{missing ? ` (${missing})` : ""}
        </label>
      </PeopleFilterRow>
      {error ? <ErrorText>{error}</ErrorText> : null}
      {!data && !error ? <LoadState label="Loading sign-in protection" /> : null}
      {data && !rows.length ? <p className="empty-line">{missingOnly ? "Every adult has two-step sign-in on." : "No app accounts yet."}</p> : null}
      {rows.length ? (
        <table className="data-table">
          <thead>
            <tr><th>Person</th><th>Two-step sign-in</th><th>Backup codes</th><th>Password changed</th><th>Devices</th><th><span className="sr-only">Actions</span></th></tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const [label, tone] = TWO_STEP[r.two_step];
              return (
                <tr key={r.username}>
                  <td><strong>{r.name}</strong><span className="muted small block">{r.username}</span></td>
                  <td>
                    <Status tone={tone}>{label}</Status>
                    {r.due_at && r.two_step !== "on" ? <span className="muted small block">by {formatDate(r.due_at)}</span> : null}
                  </td>
                  <td>{r.two_step === "on" ? r.backup_codes_left : "—"}</td>
                  <td>{r.password_changed_at ? formatDate(r.password_changed_at) : "Never changed"}</td>
                  <td>{r.phones}</td>
                  <td>
                    {["due", "overdue", "not_set"].includes(r.two_step) && r.person_id ? (
                      <Button size="small" variant="secondary" onClick={() => void act(() => call(`/auth/console/protection/${r.person_id}/nudge/`, {}), `${r.name} has been reminded.`)}>
                        Remind
                      </Button>
                    ) : null}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      ) : null}
    </>
  );
}

// ---------------------------------------------------------------- sign-in alerts

type Alert = { id: string; kind: string; label: string; problem: boolean; person_id: string | null; name: string | null; username: string | null; device: string | null; ip_address: string | null; at: string; still_locked?: boolean };

export function SignInAlerts({ app }: { app?: Mode } = {}) {
  const [familyPeople, setPeople] = usePeopleFilter();
  const people = app === "circle" ? [] : familyPeople;
  const [appFilter, setAppFilter] = useState("");
  const [problemsOnly, setProblemsOnly] = useState(false);
  const [days, setDays] = useState("30");
  const { data, error, act } = useSection<Alert[]>(withPeople("/auth/console/sign-in-alerts/", people, { days, ...(problemsOnly ? { problems: "1" } : {}), ...((app || appFilter) ? { app: app || appFilter } : {}) }));
  // The server says whether a lockout is still active; only the newest row offers Clear.
  const offered = new Set<string>();

  return (
    <>
      <PeopleFilterRow>
        {app === "circle" ? null : <PeopleField value={people} onChange={setPeople} />}
        {app ? null : (
          <SearchSelect aria-label="App" value={appFilter} onChange={(e) => setAppFilter(e.target.value)}>
            {APPS.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}
          </SearchSelect>
        )}
        <SearchSelect aria-label="Period" value={days} onChange={(e) => setDays(e.target.value)}>
          <option value="1">Last day</option>
          <option value="7">Last 7 days</option>
          <option value="30">Last 30 days</option>
          <option value="90">Last 90 days</option>
        </SearchSelect>
        <label className="inline-check">
          <input type="checkbox" checked={problemsOnly} onChange={(e) => setProblemsOnly(e.target.checked)} /> Problems only
        </label>
      </PeopleFilterRow>
      {error ? <ErrorText>{error}</ErrorText> : null}
      {!data && !error ? <LoadState label="Loading sign-in alerts" /> : null}
      {data && !data.length ? <p className="empty-line">Nothing to report.</p> : null}
      <ol className="timeline">
        {(data || []).map((a) => (
          <li key={a.id} className={a.problem ? "timeline-item marked" : "timeline-item"}>
            <span className="timeline-body">
              <span className="timeline-title">{a.name || a.username || "Unknown account"}: {a.label}</span>
              <span className="timeline-meta">
                <time dateTime={a.at}>{formatDateTime(a.at)}</time>
                {a.device ? ` · ${a.device}` : ""}
                {a.ip_address ? ` · ${a.ip_address}` : ""}
              </span>
              {a.kind === "login_locked_out" && a.person_id && a.still_locked && !offered.has(a.person_id) && offered.add(a.person_id) ? (
                <span>
                  <Button size="small" variant="secondary" onClick={() => void act(() => withPassword("Clear the lockout", (password) => call(`/auth/console/people/${a.person_id}/unlock/`, { password })), "Lockout cleared. They have been told.")}>
                    Clear lockout
                  </Button>
                </span>
              ) : null}
            </span>
          </li>
        ))}
      </ol>
    </>
  );
}
