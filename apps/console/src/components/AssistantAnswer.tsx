"use client";

import { useEffect, useState } from "react";
import { AnswerText } from "@/components/AnswerText";
import { apiFetch, authFetch } from "@/lib/api";
import { pageFor } from "@/lib/navigation";
import { getFamilyGroupId, getToken } from "@/lib/session";

/** The assistant (Batch 11). The server says whether it can be used; until it's set up it shows "Coming soon". */
export type AssistantStatus = {
  status: "coming_soon" | "blocked" | "off_for_family" | "off_for_you" | "paused_cap" | "available";
  label: string;
  detail: string;
  available: boolean;
  /** Starting questions. */
  suggested?: string[];
  /** Questions kept until the limit started again, now ready to ask. */
  later?: { id: string; question: string; remind_at: string }[];
};
export type AnswerPart = { kind: "fact" | "summary" | "guess" | "phone" | "online"; text: string; sources: string[] };
/** `url` and `site`: a web page it drew on (stage 10). */
export type AnswerSource = { ref: string; type: string; id: string | null; title: string; available: boolean; url?: string; site?: string };
/** A suggestion opens an area, or one record the server has checked the person can open; "web": a web page. */
export type AnswerSuggestion = { label: string; area: string; record?: { type: string; id: string }; url?: string };
/** A picture found online, fetched through the server. */
export type AnswerPicture = { id: string; title: string; url: string; site: string; credit: string };

/** Only ordinary web pages are linked: the server checked them, and this checks again. */
function webAddress(url?: string): string | null {
  if (!url) return null;
  try {
    const u = new URL(url);
    return (u.protocol === "https:" || u.protocol === "http:") && !u.username && !u.password ? url : null;
  } catch {
    return null;
  }
}

function WebLink({ url, children, className }: { url?: string; children: React.ReactNode; className: string }) {
  const href = webAddress(url);
  return href ? <a className={className} href={href} target="_blank" rel="noopener noreferrer">{children}</a> : null;
}

/** One picture, through the server so its site never sees this browser. */
function Picture({ chat, picture }: { chat: string; picture: AnswerPicture }) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    let made: string | null = null;
    let live = true;
    authFetch(`/api/v1/assistant/conversations/${chat}/pictures/${picture.id}/`)
      .then((r) => (r.ok && (r.headers.get("content-type") || "").startsWith("image/") ? r.blob() : null))
      .then((b) => { if (b && live) { made = URL.createObjectURL(b); setSrc(made); } })
      .catch(() => undefined);
    return () => { live = false; if (made) URL.revokeObjectURL(made); };
  }, [chat, picture.id]);
  const href = webAddress(picture.url);
  return (
    <figure className="assistant-picture">
      {/* eslint-disable-next-line @next/next/no-img-element -- a fetched picture, not a static asset */}
      {src ? <img src={src} alt={picture.title} /> : <div className="assistant-picture-wait" />}
      <figcaption className="muted">
        {href ? <a href={href} target="_blank" rel="noopener noreferrer">{picture.title}</a> : picture.title}
        {picture.credit ? ` · ${picture.credit}` : ""}
      </figcaption>
    </figure>
  );
}

const PART_LABEL: Record<AnswerPart["kind"], string> = {
  fact: "From the records",
  summary: "Summary",
  guess: "Not from the records",
  phone: "From the phone",
  online: "From the internet",
};
/** What "Tell me more" asks. */
export const TELL_MORE = "Yes, give me the full breakdown";

/** Console pages a suggestion may open. Always the normal page, where the person does it themselves. */
const AREA_PAGES: Record<string, string> = {
  home: "/command-centre", documents: "/command-centre/documents", calendar: "/command-centre/calendar",
  tasks: "/command-centre/tasks", finance: "/command-centre/finance", contacts: "/command-centre/contacts",
  households: "/command-centre/households", education: "/command-centre/education",
  properties: "/command-centre/property", messages: "/command-centre/messages", approvals: "/command-centre/approvals",
  family: "/command-centre/members", businesses: "/command-centre/business", directory: "/command-centre/directory",
  governance: "/command-centre/governance", analytics: "/command-centre/analytics",
};

