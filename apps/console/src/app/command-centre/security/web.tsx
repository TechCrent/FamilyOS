"use client";

/** The family app on the web (ADR 0007): who may use it, for how long, and browsers waiting to be let in. */
import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { Button } from "@/components/ui/Button";
import { ErrorText } from "@/components/ui/ErrorText";
import { LoadState } from "@/components/ui/LoadState";
import { Status } from "@/components/ui/Status";
import { askText } from "@/components/ui/ask";
import { useToast } from "@/components/ui/Toast";
import { formatRelative } from "@/lib/format";

type Person = {
  account_id: string; name: string; username: string; enabled: boolean; daily_minutes: number | null; has_phone_app: boolean;
  used_seconds_today?: number; passkeys?: number; browsers?: number;
};
type Overview = { is_open: boolean; daily_minutes: number | null; address: string; people: Person[] };
type Waiting = { id: string; name: string; username: string; browser: string; purpose: "start" | "recover" | "browser"; ip_address: string | null; asked_at: string };

const PURPOSE = { start: "First sign-in", recover: "Lost their passkeys", browser: "Another browser" };
const CHECK_EVERY_MS = 10000;

function call<T>(path: string, body?: unknown) {
  return apiFetch<T>(`/family-web/console/${path}`, {
    token: getToken(), familyGroupId: getFamilyGroupId(), method: body === undefined ? "GET" : "POST",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

const hours = (minutes: number) => `${Number((minutes / 60).toFixed(1))} ${minutes === 60 ? "hour" : "hours"}`;

/** Hours typed by the console, in minutes; null when left empty, undefined when cancelled. */
async function askHours(title: string, now: number | null, empty: string): Promise<number | null | undefined> {
  const typed = await askText(`Hours a day (leave empty for ${empty}). Now: ${now === null ? empty : hours(now)}`, { title });
  if (typed === null || typed === undefined) return undefined;
  if (!typed.trim()) return null;
  const value = Number(typed.trim().replace(",", "."));
  if (!Number.isFinite(value) || value < 0 || value > 24) throw new Error("Enter a number of hours from 0 to 24.");
  return Math.round(value * 60);
}

function timeWords(p: Person, usual: number | null) {
  if (!p.has_phone_app) return "No daily limit, no Android app";
  const limit = p.daily_minutes ?? usual;
  return limit === null ? "No daily limit" : `${hours((p.used_seconds_today || 0) / 60)} used today of ${hours(limit)}`;
}

export function WebVersion() {
  const [data, setData] = useState<Overview | null>(null);
  const [waiting, setWaiting] = useState<Waiting[]>([]);
  const [code, setCode] = useState<{ name: string; code: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const toast = useToast();

  const load = useCallback(async () => {
    try {
      const [overview, asking] = await Promise.all([call<Overview>(""), call<Waiting[]>("waiting/")]);
      setData(overview);
      setWaiting(asking);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = setInterval(() => void call<Waiting[]>("waiting/").then(setWaiting).catch(() => undefined), CHECK_EVERY_MS);
    return () => clearInterval(timer);
  }, [load]);

  async function act(work: () => Promise<string | null>) {
    setError(null);
    try {
      const done = await work();
      if (done) toast(done);
    } catch (e) {
      setError((e as Error).message);
    }
    await load();
  }

  const approve = (w: Waiting) => act(async () => {
    const number = await askText(`The six-digit number on ${w.name}'s screen. Ask them to read it out.`, { title: "Approve this browser" });
    if (!number?.trim()) return null;
    await call(`waiting/${w.id}/`, { approve: true, number: number.replace(/\s/g, "") });
    return "Browser approved.";
  });

  const refuse = (w: Waiting) => act(async () => {
    await call(`waiting/${w.id}/`, { approve: false });
    return "Browser refused.";
  });

  const person = (p: Person, body: unknown, done: string) => act(async () => {
    await call(`people/${p.account_id}/`, body);
    return done;
  });

  const makeCode = (p: Person) => act(async () => {
    const made = await call<{ code: string }>(`people/${p.account_id}/code/`, {});
    setCode({ name: p.name, code: made.code });
    return null;
  });

  if (!data) return error ? <ErrorText>{error}</ErrorText> : <LoadState label="Loading the web version" />;
  return (
    <>
      {error ? <ErrorText>{error}</ErrorText> : null}
      <ul className="record-cards">
        <li className="record-card">
          <div className="record-card-head">
            <strong>The web version is {data.is_open ? "on" : "off"}</strong>
            <span className="muted small">{data.address.replace(/^https?:\/\//, "")}</span>
          </div>
          <p className="muted small">{data.daily_minutes === null ? "No daily limit." : `People with the Android app get ${hours(data.daily_minutes)} a day. Everyone else has no daily limit.`}</p>
          <div className="cluster">
            <Button size="small" variant={data.is_open ? "destructive" : undefined} onClick={() => void act(async () => {
              await call("", { is_open: !data.is_open });
              return data.is_open ? "Switched off. Everyone on the web is signed out." : "Switched on.";
            })}>{data.is_open ? "Switch off for everyone" : "Switch on"}</Button>
            <Button size="small" onClick={() => void act(async () => {
              const minutes = await askHours("The usual daily limit", data.daily_minutes, "no limit");
              if (minutes === undefined) return null;
              await call("", { daily_minutes: minutes });
              return "Daily limit changed.";
            })}>Change the daily limit</Button>
          </div>
        </li>
        {waiting.map((w) => (
          <li key={w.id} className="record-card">
            <div className="record-card-head">
              <strong>{w.name}&apos;s browser is waiting</strong>
              <Status tone="warning">{PURPOSE[w.purpose]}</Status>
            </div>
            <p className="muted small">{w.browser}{w.ip_address ? ` · ${w.ip_address}` : ""} · asked {formatRelative(w.asked_at)}</p>
            <div className="cluster">
              <Button size="small" onClick={() => void approve(w)}>Approve</Button>
              <Button size="small" variant="destructive" onClick={() => void refuse(w)}>Refuse</Button>
            </div>
          </li>
        ))}
        {code ? (
          <li className="record-card">
            <div className="record-card-head"><strong>One-time code for {code.name}</strong></div>
            <p><code>{code.code}</code></p>
            <p className="muted small">Works once, for 24 hours. It&apos;s shown only now.</p>
            <div className="cluster"><Button size="small" onClick={() => setCode(null)}>Done</Button></div>
          </li>
        ) : null}
        {data.people.map((p) => (
          <li key={p.account_id} className="record-card">
            <div className="record-card-head">
              <strong>{p.name}</strong>
              <span className="muted small">{p.username}</span>
              <Status tone={p.enabled ? "success" : "neutral"}>{p.enabled ? "On" : "Off"}</Status>
            </div>
            {p.enabled ? (
              <p className="muted small">
                {timeWords(p, data.daily_minutes)}
                {` · ${p.passkeys} ${p.passkeys === 1 ? "passkey" : "passkeys"} · ${p.browsers} ${p.browsers === 1 ? "browser" : "browsers"}`}
              </p>
            ) : null}
            <div className="cluster">
              <Button size="small" variant={p.enabled ? "destructive" : undefined} onClick={() => void person(p, { enabled: !p.enabled }, p.enabled ? "Switched off. They're signed out of the web." : "Switched on.")}>{p.enabled ? "Switch off" : "Switch on"}</Button>
              {p.enabled ? <Button size="small" onClick={() => void makeCode(p)}>Make a one-time code</Button> : null}
              {p.enabled && p.has_phone_app ? (
                <Button size="small" onClick={() => void act(async () => {
                  const minutes = await askHours(`${p.name}'s daily limit`, p.daily_minutes, "the usual limit");
                  if (minutes === undefined) return null;
                  await call(`people/${p.account_id}/`, { daily_minutes: minutes });
                  return "Daily limit changed.";
                })}>Change their limit</Button>
              ) : null}
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}
