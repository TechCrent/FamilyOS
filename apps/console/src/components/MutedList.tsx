"use client";

/**
 * What you've muted (Batch 15, G1). Muted notices still arrive, already read; they just don't alert you.
 * Emergencies and security alerts can never be muted.
 */
import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { ErrorText } from "@/components/ui/ErrorText";

type Mute = { id: string; scope: "record" | "area"; area: string; label: string };

export function MutedList() {
  const [mutes, setMutes] = useState<Mute[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    const token = getToken();
    if (!token) return;
    apiFetch<Mute[]>("/notifications/mutes/", { token, familyGroupId: getFamilyGroupId() })
      .then(setMutes)
      .catch((err: Error) => setError(err.message));
  }, []);

  useEffect(() => {
    void Promise.resolve().then(load);
    window.addEventListener("fos:notifications", load);
    return () => window.removeEventListener("fos:notifications", load);
  }, [load]);

  async function unmute(id: string) {
    const token = getToken();
    if (!token) return;
    try {
      await apiFetch(`/notifications/mutes/${id}/`, { method: "DELETE", token, familyGroupId: getFamilyGroupId() });
      load();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <section aria-labelledby="muted-title">
      <h2 id="muted-title" className="inbox-day-title">Muted</h2>
      {error ? <ErrorText>{error}</ErrorText> : null}
      {mutes === null ? null : mutes.length === 0 ? (
        <p className="empty-line">Nothing muted. Use a notification&apos;s More menu to mute it.</p>
      ) : (
        <ul className="inbox-list">
          {mutes.map((m) => (
            <li key={m.id} className="inbox-item">
              <span className="inbox-main">
                <span className="inbox-title">{m.scope === "area" ? m.area : m.label}</span>
                <span className="inbox-meta">{m.scope === "area" ? "Everything from this area" : m.area}</span>
              </span>
              <button className="ui-btn small secondary" type="button" onClick={() => void unmute(m.id)}>Unmute</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
