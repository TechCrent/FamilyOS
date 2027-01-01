"use client";

/**
 * Photos, files and voice notes in the console's chat (finance plan, Part D: D1 reading, D3 sending).
 * Files are fetched with the session's token, as everywhere else, and shown from memory: nothing
 * is stored in the browser. A photo opens full size with zoom and Download; a voice note plays once,
 * at 1x, 1.5x or 2x; a photo sent "as a file" shows as a file.
 */
import { useEffect, useRef, useState } from "react";
import { Download, FileText, Image as ImageIcon, Mic, Pause, Play, Send, Square, Trash2, X, ZoomIn, ZoomOut } from "lucide-react";
import { API_BASE, authFetch } from "@/lib/api";
import { DocumentPreview, FileLook, canPreview } from "@/components/FilePreview";
import { Button } from "@/components/ui/Button";
import { getFamilyGroupId, getToken } from "@/lib/session";

export type Attachment = {
  document_id: string | null; title: string | null; accessible: boolean;
  filename?: string; content_type?: string; size_bytes?: number; sent_as?: string | null;
};

function headers(): Record<string, string> {
  const h: Record<string, string> = {};
  const token = getToken();
  const family = getFamilyGroupId();
  if (family) h["X-Family-Group-Id"] = family;
  return h;
}

/** The file's bytes as a local object URL, fetched with the session's token; freed when unused. */
function useBlobUrl(documentId: string | null, wanted = true) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!documentId || !wanted) return;
    let live = true;
    let made: string | null = null;
    authFetch(`${API_BASE}/documents/${documentId}/download/`, { headers: headers() })
      .then((r) => (r.ok ? r.blob() : Promise.reject(new Error(String(r.status)))))
      .then((b) => {
        if (!live) return;
        made = URL.createObjectURL(b);
        setUrl(made);
      })
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
      if (made) URL.revokeObjectURL(made);
    };
  }, [documentId, wanted]);
  return { url, failed };
}

