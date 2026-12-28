"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Check, Copy, FileUp, Link2, Smartphone } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { ErrorText } from "@/components/ui/ErrorText";
import { TextArea } from "@/components/ui/TextArea";
import { loadBuilds, makeLink, publishBuild, type AppRow } from "@/lib/appBuilds";
import { formatDate, formatDateTime } from "@/lib/format";
import { megabytes } from "@/lib/uploadPieces";

/**
 * New versions of the three phone apps. The server keeps one build of each and deletes the one
 * before; everyone who uses that app gets a notice and updates from their own phone.
 */
export function PhoneApps() {
  const [rows, setRows] = useState<AppRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [chosen, setChosen] = useState<AppRow | null>(null);
  const [done, setDone] = useState<string | null>(null);

  const load = useCallback(() => {
    loadBuilds()
      .then((found) => { setRows(found); setError(null); })
      .catch((err: Error) => setError(err.message));
  }, []);
  useEffect(load, [load]);

  return (
    <section className="section-card" aria-labelledby="phone-apps-title">
      <h2 id="phone-apps-title">Phone apps</h2>
      <p className="muted">The version people get when they check for updates. Publishing a new one deletes the one before.</p>
      {error ? <ErrorText>{error}</ErrorText> : null}
      {done ? <p className="notice" role="status">{done}</p> : null}
      {!rows && !error ? <p className="muted">Loading…</p> : null}
      <ul className="phone-apps">
        {rows?.map((row) => (
          <li key={row.app}>
            <span className="phone-apps-icon" aria-hidden="true"><Smartphone size={20} /></span>
            <div>
              <strong>{row.name}</strong>
              <p className="muted">
                {row.build
                  ? `Version ${row.build.version} (${row.build.version_code}) · ${megabytes(row.build.size)} · ${formatDateTime(row.build.published_at)}`
                  : "Nothing published yet"}
              </p>
            </div>
            <Button type="button" variant="secondary" aria-label={`Publish an update of ${row.name}`} onClick={() => { setDone(null); setChosen(row); }}>
              Publish an update
            </Button>
          </li>
        ))}
      </ul>
      {rows?.some((r) => r.app !== "circle" && r.build) ? <DownloadLink /> : null}
      <PublishDialog row={chosen} onClose={() => setChosen(null)} onDone={(text) => { setChosen(null); setDone(text); load(); }} />
    </section>
  );
}

/** For phones that can't update themselves yet: one link to the family app and FamilyAI, made when it's asked for. */
function DownloadLink() {
  const [link, setLink] = useState<{ url: string; ends_at: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function copy(url: string) {
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false); // the link is on the page to copy by hand
    }
  }
  async function make() {
    setBusy(true);
    setError(null);
    try {
      const made = await makeLink();
      setLink(made);
      await copy(made.url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "That didn't work. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="phone-apps-link">
      <span className="phone-apps-icon" aria-hidden="true"><Link2 size={20} /></span>
      <div>
        <strong>Download link</strong>
        <p className="muted">{link ? `FamilyOS and FamilyAI. Works until ${formatDate(link.ends_at)}.` : "Send FamilyOS and FamilyAI to a phone."}</p>
        {link ? <input readOnly value={link.url} aria-label="Download link" onFocus={(e) => e.target.select()} /> : null}
        {error ? <ErrorText>{error}</ErrorText> : null}
      </div>
      <Button type="button" variant="secondary" disabled={busy} onClick={() => void (link ? copy(link.url) : make())}>
        {copied ? <Check size={16} aria-hidden="true" /> : <Copy size={16} aria-hidden="true" />} <span aria-live="polite">{copied ? "Copied" : link ? "Copy" : "Get the link"}</span>
      </Button>
    </div>
  );
}

function PublishDialog({ row, onClose, onDone }: { row: AppRow | null; onClose: () => void; onDone: (text: string) => void }) {
  const running = useRef<AbortController | null>(null);
  const close = () => {
    running.current?.abort();
    onClose();
  };
  return (
    <Dialog open={row !== null} title={row ? `Update ${row.name}` : ""} onClose={close}>
      {row ? <PublishForm key={row.app} row={row} runningRef={running} onClose={close} onDone={onDone} /> : null}
    </Dialog>
  );
}

function PublishForm({ row, runningRef, onClose, onDone }: {
  row: AppRow; runningRef: { current: AbortController | null }; onClose: () => void; onDone: (text: string) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [notes, setNotes] = useState("");
  const [sent, setSent] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const busy = sent !== null;
  const percent = file && sent !== null ? Math.floor((sent / file.size) * 100) : 0;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!file || busy) return;
    const control = new AbortController();
    runningRef.current = control;
    setError(null);
    setSent(0);
    try {
      const build = await publishBuild({ app: row.app, file, notes: notes.trim(), onProgress: setSent, signal: control.signal });
      onDone(`${row.name} ${build.version} is out. Everyone who uses it is being told.`);
    } catch (err) {
      if (control.signal.aborted) return;
      setError(err instanceof Error ? err.message : "That didn't work. Try again.");
      setSent(null);
    }
  }

  return (
    <form onSubmit={submit} className="form-dialog" noValidate>
      <label className={`phone-apps-file${file ? " chosen" : ""}`}>
        <FileUp size={20} aria-hidden="true" />
        <span>{file ? `${file.name} · ${megabytes(file.size)}` : "Choose the app file (.apk)"}</span>
        <input type="file" accept=".apk,application/vnd.android.package-archive" aria-label="App file" disabled={busy}
          onChange={(e) => { setFile(e.target.files?.[0] || null); setError(null); }} />
      </label>
      <TextArea label="What's new (optional)" name="notes" rows={6} maxLength={3000} value={notes} disabled={busy} onChange={(e) => setNotes(e.target.value)} />
      {busy ? (
        <div className="phone-apps-progress" role="status">
          <progress max={100} value={percent} aria-label="Uploading" />
          <span className="muted">{percent < 100 ? `Uploading, ${percent}%` : "Checking the file…"}</span>
        </div>
      ) : null}
      {error ? <ErrorText>{error}</ErrorText> : null}
      <div className="dialog-actions">
        <Button type="button" variant="secondary" onClick={onClose}>Cancel</Button>
        <Button type="submit" disabled={!file || busy}>{busy ? "Publishing…" : "Publish"}</Button>
      </div>
    </form>
  );
}
