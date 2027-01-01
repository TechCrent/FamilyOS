"use client";

import { useCallback, useEffect, useState } from "react";
import { DocumentPreview, FileLook, canPreview } from "@/components/FilePreview";
import { API_BASE, NO_ACCESS, apiFetch, authFetch } from "@/lib/api";
import { askConfirm, askText } from "@/components/ui/ask";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { formatDateTime } from "@/lib/format";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { ErrorText, NoAccess } from "@/components/ui/ErrorText";
import { WhoCanSee } from "@/components/WhoCanSee";
import { Part, Split } from "@/components/ui/Split";

type Full = {
  id: string;
  title: string;
  status: string;
  can_edit: boolean;
  current_version: number;
  scan_status: string;
  previewable: boolean;
  superseded_by: { id: string; title: string; on: string; reason: string } | null;
  retain_until: string | null;
  legal_hold: boolean;
  legal_hold_reason: string;
  disposal_requested_by: string | null;
  disposal_reason: string;
  can_hold?: boolean;
  can_dispose?: boolean;
  file: { filename: string; content_type: string };
};
type Version = { number: number; summary: string; by: string | null; at: string; size_bytes: number; filename: string; restored_from: number | null; current: boolean; scan_status: string };
type Ev = { at: string; actor: string | null; summary: string };

function headers() {
  return { "X-Family-Group-Id": getFamilyGroupId() ?? "" };
}
function call<T>(path: string, method = "GET", body?: unknown) {
  return apiFetch<T>(`/documents${path}`, { method, token: getToken(), familyGroupId: getFamilyGroupId(), body: body === undefined ? undefined : JSON.stringify(body) });
}

async function saveBlob(url: string, name: string): Promise<boolean> {
  const r = await authFetch(`${API_BASE}${url}`, { headers: headers() });
  if (!r.ok) return false;
  const href = URL.createObjectURL(await r.blob());
  const a = document.createElement("a");
  a.href = href;
  a.download = name;
  a.click();
  URL.revokeObjectURL(href);
  return true;
}