export function sizeText(bytes?: number) {
  if (!bytes) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function ext(name?: string | null) {
  const m = /\.([a-z0-9]+)$/i.exec(name || "");
  return m ? m[1].toUpperCase() : "";
}

async function download(documentId: string, filename: string) {
  const r = await authFetch(`${API_BASE}/documents/${documentId}/download/`, { headers: headers() });
  if (!r.ok) throw new Error("The file couldn't be downloaded.");
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

/** One attachment: a photo, a voice note or a file card. */
export function AttachmentView({ a, onError }: { a: Attachment; onError?: (e: string) => void }) {
  if (!a.accessible || !a.document_id) return <div className="msg-attachment muted">A document you don&apos;t have access to</div>;
  const type = a.content_type || "";
  if (type.startsWith("audio/")) return <VoicePlayer documentId={a.document_id} label={a.title || "Voice note"} />;
  if (type.startsWith("image/") && a.sent_as !== "file") return <Photo a={a} onError={onError} />;
  return <FileCard a={a} onError={onError} />;
}

function FileCard({ a, onError }: { a: Attachment; onError?: (e: string) => void }) {
  const [seeing, setSeeing] = useState(false);
  const name = a.filename || a.title || "file";
  return (
    <div className="msg-file">
      <FileText size={22} aria-hidden="true" />
      <div className="msg-file-text">
        <strong>{a.title || a.filename}</strong>
        <span className="muted small">{[ext(a.filename), sizeText(a.size_bytes)].filter(Boolean).join(" · ")}</span>
      </div>
      {canPreview(name, a.content_type) ? <Button type="button" size="small" variant="quiet" aria-label={`Preview ${a.title || a.filename}`} onClick={() => setSeeing(true)}>Preview</Button> : null}
      <Button type="button" size="small" variant="quiet" aria-label={`Download ${a.title || a.filename}`}
        onClick={() => void download(a.document_id!, a.filename || a.title || "file").catch((e: Error) => onError?.(e.message))}>
        <Download size={16} aria-hidden="true" /> Download
      </Button>
      <DocumentPreview doc={seeing ? { id: a.document_id!, title: a.title || name, filename: name } : null} onClose={() => setSeeing(false)} />
    </div>
  );
}

function Photo({ a, onError }: { a: Attachment; onError?: (e: string) => void }) {
  const { url, failed } = useBlobUrl(a.document_id);
  const [open, setOpen] = useState(false);
  const [zoom, setZoom] = useState(false);
  if (failed) return <div className="msg-attachment muted">This photo couldn&apos;t be loaded.</div>;
  return (
    <>
      <button type="button" className="msg-photo" onClick={() => setOpen(true)} aria-label={`Photo ${a.title || ""}. Open it full size.`}>
        {url ? <img src={url} alt={a.title || "Photo"} /> : <span className="msg-photo-wait"><ImageIcon size={20} aria-hidden="true" /></span>}
      </button>
      {open && url ? (
        <div className="photo-viewer" role="dialog" aria-modal="true" aria-label={a.title || "Photo"} onKeyDown={(e) => e.key === "Escape" && setOpen(false)}>
          <div className="photo-viewer-bar">
            <span>{a.title || "Photo"}</span>
            <Button type="button" size="small" variant="quiet" onClick={() => setZoom((z) => !z)} aria-pressed={zoom}>
              {zoom ? <ZoomOut size={16} aria-hidden="true" /> : <ZoomIn size={16} aria-hidden="true" />} {zoom ? "Fit" : "Zoom"}
            </Button>
            <Button type="button" size="small" variant="quiet"
              onClick={() => void download(a.document_id!, a.filename || "photo.jpg").catch((e: Error) => onError?.(e.message))}>
              <Download size={16} aria-hidden="true" /> Download
            </Button>
            <button type="button" className="ui-icon-btn" aria-label="Close" autoFocus onClick={() => setOpen(false)}><X size={18} aria-hidden="true" /></button>
          </div>
          <div className={zoom ? "photo-viewer-body zoomed" : "photo-viewer-body"} onDoubleClick={() => setZoom((z) => !z)}>
            <img src={url} alt={a.title || "Photo"} />
          </div>
        </div>
      ) : null}
    </>
  );
}

const SPEEDS = [1, 1.5, 2];

/** A voice note: plays once, at 1x, 1.5x or 2x. */
export function VoicePlayer({ documentId, label, src }: { documentId?: string; label: string; src?: string }) {
  const [wanted, setWanted] = useState(false);
  const { url } = useBlobUrl(documentId || null, wanted && !src);
  const audio = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);
  const [pos, setPos] = useState(0);
  const [len, setLen] = useState(0);
  const [speed, setSpeed] = useState(1);
  const source = src || url;

  useEffect(() => {
    if (source && wanted && audio.current && audio.current.paused) void audio.current.play().catch(() => undefined);
  }, [source, wanted]);

  const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  return (
    <div className="voice-note">
      <button type="button" className="voice-play" aria-label={`${label}. ${playing ? "Pause" : "Play"}.`}
        onClick={() => {
          if (!source) return setWanted(true);
          const el = audio.current!;
          if (el.paused) void el.play();
          else el.pause();
        }}>
        {playing ? <Pause size={16} aria-hidden="true" /> : <Play size={16} aria-hidden="true" />}
      </button>
      <div className="voice-track" aria-hidden="true"><span style={{ width: len ? `${(pos / len) * 100}%` : "0%" }} /></div>
      <span className="muted small num">{len ? `${clock(pos)} / ${clock(len)}` : label}</span>
      <button type="button" className="voice-speed" aria-label={`Playback speed ${speed} times. Change it.`}
        onClick={() => {
          const next = SPEEDS[(SPEEDS.indexOf(speed) + 1) % SPEEDS.length];
          setSpeed(next);
          if (audio.current) audio.current.playbackRate = next;
        }}>{speed}×</button>
      {source ? (
        <audio ref={audio} src={source} preload="metadata"
          onPlay={() => { setPlaying(true); if (audio.current) audio.current.playbackRate = speed; }}
          onPause={() => setPlaying(false)}
          onEnded={() => { setPlaying(false); if (audio.current) audio.current.currentTime = 0; }}
          onTimeUpdate={(e) => setPos(e.currentTarget.currentTime)}
          onLoadedMetadata={(e) => setLen(Number.isFinite(e.currentTarget.duration) ? e.currentTarget.duration : 0)} />
      ) : null}
    </div>
  );
}

// --- sending ----------------------------------------------------------------------------------------

export type Outgoing = { file: File; caption: string; preview: string | null };

/** Store a file on the chat (Documents), then post it as its own message with its caption. */
export async function sendFiles(convId: string, items: Outgoing[], kind: "photo" | "file" | "voice_note", replyTo?: string) {
  for (let i = 0; i < items.length; i++) {
    const it = items[i];
    const form = new FormData();
    form.append("file", it.file, it.file.name);
    form.append("title", it.file.name.replace(/\.[^.]+$/, ""));
    form.append("kind", kind === "photo" && !it.file.type.startsWith("image/") ? "file" : kind);
    form.append("allow_duplicate", "true");
    const up = await authFetch(`${API_BASE}/documents/records/Conversation/${convId}/`, { method: "POST", headers: headers(), body: form });
    const made = await up.json().catch(() => ({}));
    if (!up.ok) throw new Error(made?.error?.message || made?.detail || "The file couldn't be stored.");
    const post = await authFetch(`${API_BASE}/messages/conversations/${convId}/messages/`, {
      method: "POST", headers: { ...headers(), "Content-Type": "application/json" },
      body: JSON.stringify({ body: it.caption.trim(), document_ids: [made.document.id], reply_to: i === 0 ? replyTo : undefined, client_id: crypto.randomUUID() }),
    });
    if (!post.ok) {
      const e = await post.json().catch(() => ({}));
      throw new Error(e?.error?.message || "The message couldn't be sent.");
    }
  }
}

/** Picked photos and files, each with a caption, before they go. */
export function OutgoingTray({ items, onChange, onSend, onCancel, busy }: {
  items: Outgoing[]; onChange: (items: Outgoing[]) => void; onSend: () => void; onCancel: () => void; busy: boolean;
}) {
  const [seeing, setSeeing] = useState<File | null>(null);
  return (
    <div className="outgoing" aria-label="Photos and files to send">
      {items.map((it, i) => (
        <div key={`${it.file.name}-${i}`} className="outgoing-row">
          {it.preview ? <img src={it.preview} alt="" className="outgoing-thumb" /> : <FileText size={28} aria-hidden="true" />}
          <div className="outgoing-text">
            <strong>{it.file.name}</strong>
            <span className="muted small">{[ext(it.file.name), sizeText(it.file.size)].filter(Boolean).join(" · ")}</span>
            <input aria-label={`Caption for ${it.file.name}`} placeholder="Add a caption…" value={it.caption}
              onChange={(e) => onChange(items.map((x, j) => (j === i ? { ...x, caption: e.target.value } : x)))} />
          </div>
          {canPreview(it.file.name, it.file.type) ? <Button type="button" size="small" variant="quiet" aria-label={`Preview ${it.file.name}`} aria-pressed={seeing === it.file} onClick={() => setSeeing(seeing === it.file ? null : it.file)}>Preview</Button> : null}
          <button type="button" className="ui-icon-btn" aria-label={`Take out ${it.file.name}`} onClick={() => onChange(items.filter((_, j) => j !== i))}>
            <X size={16} aria-hidden="true" />
          </button>
        </div>
      ))}
      {seeing && items.some((it) => it.file === seeing) ? <FileLook file={seeing} name={seeing.name} /> : null}
      <div className="cluster">
        <Button type="button" size="small" variant="quiet" onClick={onCancel}>Cancel</Button>
        <Button type="button" size="small" onClick={onSend} disabled={busy || !items.length}>
          <Send size={14} aria-hidden="true" /> {busy ? "Sending…" : `Send ${items.length} ${items.length === 1 ? "item" : "items"}`}
        </Button>
      </div>
    </div>
  );
}

/**
 * A voice note from the browser's microphone: record, stop, listen, then
 * send or bin it, like a locked recording on the phone.
 */
export function VoiceRecorder({ onSend, onError }: { onSend: (file: File) => Promise<void>; onError: (e: string) => void }) {
  const [state, setState] = useState<"idle" | "recording" | "review">("idle");
  const [seconds, setSeconds] = useState(0);
  const [clip, setClip] = useState<{ file: File; url: string } | null>(null);
  const rec = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const timer = useRef<number | null>(null);
  const elapsed = useRef(0);

  useEffect(() => () => {
    if (timer.current) window.clearInterval(timer.current);
    rec.current?.stream.getTracks().forEach((t) => t.stop());
  }, []);

  async function start() {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const type = MediaRecorder.isTypeSupported("audio/webm") ? "audio/webm" : "audio/ogg";
      const r = new MediaRecorder(stream, { mimeType: type });
      chunks.current = [];
      r.ondataavailable = (e) => e.data.size && chunks.current.push(e.data);
      r.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(chunks.current, { type });
        const s = Math.max(1, Math.round(elapsed.current));
        const name = `Voice note ${Math.floor(s / 60)}.${String(s % 60).padStart(2, "0")}.${type === "audio/webm" ? "webm" : "ogg"}`;
        const file = new File([blob], name, { type });
        setClip({ file, url: URL.createObjectURL(blob) });
        setState("review");
      };
      rec.current = r;
      r.start();
      setSeconds(0);
      setState("recording");
      const began = Date.now();
      elapsed.current = 0;
      timer.current = window.setInterval(() => {
        elapsed.current = (Date.now() - began) / 1000;
        setSeconds(elapsed.current);
      }, 250);
    } catch {
      onError("The microphone isn't available. Allow it for this site in the browser.");
    }
  }

  function stop() {
    if (timer.current) window.clearInterval(timer.current);
    rec.current?.stop();
  }

  function bin() {
    if (clip) URL.revokeObjectURL(clip.url);
    setClip(null);
    setState("idle");
  }

  if (state === "idle") {
    return (
      <button type="button" className="ui-icon-btn" aria-label="Record a voice note" title="Record a voice note" onClick={() => void start()}>
        <Mic size={18} aria-hidden="true" />
      </button>
    );
  }
  if (state === "recording") {
    return (
      <div className="voice-recording" role="status" aria-live="polite">
        <span className="rec-dot" aria-hidden="true" /> Recording <span className="num">{Math.floor(seconds / 60)}:{String(Math.floor(seconds % 60)).padStart(2, "0")}</span>
        <Button type="button" size="small" variant="secondary" onClick={stop}><Square size={12} aria-hidden="true" /> Stop</Button>
      </div>
    );
  }
  return (
    <div className="voice-recording">
      {clip ? <VoicePlayer src={clip.url} label="Your voice note" /> : null}
      <button type="button" className="ui-icon-btn" aria-label="Throw it away" onClick={bin}><Trash2 size={16} aria-hidden="true" /></button>
      <Button type="button" size="small" onClick={() => clip && void onSend(clip.file).then(bin).catch((e: Error) => onError(e.message))}>
        <Send size={14} aria-hidden="true" /> Send
      </Button>
    </div>
  );
}

/** Who is typing: each person's name with dots, the newest last; past three, "+N more". */
export function TypingLine({ names }: { names: string[] }) {
  if (!names.length) return null;
  const shown = names.slice(-3);
  const more = names.length - shown.length;
  return (
    <div className="typing-stack" aria-live="polite" aria-label={`${names.join(", ")} ${names.length === 1 ? "is" : "are"} typing`}>
      {more ? <span className="typing-more">+{more} more typing</span> : null}
      {shown.map((n) => (
        <span key={n} className="typing-bubble"><strong>{n.split(" ")[0]}</strong><span className="typing-dots" aria-hidden="true"><i /><i /><i /></span></span>
      ))}
    </div>
  );
}

/** "Today", "Yesterday", the weekday this week, else the date. */
export function dayLabel(iso: string, now = new Date()) {
  const d = new Date(iso);
  const start = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const days = Math.round((start(now) - start(d)) / 86_400_000);
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days < 7) return d.toLocaleDateString("en-GB", { weekday: "long" });
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}
