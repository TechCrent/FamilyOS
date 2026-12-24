import { File, FileArchive, FileCode, FileImage, FileMusic, FileSpreadsheet, FileText, FileType, FileVideoCamera, Presentation, type LucideIcon } from "lucide-react";

/** What kind of file a document is, from its name (and type when the name has no extension). Same as the phone's lib/fileKinds.ts. */
export type FileKind = "pdf" | "word" | "sheet" | "slides" | "image" | "audio" | "video" | "archive" | "text" | "other";

const BY_EXTENSION: Record<string, FileKind> = {
  pdf: "pdf",
  doc: "word", docx: "word", odt: "word", rtf: "word",
  xls: "sheet", xlsx: "sheet", ods: "sheet", csv: "sheet",
  ppt: "slides", pptx: "slides", odp: "slides",
  jpg: "image", jpeg: "image", png: "image", gif: "image", webp: "image", heic: "image", tif: "image", tiff: "image",
  mp3: "audio", m4a: "audio", wav: "audio",
  mp4: "video", mov: "video",
  zip: "archive",
  txt: "text", md: "text",
};

const ICONS: Record<FileKind, LucideIcon> = {
  pdf: FileText,
  word: FileType,
  sheet: FileSpreadsheet,
  slides: Presentation,
  image: FileImage,
  audio: FileMusic,
  video: FileVideoCamera,
  archive: FileArchive,
  text: FileCode,
  other: File,
};

export function extensionOf(filename: string | null | undefined): string {
  const m = /\.([A-Za-z0-9]{1,5})$/.exec(filename || "");
  return m ? m[1].toLowerCase() : "";
}

export function fileKind(filename: string | null | undefined, contentType?: string | null): FileKind {
  const byName = BY_EXTENSION[extensionOf(filename)];
  if (byName) return byName;
  const t = (contentType || "").toLowerCase();
  if (t.startsWith("image/")) return "image";
  if (t.startsWith("audio/")) return "audio";
  if (t.startsWith("video/")) return "video";
  if (t === "application/pdf") return "pdf";
  return "other";
}

export function fileIcon(filename: string | null | undefined, contentType?: string | null): LucideIcon {
  return ICONS[fileKind(filename, contentType)];
}

/** "PDF", "DOCX", "JPG"; "" when the name has no extension. */
export function extensionLabel(filename: string | null | undefined): string {
  return extensionOf(filename).toUpperCase();
}
