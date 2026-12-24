"use client";

/**
 * D08 external guest RSVP. The link's token sits after "#" (never sent to a
 * server or logged) and is posted in the request body. Guests see only the
 * event basics and their own answer (rule 13).
 */
import { Mark } from "@/components/brand/Mark";
import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";

type GuestView = { guest: string; title: string; starts_at: string; ends_at: string; timezone: string; location: string; status: string; response: string; note: string };

export default function RsvpPage() {
  const [token, setToken] = useState("");
  const [view, setView] = useState<GuestView | null>(null);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    const t = new URLSearchParams(window.location.hash.slice(1)).get("token") || "";
    void Promise.resolve().then(() => {
      if (!t) {
        setError("This page needs the link from your invitation email.");
        return;
      }
      setToken(t);
      apiFetch<GuestView>("/calendar/rsvp/", { method: "POST", body: JSON.stringify({ token: t }) })
        .then((v) => {
          setView(v);
          setNote(v.note);
        })
        .catch((err: Error) => setError(err.message));
    });
  }, []);

  async function answer(response: string) {
    setError(null);
    try {
      setView(await apiFetch<GuestView>("/calendar/rsvp/", { method: "POST", body: JSON.stringify({ token, response, note }) }));
      setSaved(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save your answer");
    }
  }

  const label: Record<string, string> = { pending: "not answered yet", accepted: "coming", tentative: "maybe", declined: "not coming", waitlisted: "on the waiting list" };

  return (
    <div className="login-page">
      <div className="panel login-card">
        <p className="login-brand"><Mark size={24} />FamilyOS</p>
        {view ? (
          <>
            <h1>{view.title}</h1>
            <p>Hello {view.guest}.</p>
            <p className="muted">
              {new Date(view.starts_at).toLocaleString("en-GB", { dateStyle: "full", timeStyle: "short" })} ({view.timezone})
              {view.location ? ` · ${view.location}` : ""}
            </p>
            {view.status === "cancelled" ? <p role="alert">This event was cancelled.</p> : (
              <>
                <p>Your answer: <strong>{label[view.response] ?? view.response}</strong></p>
                <label className="field">
                  Note to the organisers (optional)
                  <input value={note} onChange={(e) => setNote(e.target.value)} />
                </label>
                <div style={{ display: "flex", gap: 8 }}>
                  <button className="btn" onClick={() => void answer("accepted")}>I&apos;ll come</button>
                  <button className="btn ghost" onClick={() => void answer("tentative")}>Maybe</button>
                  <button className="btn ghost" onClick={() => void answer("declined")}>I can&apos;t come</button>
                </div>
                {saved ? <p role="status" className="muted">Thank you, the organisers have your answer.</p> : null}
              </>
            )}
          </>
        ) : (
          <>
            <h1>Invitation</h1>
            {!error ? <p className="muted" role="status">Checking the invitation</p> : null}
          </>
        )}
        {error ? <p role="alert" style={{ color: "var(--danger)" }}>{error}</p> : null}
      </div>
    </div>
  );
}