/** The assistant's status. `refreshKey` asks again when it changes, e.g. each time the palette opens. */
export function useAssistantStatus(refreshKey: unknown = 0): AssistantStatus | null {
  const [status, setStatus] = useState<AssistantStatus | null>(null);
  useEffect(() => {
    if (refreshKey === false) return;
    apiFetch<AssistantStatus>("/assistant/status/", { token: getToken(), familyGroupId: getFamilyGroupId() })
      .then(setStatus)
      .catch(() => setStatus(null));
  }, [refreshKey]);
  return status;
}

/** A "Coming soon" (or "Off", "Paused") tag beside an assistant control that can't be used yet. */
export function AssistantTag({ status }: { status: AssistantStatus | null }) {
  if (!status || status.available) return null;
  return <span className="badge" title={status.detail || undefined}>{status.status === "coming_soon" ? "Coming soon" : status.label}</span>;
}

/** An answer, each part marked with where it came from. */
export function AssistantAnswer({ parts, sources = [], suggestions = [], pictures = [], chat, checked = [], offer, onMore, onOpen }: {
  parts: AnswerPart[];
  pictures?: AnswerPicture[];
  /** The conversation: its pictures come through it. */
  chat?: string;
  sources?: AnswerSource[];
  suggestions?: AnswerSuggestion[];
  checked?: string[];
  /** A question offering the detailed breakdown; `onMore` asks for it. */
  offer?: string;
  onMore?: () => void;
  onOpen: (href: string) => void;
}) {
  const byRef = new Map(sources.map((s) => [s.ref, s]));
  return (
    <div className="assistant-answer">
      {parts.map((p, i) => (
        <div key={i} className={`assistant-part ${p.kind}`}>
          <span className="muted">
            {PART_LABEL[p.kind]}
            {p.sources.length ? ` · ${p.sources.map((r) => byRef.get(r)?.title || r).join(", ")}` : ""}
          </span>
          <AnswerText text={p.text} />
        </div>
      ))}
      {offer ? (
        <div>
          <p style={{ margin: "0 0 8px" }}>{offer}</p>
          {onMore ? <button type="button" className="ui-btn secondary small" onClick={onMore}>Tell me more</button> : null}
        </div>
      ) : null}
      {pictures.length && chat ? (
        <div className="assistant-pictures">{pictures.map((p) => <Picture key={p.id} chat={chat} picture={p} />)}</div>
      ) : null}
      {checked.length ? <p className="muted assistant-checked">Checked: {checked.join(", ")}</p> : null}
      {sources.length || suggestions.length ? (
        <div className="assistant-links">
          {sources.map((s) => {
            if (s.type === "WebPage") return <WebLink key={s.ref} url={s.url} className="ui-btn secondary small">{s.site || s.title}</WebLink>;
            const href = s.available && s.id ? pageFor({ type: s.type, id: s.id }) : null;
            return href ? (
              <button key={s.ref} type="button" className="ui-btn secondary small" onClick={() => onOpen(href)}>{s.title}</button>
            ) : <span key={s.ref} className="badge">{s.title}</span>;
          })}
          {suggestions.map((g) => {
            if (g.area === "web") return <WebLink key={g.url} url={g.url} className="ui-btn quiet small">{g.label}</WebLink>;
            const href = g.record ? pageFor({ type: g.record.type, id: g.record.id }) : AREA_PAGES[g.area];
            return href ? (
              <button key={g.record ? `${g.record.type}:${g.record.id}` : g.area} type="button" className="ui-btn quiet small"
                onClick={() => onOpen(href)}>{g.label}</button>
            ) : null;
          })}
        </div>
      ) : null}
    </div>
  );
}