export function DocumentDetail({ id, others, onChanged, onDownload }: { id: string; others: { id: string; title: string }[]; onChanged: () => void; onDownload: () => void }) {
  const [d, setD] = useState<Full | null>(null);
  const [versions, setVersions] = useState<Version[]>([]);
  const [events, setEvents] = useState<Ev[]>([]);
  const [preview, setPreview] = useState<{ kind: "image" | "text"; value: string } | null>(null);
  const [integrity, setIntegrity] = useState<{ version: number; status: string }[] | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [seeing, setSeeing] = useState(false);
  const [summary, setSummary] = useState("");
  const [replacement, setReplacement] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [holdReason, setHoldReason] = useState("");
  const [holdAuthority, setHoldAuthority] = useState("");

  const load = useCallback(async () => {
    try {
      const doc = await call<Full>(`/${id}/`);
      setD(doc);
      setVersions(await call<Version[]>(`/${id}/versions/`));
      setEvents(doc.can_edit ? await call<Ev[]>(`/${id}/events/`) : []);
      if (doc.previewable && doc.status !== "disposed") {
        const r = await authFetch(`${API_BASE}/documents/${id}/preview/`, { headers: headers() });
        if (r.ok) {
          const type = r.headers.get("Content-Type") || "";
          if (type.startsWith("image/")) setPreview({ kind: "image", value: URL.createObjectURL(await r.blob()) });
          else setPreview({ kind: "text", value: await r.text() });
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load the document");
    }
  }, [id]);

  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  async function run(fn: () => Promise<unknown>, done?: string) {
    setError(null);
    setNote(null);
    try {
      await fn();
      if (done) setNote(done);
      await load();
      onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    }
  }

  async function addVersion() {
    if (!file || !d) return;
    const form = new FormData();
    form.append("file", file);
    form.append("summary", summary);
    form.append("based_on", String(d.current_version));
    await run(async () => {
      const r = await authFetch(`${API_BASE}/documents/${d.id}/versions/`, { method: "POST", headers: headers(), body: form });
      const data = await r.json();
      if (!r.ok) throw new Error(data?.error?.message || "Upload failed");
      setFile(null);
      setSummary("");
    }, "New version added.");
  }

  async function ask(question: string) {
    const v = await askText(question);
    return v && v.trim() ? v.trim() : null;
  }

  if (!d) return error === NO_ACCESS ? <NoAccess privateRecord /> : error ? <ErrorText>{error}</ErrorText> : <p className="muted" role="status">Loading the document</p>;
  const disposed = d.status === "disposed";

  return (
    <article aria-label="Document details" className="property-module doc-detail">
      <div className="detail-header">
        <div className="detail-heading">
          <h2>{d.title}</h2>
          <p className="muted">
            Version {d.current_version} · {d.status.replaceAll("_", " ")} · {d.scan_status === "clean" ? "Virus-scanned" : "Not virus-scanned (content checked)"}
            {d.retain_until ? ` · Keep until ${d.retain_until}` : ""}
          </p>
        </div>
        <div className="detail-actions">
          {!disposed && canPreview(d.file.filename) ? <button type="button" className="ui-btn secondary" onClick={() => setSeeing(true)}>Preview</button> : null}
          <button type="button" className="ui-btn secondary" onClick={onDownload}>Download</button>
        </div>
      </div>
      {d.legal_hold ? <p className="notice notice-error">Legal hold: {d.legal_hold_reason}</p> : null}
      {d.superseded_by ? <p className="notice">Replaced by “{d.superseded_by.title}” from {d.superseded_by.on}: {d.superseded_by.reason}</p> : null}
      {disposed ? <p className="notice">Disposed of. Only its disposal record remains.</p> : null}
      {error ? <p role="alert" className="notice notice-error">{error}</p> : null}
      {note ? <p role="status" className="notice notice-done">{note}</p> : null}
      <DocumentPreview doc={seeing ? { id: d.id, title: d.title, filename: d.file.filename } : null} onClose={() => setSeeing(false)} />
      <Split label="Document">
        <Part label="Details">
          {preview ? (
            <div style={{ margin: "8px 0" }}>
              <div className="muted" style={{ fontSize: 12 }}>
                {/\.pdf$/i.test(d.file.filename) ? "First page (press Preview to read it all)" : "Preview (not the original file)"}
              </div>
              {preview.kind === "image" ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={preview.value} alt={/\.pdf$/i.test(d.file.filename) ? `First page of ${d.title}` : `Preview of ${d.title}`} style={{ maxWidth: "100%", maxHeight: 640, borderRadius: 8, border: "1px solid var(--line)" }} />
              ) : (
                <pre style={{ whiteSpace: "pre-wrap", maxHeight: 240, overflow: "auto", border: "1px solid var(--line)", borderRadius: 8, padding: 8 }}>{preview.value}</pre>
              )}
            </div>
          ) : null}
        </Part>

        <Part label="Versions" count={versions.length}>
          <h3>Versions</h3>
          <ul className="list">
            {versions.map((v) => (
              <li key={v.number}>
                <strong>v{v.number}</strong>{v.current ? " (current)" : ""} · {v.summary || "-"} <span className="muted">· {v.by} · {formatDateTime(v.at)}</span>{" "}
                {!disposed ? <button className="btn ghost" onClick={() => void saveBlob(`/documents/${d.id}/versions/${v.number}/download/`, `v${v.number}-${v.filename}`).then((ok) => !ok && setError("Download failed"))}>Download</button> : null}{" "}
                {d.can_edit && !v.current && !disposed ? <button className="btn ghost" onClick={() => void run(() => call(`/${d.id}/versions/${v.number}/restore/`, "POST"), `Version ${v.number} restored as a new version.`)}>Restore as new version</button> : null}
              </li>
            ))}
          </ul>
          {d.can_edit && !disposed ? (
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
              <input aria-label="New version file" type="file" onChange={(e) => setFile(e.target.files?.[0] || null)} />
              <input aria-label="What changed" value={summary} onChange={(e) => setSummary(e.target.value)} placeholder="What changed?" />
              <button className="btn" disabled={!file} onClick={() => void addVersion()}>Upload new version</button>
            </div>
          ) : null}
          {file ? <div style={{ marginTop: 8 }}><FileLook file={file} name={file.name} /></div> : null}
          {!disposed ? (
            <p>
              <button className="btn ghost" onClick={() => void run(async () => setIntegrity(await call(`/${d.id}/integrity/`, "POST")))}>Check integrity</button>{" "}
              {integrity ? integrity.map((r) => `v${r.version}: ${r.status}`).join(" · ") : null}
            </p>
          ) : null}

          {d.can_edit && !disposed && !d.superseded_by ? (
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              <SearchSelect aria-label="Replaced by" value={replacement} onChange={(e) => setReplacement(e.target.value)}>
                <option value="">Replaced by…</option>
                {others.filter((o) => o.id !== d.id).map((o) => <option key={o.id} value={o.id}>{o.title}</option>)}
              </SearchSelect>
              <button className="btn ghost" disabled={!replacement} onClick={() => {
                void ask("Why is it being replaced?").then((reason) => {
                  if (reason) void run(() => call(`/${d.id}/supersede/`, "POST", { replacement_id: replacement, reason }), "Marked as replaced.");
                });
              }}>Mark as replaced</button>
            </div>
          ) : null}
        </Part>

        <Part label="Who can see it">
          <WhoCanSee type="Document" id={d.id} />
        </Part>
        <Part label="Keeping">
          {!disposed ? (
            <>
              <h3>Keeping and disposing</h3>
              <p className="muted">{d.can_hold || d.can_dispose ? "Editing alone never allows disposal." : "Legal holds and disposal are for the people given those roles."}</p>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                <button className="btn ghost" onClick={() => {
                  void (async () => {
                    const years = await ask("Keep for how many more years?");
                    const reason = years ? await ask("Why keep it?") : null;
                    if (years && reason) void run(() => call(`/${d.id}/retention/`, "POST", { action: "keep", years: Number(years), reason }), "Kept longer.");
                  })();
                }}>Keep longer</button>
                {d.can_hold ? <form
                  style={{ display: "flex", gap: 6, flexWrap: "wrap", width: "100%" }}
                  onSubmit={(event) => {
                    event.preventDefault();
                    const reason = holdReason.trim();
                    const authority = holdAuthority.trim();
                    if (!reason) return;
                    if (d.legal_hold) {
                      void run(() => call(`/${d.id}/retention/`, "POST", { action: "release", reason }), "Legal hold released.").then(() => {
                        setHoldReason("");
                        setHoldAuthority("");
                      });
                      return;
                    }
                    if (!authority) return;
                    void run(() => call(`/${d.id}/retention/`, "POST", { action: "hold", reason, authority }), "Legal hold placed.").then(() => {
                      setHoldReason("");
                      setHoldAuthority("");
                    });
                  }}
                >
                  <input aria-label={d.legal_hold ? "Why is the hold being released?" : "Reason for the legal hold"} value={holdReason} onChange={(event) => setHoldReason(event.target.value)} placeholder={d.legal_hold ? "Why is the hold being released?" : "Reason for the legal hold"} required />
                  {d.legal_hold ? null : <input aria-label="On whose authority?" value={holdAuthority} onChange={(event) => setHoldAuthority(event.target.value)} placeholder="On whose authority? (e.g. lawyer's letter, court order)" required />}
                  <button className="btn ghost" type="submit">{d.legal_hold ? "Release legal hold" : "Place legal hold"}</button>
                </form> : null}
                {!d.can_dispose ? null : d.disposal_requested_by ? (
                  <button className="btn ghost" onClick={() => {
                    void askConfirm(`Dispose of "${d.title}" permanently? Requested by ${d.disposal_requested_by}: ${d.disposal_reason}`, "Approve disposal").then((ok) => {
                      if (ok) void run(() => call(`/${d.id}/retention/`, "POST", { action: "approve_disposal" }), "Disposed of; a disposal record was kept.");
                    });
                  }}>Approve disposal</button>
                ) : (
                  <button className="btn ghost" onClick={() => {
                    void ask("Why should it be disposed of?").then((reason) => {
                      if (reason) void run(() => call(`/${d.id}/retention/`, "POST", { action: "request_disposal", reason }), "Disposal requested, someone else must approve.");
                    });
                  }}>Request disposal</button>
                )}
              </div>
            </>
          ) : null}
        </Part>

        {events.length ? <Part label="History">
          {events.length ? (
            <>
              <h3>History</h3>
              <ul className="list" style={{ maxHeight: 240, overflow: "auto" }}>
                {events.map((e, i) => <li key={i}><span className="muted">{formatDateTime(e.at)} · {e.actor ?? "system"}</span>, {e.summary}</li>)}
              </ul>
            </>
          ) : null}
        </Part> : null}
      </Split>
    </article>
  );
}
