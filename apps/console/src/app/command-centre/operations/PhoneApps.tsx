"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Check, Copy, FileUp, Link2, Plus, Smartphone } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { ErrorText } from "@/components/ui/ErrorText";
import { TextArea } from "@/components/ui/TextArea";
import { waitingNote } from "@/lib/appWaiting";
import { ABIS, loadBuilds, loadRoom, makeLink, newestFile, publishBuild, type Abi, type AppBuild, type AppRow, type Room } from "@/lib/appBuilds";
import { formatDate, formatDateTime } from "@/lib/format";
import { NOTES_LIMIT, readReleaseText } from "@/lib/releaseText";
import { useEvery } from "@/lib/useEvery";
import { megabytes } from "@/lib/uploadPieces";

/**
 * New versions of the three phone apps. Each app has one file for 64-bit phones and one for 32-bit
 * phones. A new version is announced only when both are up; then the server deletes the ones before and everyone who
 * uses that app gets a notice and updates from their own phone.
 */
type Slot = { row: AppRow; abi: Abi; label: string };
const line = (b: AppBuild) => `Version ${b.version} (${b.version_code}) · ${megabytes(b.size)} · ${formatDateTime(b.published_at)}`;

export function PhoneApps() {
  const [rows, setRows] = useState<AppRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [chosen, setChosen] = useState<Slot | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [room, setRoom] = useState<Room | null>(null);

  const measure = useCallback(() => { loadRoom().then(setRoom).catch(() => setRoom(null)); }, []);
  // Measured again while the page is open, so it moves as files come and go.
  useEvery(measure, chosen ? 5_000 : 20_000);
  const load = useCallback(() => {
    measure();
    loadBuilds()
      .then((found) => { setRows(found); setError(null); })
      .catch((err: Error) => setError(err.message));
  }, [measure]);
  useEffect(load, [load]);

  const tight = Boolean(room?.wanted && room.free < room.wanted);
  return (
    <section className="section-card" aria-labelledby="phone-apps-title">
      <h2 id="phone-apps-title">Phone apps</h2>
      <p className="muted">
        The version people get when they check for updates. Upload a file for each kind of phone, 64-bit and 32-bit, built from the
        same version. Phones are told only when both are here, and the version before is then deleted.
      </p>
      {room ? (
        <p className={tight ? "notice" : "muted"}>
          Space on the server: {megabytes(room.free)} free of {megabytes(room.total)}. The apps use {megabytes(room.apps)}.
          {tight && room.wanted ? ` The next update needs about ${megabytes(room.wanted)} free for its two files. The old ones are removed only after both are in.` : ""}
        </p>
      ) : null}
      {error ? <ErrorText>{error}</ErrorText> : null}
      {done ? <p className="notice" role="status">{done}</p> : null}
      {!rows && !error ? <p className="muted">Loading…</p> : null}
      <ul className="phone-apps">
        {rows?.map((row) => (
          <li key={row.app}>
            <span className="phone-apps-icon" aria-hidden="true"><Smartphone size={20} /></span>
            <div>
              <strong>{row.name}</strong>
              <p className="muted">{row.summary}</p>
              {waitingNote(row) ? <p className="notice" role="status">{waitingNote(row)}</p> : null}
              {ABIS.map(({ abi, label }) => {
                const out = row.live[abi];
                const waiting = row.waiting[abi];
                return (
                  <p key={abi} className="muted">
                    {label}: {waiting ? `waiting, ${line(waiting)}` : out ? line(out) : "no file"}
                  </p>
                );
              })}
            </div>
            <div className="phone-apps-buttons">
              {ABIS.map(({ abi, label }) => {
                const have = newestFile(row, abi);
                return (
                  <Button key={abi} type="button" variant={have ? "primary" : "secondary"}
                    aria-label={have ? `${label} file of ${row.name}, version ${have.version}, is uploaded. Replace it` : `Upload the ${label} file of ${row.name}`}
                    onClick={() => { setDone(null); setChosen({ row, abi, label }); }}>
                    {have ? <><Check size={16} aria-hidden="true" /> {label} uploaded</> : `Upload ${label}`}
                  </Button>
                );
              })}
            </div>
          </li>
        ))}
      </ul>
      {rows?.some((r) => r.app !== "circle" && r.live["arm64-v8a"]) ? <DownloadLink /> : null}
      <PublishDialog slot={chosen} room={room} onClose={() => setChosen(null)} onDone={(text) => { setChosen(null); setDone(text); load(); }} />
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

function PublishDialog({ slot, room, onClose, onDone }: { slot: Slot | null; room: Room | null; onClose: () => void; onDone: (text: string) => void }) {
  const running = useRef<AbortController | null>(null);
  const close = () => {
    running.current?.abort();
    onClose();
  };
  return (
    <Dialog open={slot !== null} title={slot ? `${slot.row.name}: ${slot.label} file` : ""} onClose={close}>
      {slot ? <PublishForm key={`${slot.row.app}-${slot.abi}`} slot={slot} room={room} runningRef={running} onClose={close} onDone={onDone} /> : null}
    </Dialog>
  );
}

function PublishForm({ slot, room, runningRef, onClose, onDone }: {
  slot: Slot; room: Room | null; runningRef: { current: AbortController | null }; onClose: () => void; onDone: (text: string) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [notes, setNotes] = useState("");
  const [notesError, setNotesError] = useState<string | null>(null);
  const [sent, setSent] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const busy = sent !== null;
  const needed = file ? file.size + (room?.spare || 0) : 0;
  const noRoom = Boolean(room && file && !busy && room.free < needed);
  const percent = file && sent !== null ? Math.floor((sent / file.size) * 100) : 0;

  async function importNotes(chosen: File) {
    try {
      const read = readReleaseText(chosen.name, new Uint8Array(await chosen.arrayBuffer()));
      if ("error" in read) return setNotesError(read.error);
      setNotes(read.text);
      setNotesError(null);
    } catch {
      setNotesError("That file couldn't be opened. Try again.");
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!file || busy) return;
    const control = new AbortController();
    runningRef.current = control;
    setError(null);
    setSent(0);
    try {
      const build = await publishBuild({ app: slot.row.app, abi: slot.abi, file, notes: notes.trim(), onProgress: setSent, signal: control.signal });
      onDone(build.out ? `${slot.row.name} ${build.version} is out. Everyone who uses it is being told.` : build.summary);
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
        <span>{file ? `${file.name} · ${megabytes(file.size)}` : `Choose the ${slot.label} app file (.apk)`}</span>
        <input type="file" accept=".apk,application/vnd.android.package-archive" aria-label="App file" disabled={busy}
          onChange={(e) => { setFile(e.target.files?.[0] || null); setError(null); }} />
      </label>
      {noRoom && room ? <ErrorText>{`This file needs ${megabytes(needed)} free on the server, and ${megabytes(room.free)} is free.`}</ErrorText> : null}
      <div className="phone-apps-notes">
        <TextArea label="What's new (optional)" name="notes" rows={6} maxLength={NOTES_LIMIT} value={notes} disabled={busy} error={notesError}
          onChange={(e) => { setNotes(e.target.value); setNotesError(null); }} />
        <label className="phone-apps-import" title="Fill in from a .txt file">
          <Plus size={16} aria-hidden="true" />
          <input type="file" accept=".txt,text/plain" aria-label="Fill in from a .txt file" disabled={busy}
            onChange={(e) => { const picked = e.target.files?.[0]; e.target.value = ""; if (picked) void importNotes(picked); }} />
        </label>
      </div>
      {busy ? (
        <div className="phone-apps-progress" role="status">
          <progress max={100} value={percent} aria-label="Uploading" />
          <span className="muted">{percent < 100 ? `Uploading, ${percent}%` : "Checking the file…"}</span>
        </div>
      ) : null}
      {error ? <ErrorText>{error}</ErrorText> : null}
      <div className="dialog-actions">
        <Button type="button" variant="secondary" onClick={onClose}>Cancel</Button>
        <Button type="submit" disabled={!file || busy}>{busy ? "Uploading…" : "Upload"}</Button>
      </div>
    </form>
  );
}
