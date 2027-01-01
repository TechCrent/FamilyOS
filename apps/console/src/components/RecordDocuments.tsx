"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";
import { FileUp } from "lucide-react";
import { API_BASE, authFetch } from "@/lib/api";
import { apiPost, errorMessage, isForbidden, useResource } from "@/lib/useApi";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { formatDate } from "@/lib/format";
import { askConfirm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { ErrorText } from "@/components/ui/ErrorText";
import { LoadState } from "@/components/ui/LoadState";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { DocumentPreview, FileLook, canPreview } from "@/components/FilePreview";
import { FileTitle } from "@/components/FileTitle";
import { extensionLabel } from "@/lib/fileKinds";

type Linked = {
  link_id: string;
  kind: string;
  kind_label: string;
  added_by_name: string | null;
  added_at: string;
  can_unlink: boolean;
  document: { id: string; title: string; classification: string; file: { filename: string; size_bytes: number; content_type: string } };
};
type RecordDocs = { label: string; can_add: boolean; kinds: { code: string; label: string }[]; documents: Linked[] };

const CONFIDENTIAL = new Set(["confidential", "highly_confidential", "legally_restricted"]);

function headers() {
  return { "X-Family-Group-Id": getFamilyGroupId() || "" };
}

function size(bytes: number) {
  if (bytes < 1024) return `${bytes} bytes`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

async function download(doc: Linked["document"]) {
  const r = await authFetch(`${API_BASE}/documents/${doc.id}/download/`, { headers: headers() });
  if (!r.ok) throw new Error("The download didn't start.");
  const href = URL.createObjectURL(await r.blob());
  const a = document.createElement("a");
  a.href = href;
  a.download = doc.file.filename || doc.title;
  a.click();
  setTimeout(() => URL.revokeObjectURL(href), 10_000);
}

/**
 * A record's Documents panel: what's attached, opened on
 * the Documents page (preview, versions, sharing), downloaded here, added here. The server decides
 * who sees and who may add.
 */
export function RecordDocuments({ recordType, recordId, heading = "Documents" }: { recordType: string; recordId: string; heading?: string }) {
  const path = `/documents/records/${encodeURIComponent(recordType)}/${encodeURIComponent(recordId)}/`;
  const docs = useResource<RecordDocs>(path);
  const [adding, setAdding] = useState(false);
  const [seeing, setSeeing] = useState<Linked["document"] | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (docs.error && isForbidden(docs.error)) return null;
  const data = docs.data;
  const rows = data?.documents || [];

  async function remove(row: Linked) {
    const ok = await askConfirm(`"${row.document.title}" stays in Documents. It's only no longer attached to ${data?.label || "this record"}.`, {
      title: "Remove from here?",
      confirmLabel: "Remove",
    });
    if (!ok) return;
    try {
      await apiPost(`/documents/links/${row.link_id}/`, undefined, "DELETE");
      await docs.reload();
    } catch (err) {
      setError(errorMessage(err, "It couldn't be removed."));
    }
  }

  return (
    <section className="section-card" aria-label={heading}>
      <div className="section-head">
        <h3>{heading}{rows.length ? <span className="muted"> {rows.length}</span> : null}</h3>
        {data?.can_add ? <Button size="small" onClick={() => setAdding(true)}>Add a document</Button> : null}
      </div>
      {docs.error ? <ErrorText>{errorMessage(docs.error, "Documents couldn't be loaded.")}</ErrorText> : null}
      {error ? <ErrorText>{error}</ErrorText> : null}
      {docs.loading && !data ? <LoadState label="Loading documents" /> : null}
      {data && !rows.length ? <p className="empty-line">{data.can_add ? "Nothing attached yet." : "Nothing attached that you can see."}</p> : null}
      {rows.length ? (
        <ul className="plain-list">
          {rows.map((row) => (
            <li key={row.link_id} className="record-doc">
              <span>
                <Link href={`/command-centre/documents?id=${row.document.id}`}>
                  <FileTitle filename={row.document.file.filename} contentType={row.document.file.content_type}><strong>{row.document.title}</strong></FileTitle>
                </Link>
                <span className="muted small block">
                  {[row.kind_label, extensionLabel(row.document.file.filename) || null, size(row.document.file.size_bytes), `added ${formatDate(row.added_at)}`, row.added_by_name ? `by ${row.added_by_name}` : null,
                    CONFIDENTIAL.has(row.document.classification) ? "Confidential" : null].filter(Boolean).join(" · ")}
                </span>
              </span>
              <span className="cluster">
                {canPreview(row.document.file.filename, row.document.file.content_type) ? <Button size="small" variant="secondary" aria-label={`Preview ${row.document.title}`} onClick={() => setSeeing(row.document)}>Preview</Button> : null}
                <Button size="small" variant="secondary" onClick={() => void download(row.document).catch((e) => setError(errorMessage(e)))}>Download</Button>
                {row.can_unlink ? <Button size="small" variant="quiet" onClick={() => void remove(row)}>Remove</Button> : null}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      <DocumentPreview doc={seeing ? { id: seeing.id, title: seeing.title, filename: seeing.file.filename } : null} onClose={() => setSeeing(null)} />
      {data ? (
        <AddDialog open={adding} path={path} label={data.label} kinds={data.kinds} onClose={() => setAdding(false)}
                   onDone={() => { setAdding(false); void docs.reload(); }} />
      ) : null}
    </section>
  );
}

function AddDialog({ open, path, label, kinds, onClose, onDone }: { open: boolean; path: string; label: string; kinds: RecordDocs["kinds"]; onClose: () => void; onDone: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState("");
  const [confidential, setConfidential] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function reset() {
    setFile(null);
    setTitle("");
    setKind("");
    setConfidential(false);
    setError(null);
  }

  async function upload(event: FormEvent | null, allowDuplicate = false): Promise<void> {
    event?.preventDefault();
    if (!file || !kind) return;
    setBusy(true);
    setError(null);
    const form = new FormData();
    form.append("file", file);
    form.append("title", title || file.name.replace(/\.[^.]+$/, ""));
    form.append("kind", kind);
    if (confidential) form.append("classification", "confidential");
    if (allowDuplicate) form.append("allow_duplicate", "true");
    try {
      const response = await authFetch(`${API_BASE}${path}`, { method: "POST", headers: headers(), body: form });
      const data = await response.json().catch(() => null);
      if (!response.ok && data?.error?.code === "possible_duplicate") {
        setBusy(false);
        if (await askConfirm(`${data.error.message}\n\nAdd it anyway?`, { title: "Possible duplicate", confirmLabel: "Add anyway" })) return upload(null, true);
        return;
      }
      if (!response.ok) throw new Error(data?.error?.message || "Upload failed");
      reset();
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} title={`Add a document to ${label}`} onClose={() => { if (!busy) { reset(); onClose(); } }}>
      <form onSubmit={(e) => void upload(e)} className="form-dialog">
        <label className={file ? "dropzone has-file" : "dropzone"}>
          <FileUp size={22} aria-hidden="true" />
          {file ? (
            <span><strong>{file.name}</strong><span className="muted small block">{size(file.size)} · choose another to replace it</span></span>
          ) : (
            <span><strong>Choose a file</strong><span className="muted small block">PDF, photo or office file, up to 25 MB</span></span>
          )}
          <input type="file" className="sr-only" aria-label="File (required)"
                 accept=".pdf,.doc,.docx,.odt,.rtf,.txt,.md,.xls,.xlsx,.ods,.csv,.ppt,.pptx,.odp,.jpg,.jpeg,.png,.gif,.webp,.heic,.tif,.tiff,.mp3,.m4a,.wav,.mp4,.mov,.zip"
                 onChange={(e) => setFile(e.target.files?.[0] || null)} />
        </label>
        {file ? <FileLook file={file} name={file.name} /> : null}
        <label className="ui-field">
          What it is (required)
          <SearchSelect value={kind} onChange={(e) => setKind(e.target.value)} required>
            <option value="">Choose…</option>
            {kinds.map((k) => <option key={k.code} value={k.code}>{k.label}</option>)}
          </SearchSelect>
        </label>
        <label className="ui-field">
          Title
          <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Defaults to the file name" />
        </label>
        <label className="inline-check">
          <input type="checkbox" checked={confidential} onChange={(e) => setConfidential(e.target.checked)} />
          Confidential: only the uploader and people it&apos;s shared with see it
        </label>
        {error ? <p className="ui-error" role="alert">{error}</p> : null}
        <div className="dialog-actions">
          <Button type="button" variant="secondary" disabled={busy} onClick={() => { reset(); onClose(); }}>Cancel</Button>
          <Button type="submit" disabled={!file || !kind || busy}>{busy ? "Adding" : "Add document"}</Button>
        </div>
      </form>
    </Dialog>
  );
}
