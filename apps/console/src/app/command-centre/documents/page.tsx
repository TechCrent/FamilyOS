"use client";

import { PeopleField, usePeopleFilter } from "@/components/ui/PeopleFilter";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { FileUp } from "lucide-react";
import { API_BASE, apiFetch, authFetch } from "@/lib/api";
import { askConfirm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { ListDetail } from "@/components/ui/ListDetail";
import { LoadState } from "@/components/ui/LoadState";
import { NewButton } from "@/components/ui/NewButton";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { PersonPicker } from "@/components/ui/PersonPicker";
import { RecordList } from "@/components/ui/RecordList";
import { formatDate } from "@/lib/format";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { DocumentDetail } from "./detail";
import { FileLook } from "@/components/FilePreview";
import { FileTitle } from "@/components/FileTitle";
import { extensionLabel } from "@/lib/fileKinds";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { useRecordOpened } from "@/lib/navigation";
import { plainError } from "@/lib/plainError";

type Category = { id: string; name: string };

type Doc = {
  id: string;
  title: string;
  /** Where it's attached (the kind of record and what it is there), never which record. */
  attached?: { area: string; record_type: string; kind: string; kind_label: string }[];
  owner_type: string;
  owner_name?: string | null;
  uploaded_by_name?: string;
  classification: string;
  category: { id: string; name: string } | null;
  tags: string[];
  uploaded_by: string;
  file: { filename: string; size_bytes: number };
  created_at: string;
  status?: string;
  current_version?: number;
  legal_hold?: boolean;
};

const OWNER_LABELS: Record<string, string> = {
  personal: "Personal",
  family: "Family",
  business: "Business",
  property: "Property",
  legal_entity: "Legal entity",
};

function size(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function authHeaders() {
  return { "X-Family-Group-Id": getFamilyGroupId() || "" };
}

export default function DocumentsPage() {
  const [docs, setDocs] = useState<Doc[] | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [query, setQuery] = useState("");
  const [owner, setOwner] = useState("");
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const open = params.get("id");
  useRecordOpened("Document", open);
  const [appliedQuery, setAppliedQuery] = useState("");
  // The administrator view's filters.
  const [people, setPeople] = usePeopleFilter();
  const [category, setCategory] = useState("");
  // Attached to a kind of record, and what it is there.
  const [recordTypes, setRecordTypes] = useState<RecordType[]>([]);
  const [attachedTo, setAttachedTo] = useState("");
  const [linkKind, setLinkKind] = useState("");
  const [checkingMissing, setCheckingMissing] = useState(false);
  const chosenType = recordTypes.find((t) => t.record_type === attachedTo);

  function setOpen(id: string | null) {
    const queryParams = new URLSearchParams(params.toString());
    if (id) queryParams.set("id", id);
    else queryParams.delete("id");
    const next = queryParams.toString();
    const url = next ? `${pathname}?${next}` : pathname;
    if (id) router.push(url, { scroll: false });
    else router.replace(url, { scroll: false });
  }

  useEffect(() => {
    const handle = window.setTimeout(() => setAppliedQuery(query), 300);
    return () => window.clearTimeout(handle);
  }, [query]);

  const load = useCallback(() => {
    const token = getToken();
    const familyGroupId = getFamilyGroupId();
    if (!token) return;
    const params = new URLSearchParams();
    if (appliedQuery) params.set("q", appliedQuery);
    if (people.length) params.set("person", people.join(","));
    if (category) params.set("category", category);
    if (attachedTo) params.set("record_type", attachedTo);
    if (attachedTo && linkKind) params.set("link_kind", linkKind);
    const q = params.toString() ? `?${params}` : "";
    Promise.all([
      apiFetch<Doc[]>(`/documents/${q}`, { token, familyGroupId }),
      apiFetch<Category[]>("/documents/categories/", { token, familyGroupId }),
      apiFetch<RecordType[]>("/documents/record-types/", { token, familyGroupId }).catch(() => [] as RecordType[]),
    ])
      .then(([d, c, t]) => {
        setDocs(d);
        setCategories(c);
        setRecordTypes(t);
      })
      .catch((err: Error) => setError(plainError(err)));
  }, [appliedQuery, people, category, attachedTo, linkKind]);

  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  async function download(id: string, filename: string) {
    // Downloads need the session token, so fetch and hand the browser a blob.
    const response = await authFetch(`${API_BASE}/documents/${id}/download/`, { headers: authHeaders() });
    if (!response.ok) {
      setError("Download failed");
      return;
    }
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.click();
    URL.revokeObjectURL(url);
  }

  const shown = (docs || []).filter((d) => !owner || d.owner_type === owner);
  const openDoc = docs?.find((d) => d.id === open);

  return (
    <div>
      <PageHeader
        title="Documents"
        intro="The family's papers, certificates and records, with their versions and how long they are kept."
        note="Personal documents stay private unless their owner shares them or grants you read-only access. Sensitivity labels describe a document; they never grant access."
        action={<NewButton onClick={() => setUploading(true)}>Add a document</NewButton>}
      />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {notice ? <Notice onDismiss={() => setNotice(null)}>{notice}</Notice> : null}

      <div className="filters" role="search" aria-label="Find documents">
        <div className="filters-people">
          <PeopleField label="People" includeDeceased value={people} onChange={setPeople} />
        </div>
        <input aria-label="Search titles" placeholder="Search titles" value={query} onChange={(e) => setQuery(e.target.value)} />
        <SearchSelect aria-label="Category" value={category} onChange={(e) => setCategory(e.target.value)}>
          <option value="">Any category</option>
          {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </SearchSelect>
        <SearchSelect aria-label="Attached to" value={attachedTo} onChange={(e) => { setAttachedTo(e.target.value); setLinkKind(""); }}>
          <option value="">Attached to anything</option>
          {recordTypes.map((t) => <option key={t.record_type} value={t.record_type}>{t.label}</option>)}
        </SearchSelect>
        {chosenType ? (
          <SearchSelect aria-label="What it is" value={linkKind} onChange={(e) => setLinkKind(e.target.value)}>
            <option value="">Any kind</option>
            {chosenType.kinds.map((k) => <option key={k.code} value={k.code}>{k.label}</option>)}
          </SearchSelect>
        ) : null}
        <Button type="button" size="small" variant="secondary" onClick={() => setCheckingMissing(true)}>What&apos;s missing?</Button>
        <div className="segmented" role="radiogroup" aria-label="Whose documents">
          {[["", "All"], ["family", "Family"], ["personal", "Personal (with access)"]].map(([value, text]) => (
            <button key={value} type="button" role="radio" aria-checked={owner === value} onClick={() => setOwner(value)}>{text}</button>
          ))}
        </div>
        {docs ? <span className="filters-count muted">{shown.length} {shown.length === 1 ? "document" : "documents"}</span> : null}
      </div>

      {!docs ? <LoadState label="Loading documents" /> : (
        <ListDetail
          open={Boolean(open)}
          onBack={() => setOpen(null)}
          crumb={docs.find((d) => d.id === open)?.title}
          placeholder="Choose a document to see its versions, sharing and how long it is kept."
          list={
            <RecordList
              label="Documents"
              selectedId={open}
              onOpen={setOpen}
              empty={query || owner ? "No documents match." : "No documents you can see yet."}
              items={shown.map((d) => ({
                id: d.id,
                title: <FileTitle filename={d.file.filename}>{d.title}</FileTitle>,
                facts: [
                  d.attached?.length ? `On ${d.attached.map((a) => `${a.area.toLowerCase()} (${a.kind_label.toLowerCase()})`).join(", ")}` : null,
                  d.category?.name || "Uncategorised",
                  extensionLabel(d.file.filename) || null,
                  // Whose it is: a person's name for personal documents.
                  d.owner_type === "personal" && d.owner_name ? `${d.owner_name}'s` : OWNER_LABELS[d.owner_type] || d.owner_type,
                  d.uploaded_by_name ? `Added by ${d.uploaded_by_name}` : null,
                  size(d.file.size_bytes),
                  d.current_version && d.current_version > 1 ? `Version ${d.current_version}` : null,
                  formatDate(d.created_at),
                ],
                status: d.status && d.status !== "active" ? d.status : null,
                flag: d.legal_hold ? { label: "Legal hold", tone: "danger" } : null,
              }))}
            />
          }
          detail={open ? (
            <DocumentDetail
              key={open}
              id={open}
              others={(docs || []).map((x) => ({ id: x.id, title: x.title }))}
              onChanged={load}
              onDownload={() => void download(open, openDoc?.file.filename || "document")}
            />
          ) : null}
        />
      )}

      <MissingDialog open={checkingMissing} types={recordTypes.filter((t) => t.can_check_missing)} onClose={() => setCheckingMissing(false)} />
      <UploadDialog
        open={uploading}
        categories={categories}
        onClose={() => setUploading(false)}
        onDone={(title) => { setUploading(false); setNotice(`Uploaded ${title}.`); load(); }}
      />
    </div>
  );
}

function UploadDialog({ open, categories, onClose, onDone }: { open: boolean; categories: Category[]; onClose: () => void; onDone: (title: string) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [ownerType, setOwnerType] = useState("family");
  const [categoryId, setCategoryId] = useState("");
  const [tags, setTags] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);

  function reset() {
    setFile(null);
    setTitle("");
    setTags("");
    setError(null);
  }

  async function upload(event: FormEvent | null, allowDuplicate = false): Promise<void> {
    event?.preventDefault();
    if (!file) return;
    setBusy(true);
    setError(null);
    const form = new FormData();
    form.append("file", file);
    form.append("title", title || file.name);
    form.append("owner_type", ownerType);
    if (categoryId) form.append("category_id", categoryId);
    if (tags) form.append("tags", tags);
    if (allowDuplicate) form.append("allow_duplicate", "true");
    try {
      // Multipart upload: let the browser set the Content-Type boundary.
      const response = await authFetch(`${API_BASE}/documents/`, { method: "POST", headers: authHeaders(), body: form });
      const data = await response.json();
      if (!response.ok && data?.error?.code === "possible_duplicate") {
        setBusy(false);
        if (await askConfirm(`${data.error.message}\n\nUpload it anyway?`, { title: "Possible duplicate", confirmLabel: "Upload anyway" })) return upload(null, true);
        return;
      }
      if (!response.ok) throw new Error(data?.error?.message || "Upload failed");
      const name = title || file.name;
      reset();
      onDone(name);
    } catch (err) {
      setError(plainError(err, "Upload failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} title="Add a document" onClose={() => { if (!busy) { reset(); onClose(); } }}>
      <form onSubmit={(e) => void upload(e)} className="form-dialog">
        <label
          className={dragging ? "dropzone dragging" : file ? "dropzone has-file" : "dropzone"}
          onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => { e.preventDefault(); setDragging(false); const f = e.dataTransfer.files?.[0]; if (f) setFile(f); }}
        >
          <FileUp size={22} aria-hidden="true" />
          {file ? (
            <span><strong>{file.name}</strong><span className="muted small block">{size(file.size)} · choose another to replace it</span></span>
          ) : (
            <span><strong>Choose a file</strong><span className="muted small block">or drop it here</span></span>
          )}
          <input type="file" className="sr-only" aria-label="File (required)" onChange={(e) => setFile(e.target.files?.[0] || null)} />
        </label>
        {file ? <FileLook file={file} name={file.name} /> : null}
        <label className="ui-field">
          Title
          <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Defaults to the file name" />
        </label>
        <label className="ui-field">
          Owned by
          <SearchSelect value={ownerType} onChange={(e) => setOwnerType(e.target.value)}>
            <option value="family">The family</option>
          </SearchSelect>
        </label>
        <label className="ui-field">
          Category
          <SearchSelect value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
            <option value="">None</option>
            {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </SearchSelect>
        </label>
        <label className="ui-field">
          Tags
          <input value={tags} onChange={(e) => setTags(e.target.value)} placeholder="Comma-separated" />
        </label>
        {error ? <p className="ui-error" role="alert">{error}</p> : null}
        <div className="dialog-actions">
          <Button type="button" variant="secondary" disabled={busy} onClick={() => { reset(); onClose(); }}>Cancel</Button>
          <Button type="submit" disabled={!file || busy}>{busy ? "Uploading" : "Upload"}</Button>
        </div>
      </form>
    </Dialog>
  );
}


type RecordType = { record_type: string; area: string; label: string; can_check_missing: boolean; kinds: { code: string; label: string }[] };

/** Records with no document of a kind, e.g. properties with no title deed. */
function MissingDialog({ open, types, onClose }: { open: boolean; types: RecordType[]; onClose: () => void }) {
  const [recordType, setRecordType] = useState("");
  const [kind, setKind] = useState("");
  const [rows, setRows] = useState<{ record_id: string; label: string }[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const chosen = types.find((t) => t.record_type === recordType);

  async function check(event: FormEvent) {
    event.preventDefault();
    if (!recordType || !kind) return;
    setBusy(true);
    setError(null);
    try {
      const out = await apiFetch<{ records: { record_id: string; label: string }[] }>(
        `/documents/records/${encodeURIComponent(recordType)}/missing/?kind=${encodeURIComponent(kind)}`,
        { token: getToken(), familyGroupId: getFamilyGroupId() },
      );
      setRows(out.records);
    } catch (err) {
      setError(plainError(err, "The check didn't work."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} title="What's missing?" onClose={() => { setRows(null); onClose(); }}>
      <form onSubmit={(e) => void check(e)} className="form-dialog">
        <label className="ui-field">
          Records
          <SearchSelect value={recordType} onChange={(e) => { setRecordType(e.target.value); setKind(""); setRows(null); }} required>
            <option value="">Choose…</option>
            {types.map((t) => <option key={t.record_type} value={t.record_type}>{t.label}</option>)}
          </SearchSelect>
        </label>
        {chosen ? (
          <label className="ui-field">
            Without
            <SearchSelect value={kind} onChange={(e) => { setKind(e.target.value); setRows(null); }} required>
              <option value="">Choose…</option>
              {chosen.kinds.map((k) => <option key={k.code} value={k.code}>{k.label}</option>)}
            </SearchSelect>
          </label>
        ) : null}
        {error ? <p className="ui-error" role="alert">{error}</p> : null}
        {rows ? (
          rows.length ? (
            <ul className="plain-list" aria-label="Records missing it">
              {rows.map((r) => <li key={r.record_id}><span>{r.label}</span></li>)}
            </ul>
          ) : <p className="empty-line">None missing: every one you can see has it.</p>
        ) : null}
        <div className="dialog-actions">
          <Button type="button" variant="secondary" onClick={() => { setRows(null); onClose(); }}>Close</Button>
          <Button type="submit" disabled={!recordType || !kind || busy}>{busy ? "Checking" : "Check"}</Button>
        </div>
      </form>
    </Dialog>
  );
}
