"use client";

import { useCallback, useEffect, useState, useSyncExternalStore, type DragEvent } from "react";
import { ChevronLeft, ChevronRight, ImagePlus, Trash2, X } from "lucide-react";
import { API_BASE, authFetch } from "@/lib/api";
import { getFamilyGroupId } from "@/lib/session";
import { askConfirm, askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";

/** A photo on a story ("accounts") or an archive item ("archive"), as the server lists it. */
export type RecordPhoto = { id: string; caption: string; position: number; full_available: boolean };
export type PhotoKind = "archive" | "accounts";

export const MAX_PHOTOS = 10;
const MAX_BYTES = 10 * 1024 * 1024;
const TYPES = ["image/jpeg", "image/png", "image/webp"];

const base = (kind: PhotoKind, id: string) => `${API_BASE}/families/${kind}/${id}/photos/`;
const headers = () => ({ "X-Family-Group-Id": getFamilyGroupId() || "" });

/** What is wrong with a chosen file, in plain words, or null when it can be added. */
export function photoProblem(file: { name: string; type: string; size: number }): string | null {
  if (!TYPES.includes(file.type)) return `${file.name}: use a JPEG, PNG or WebP photo.`;
  if (file.size > MAX_BYTES) return `${file.name}: use a photo under 10 MB.`;
  return null;
}

// ---- photos waiting to be added ---------------------------------------------------------------------

type Pending = { key: string; file: File; url: string; caption: string; state: "waiting" | "sending" | "done" | "failed"; problem?: string };

/** The photos chosen in a dialog that is still open. Lives outside it so a failed save keeps them. */
export function photoBatch() {
  let list: Pending[] = [];
  const subs = new Set<() => void>();
  const set = (next: Pending[]) => { list = next; subs.forEach((f) => f()); };
  return {
    get: () => list,
    subscribe: (f: () => void) => { subs.add(f); return () => { subs.delete(f); }; },
    add(files: File[], have: number): string | null {
      let problem: string | null = null;
      const room = MAX_PHOTOS - have - list.length;
      const ok = files.filter((f) => { const p = photoProblem(f); if (p) problem = problem || p; return !p; });
      if (ok.length > room) problem = `Up to ${MAX_PHOTOS} photos can go on one record.`;
      set([...list, ...ok.slice(0, Math.max(0, room)).map((file) => ({ key: `${file.name}-${file.size}-${Math.random()}`, file, url: URL.createObjectURL(file), caption: "", state: "waiting" as const }))]);
      return problem;
    },
    remove(key: string) { list.filter((p) => p.key === key).forEach((p) => URL.revokeObjectURL(p.url)); set(list.filter((p) => p.key !== key)); },
    caption(key: string, caption: string) { set(list.map((p) => (p.key === key ? { ...p, caption } : p))); },
    patch(key: string, change: Partial<Pending>) { set(list.map((p) => (p.key === key ? { ...p, ...change } : p))); },
    clear() { list.forEach((p) => URL.revokeObjectURL(p.url)); set([]); },
  };
}
export type PhotoBatch = ReturnType<typeof photoBatch>;

/** Sends what is left, one at a time and in order; throws at the first that fails so a dialog stays open and the rest wait. */
export async function sendBatch(batch: PhotoBatch, kind: PhotoKind, recordId: string): Promise<void> {
  for (const p of batch.get().filter((x) => x.state !== "done")) {
    batch.patch(p.key, { state: "sending", problem: undefined });
    const form = new FormData();
    form.append("photo", p.file);
    if (p.caption.trim()) form.append("caption", p.caption.trim());
    const response = await authFetch(base(kind, recordId), { method: "POST", headers: headers(), body: form }).catch(() => null);
    if (!response?.ok) {
      const data = await response?.json().catch(() => null);
      const problem = data?.error?.message || "Could not reach the server. Try again.";
      batch.patch(p.key, { state: "failed", problem });
      throw new Error(`The record is saved, but a photo didn't go: ${problem} Try again to add the rest.`);
    }
    batch.patch(p.key, { state: "done" });
  }
}

/** Drop photos here or choose them; each shows a preview, an optional caption and a way to take it out. */
export function PhotoDrop({ batch, have = 0 }: { batch: PhotoBatch; have?: number }) {
  const list = useSyncExternalStore(batch.subscribe, batch.get, batch.get);
  const [over, setOver] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const take = (files: FileList | File[] | null) => setProblem(files ? batch.add(Array.from(files), have) : null);
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); take(e.dataTransfer.files); };
  return (
    <div className="photo-drop">
      {have + list.length < MAX_PHOTOS ? (
        <label className={over ? "dropzone dragging" : "dropzone"} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}>
          <ImagePlus size={22} aria-hidden="true" />
          <span><strong>Add photos</strong><span className="muted small block">Drop them here or choose them. JPEG, PNG or WebP, up to 10 each.</span></span>
          <input type="file" className="sr-only" aria-label="Photos" accept={TYPES.join(",")} multiple onChange={(e) => { take(e.target.files); e.target.value = ""; }} />
        </label>
      ) : null}
      {problem ? <p className="ui-error" role="alert">{problem}</p> : null}
      {list.length ? (
        <ul className="photo-queue">
          {list.map((p) => (
            <li key={p.key} data-state={p.state}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={p.url} alt="" />
              <div>
                <input aria-label={`Caption for ${p.file.name}`} placeholder="Add a caption" maxLength={200} value={p.caption} disabled={p.state === "done" || p.state === "sending"}
                  onChange={(e) => batch.caption(p.key, e.target.value)} />
                <span className="muted small">{p.state === "sending" ? "Adding…" : p.state === "done" ? "Added" : p.state === "failed" ? p.problem || "Didn't go" : p.file.name}</span>
              </div>
              {p.state === "waiting" || p.state === "failed" ? (
                <Button type="button" size="small" variant="quiet" aria-label={`Remove ${p.file.name}`} onClick={() => batch.remove(p.key)}><X size={14} aria-hidden="true" /></Button>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

// ---- a record's photos ------------------------------------------------------------------------------

/** One photo's bytes as an object URL, fetched with the session; freed when no longer shown. */
function useBlobUrl(path: string) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    let made: string | null = null;
    authFetch(path, { headers: headers() })
      .then((r) => (r.ok ? r.blob() : Promise.reject(new Error(String(r.status)))))
      .then((b) => { if (live) { made = URL.createObjectURL(b); setUrl(made); } })
      .catch(() => undefined);
    return () => { live = false; if (made) URL.revokeObjectURL(made); };
  }, [path]);
  return url;
}

function Picture({ kind, recordId, photo, full }: { kind: PhotoKind; recordId: string; photo: RecordPhoto; full?: boolean }) {
  const url = useBlobUrl(`${base(kind, recordId)}${photo.id}/${full && photo.full_available ? "?size=full" : ""}`);
  // eslint-disable-next-line @next/next/no-img-element
  return url ? <img src={url} alt={photo.caption || "Photo"} className="photo-in" /> : <span className="photo-wait" aria-hidden="true" />;
}

/** Thumbnails of a record's photos; a click opens them large, with arrows (and the arrow keys) to move along. */
export function PhotoStrip({ kind, recordId, photos, canEdit, onChanged }: {
  kind: PhotoKind; recordId: string; photos: RecordPhoto[]; canEdit: boolean; onChanged: () => void;
}) {
  const [open, setOpen] = useState<number | null>(null);
  if (!photos.length && !canEdit) return null;

  function add() {
    const batch = photoBatch();
    void askForm({
      title: "Add photos",
      submitLabel: "Add",
      pendingLabel: "Adding",
      fields: [{ name: "photos", label: "Photos", type: "custom", render: () => <PhotoDrop batch={batch} have={photos.length} /> }],
      onSubmit: async () => {
        if (!batch.get().length) throw new Error("Choose a photo.");
        try { await sendBatch(batch, kind, recordId); } finally { onChanged(); }
        batch.clear();
      },
    });
  }

  return (
    <>
      <ul className="photo-strip" aria-label="Photos">
        {photos.map((p, n) => (
          <li key={p.id}>
            <button type="button" aria-label={p.caption || `Photo ${n + 1} of ${photos.length}`} onClick={() => setOpen(n)}><Picture kind={kind} recordId={recordId} photo={p} /></button>
          </li>
        ))}
        {canEdit && photos.length < MAX_PHOTOS ? (
          <li><button type="button" className="photo-add" onClick={add}><ImagePlus size={18} aria-hidden="true" /> Add photos</button></li>
        ) : null}
      </ul>
      {open !== null && photos[open] ? (
        <Viewer kind={kind} recordId={recordId} photos={photos} index={open} canEdit={canEdit} onIndex={setOpen} onChanged={onChanged} />
      ) : null}
    </>
  );
}

function Viewer({ kind, recordId, photos, index, canEdit, onIndex, onChanged }: {
  kind: PhotoKind; recordId: string; photos: RecordPhoto[]; index: number; canEdit: boolean; onIndex: (n: number | null) => void; onChanged: () => void;
}) {
  const photo = photos[index];
  const step = useCallback((by: number) => onIndex((index + by + photos.length) % photos.length), [index, photos.length, onIndex]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if (e.key === "ArrowLeft") step(-1); if (e.key === "ArrowRight") step(1); };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [step]);

  async function remove() {
    if (!(await askConfirm("Remove this photo?", { title: "Remove photo", confirmLabel: "Remove" }))) return;
    const r = await authFetch(`${base(kind, recordId)}${photo.id}/`, { method: "DELETE", headers: headers() });
    if (!r.ok) return;
    onChanged();
    onIndex(photos.length <= 1 ? null : Math.min(index, photos.length - 2));
  }

  return (
    <Dialog open title={`Photo ${index + 1} of ${photos.length}`} onClose={() => onIndex(null)} wide>
      <div className="photo-view">
        <Picture key={photo.id} kind={kind} recordId={recordId} photo={photo} full />
        {photo.caption ? <p>{photo.caption}</p> : null}
        <div className="cluster">
          {photos.length > 1 ? (
            <>
              <Button type="button" variant="secondary" aria-label="Previous photo" onClick={() => step(-1)}><ChevronLeft size={16} aria-hidden="true" /></Button>
              <Button type="button" variant="secondary" aria-label="Next photo" onClick={() => step(1)}><ChevronRight size={16} aria-hidden="true" /></Button>
            </>
          ) : null}
          {canEdit ? <Button type="button" variant="quiet" onClick={() => void remove()}><Trash2 size={14} aria-hidden="true" /> Remove</Button> : null}
        </div>
      </div>
    </Dialog>
  );
}
