"use client";

/** Seeing a file in the console, before it is sent and after: pictures, whole PDFs and text. */
import { useEffect, useState } from "react";
import { API_BASE, authFetch } from "@/lib/api";
import { extensionOf, fileKind } from "@/lib/fileKinds";
import { getFamilyGroupId } from "@/lib/session";
import { errorMessage } from "@/lib/useApi";
import { Dialog } from "@/components/ui/Dialog";
import { ErrorText } from "@/components/ui/ErrorText";

const MAX_TEXT_SHOWN = 60_000;
const box = { border: "1px solid var(--line)", borderRadius: 8, background: "#fff" } as const;

type Shape = "image" | "pdf" | "text" | "other";

function shapeOf(name: string, type?: string | null): Shape {
  const kind = fileKind(name, type);
  if (kind === "image" || kind === "pdf" || kind === "text") return kind;
  return extensionOf(name) === "csv" ? "text" : "other";
}

/** Can this kind of file be shown here? */
export const canPreview = (name: string, type?: string | null) => shapeOf(name, type) !== "other";

/** The file itself. `tall` for a window of its own. */
export function FileLook({ file, name, tall }: { file: Blob; name: string; tall?: boolean }) {
  const shape = shapeOf(name, file.type);
  const [url, setUrl] = useState<string | null>(null);
  const [text, setText] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    let made: string | null = null;
    void (async () => {
      setFailed(false);
      if (shape === "text") {
        const words = await file.slice(0, MAX_TEXT_SHOWN).text();
        if (live) setText(words);
      } else if (shape !== "other") {
        // Named as a PDF here, whatever the file claims to be, so the browser never runs it as a page.
        made = URL.createObjectURL(shape === "pdf" ? new Blob([file], { type: "application/pdf" }) : file);
        if (live) setUrl(made);
        else URL.revokeObjectURL(made);
      }
    })();
    return () => {
      live = false;
      if (made) URL.revokeObjectURL(made);
    };
  }, [file, shape]);

  if (shape === "other") return <p className="muted small">No preview for this kind of file.</p>;
  if (failed) return <p className="muted small">This picture can&apos;t be shown here.</p>;
  if (shape === "text") {
    return <pre style={{ ...box, color: "#111", whiteSpace: "pre-wrap", overflowWrap: "anywhere", maxHeight: tall ? "70vh" : 240, overflow: "auto", padding: 12, margin: 0 }}>{text ?? ""}</pre>;
  }
  if (!url) return <p className="muted small" role="status">Loading the preview</p>;
  if (shape === "pdf") return <iframe src={url} title={`Preview of ${name}`} style={{ ...box, width: "100%", height: tall ? "70vh" : 320 }} />;
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={url} alt={`Preview of ${name}`} onError={() => setFailed(true)} style={{ display: "block", maxWidth: "100%", maxHeight: tall ? "70vh" : 280, borderRadius: 8, margin: tall ? "0 auto" : 0 }} />;
}

/** A stored document in a window of its own. The server checks who may open it, and records it as a download. */
export function DocumentPreview({ doc, onClose }: { doc: { id: string; title: string; filename: string } | null; onClose: () => void }) {
  const [got, setGot] = useState<{ id: string; blob: Blob } | null>(null);
  const [problem, setProblem] = useState<{ id: string; text: string } | null>(null);
  const id = doc?.id;
  useEffect(() => {
    if (!id) return;
    let live = true;
    authFetch(`${API_BASE}/documents/${id}/download/`, { headers: { "X-Family-Group-Id": getFamilyGroupId() || "" } })
      .then((r) => (r.ok ? r.blob() : Promise.reject(new Error("This file couldn't be opened."))))
      .then((blob) => { if (live) { setGot({ id, blob }); setProblem(null); } })
      .catch((err) => { if (live) setProblem({ id, text: errorMessage(err, "This file couldn't be opened.") }); });
    return () => { live = false; };
  }, [id]);
  return (
    <Dialog open={doc !== null} title={doc?.title || "Preview"} onClose={() => { setGot(null); onClose(); }} wide>
      {doc && problem?.id === doc.id ? <ErrorText>{problem.text}</ErrorText>
        : doc && got?.id === doc.id ? <FileLook file={got.blob} name={doc.filename} tall />
          : <p className="muted" role="status">Getting the file</p>}
    </Dialog>
  );
}
