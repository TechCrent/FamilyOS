import { File, FileArchive, FileCode, FileImage, FileMusic, FileSpreadsheet, FileText, FileType, FileVideoCamera, Presentation, type LucideProps } from "lucide-react-native";
import type { ComponentType } from "react";

/** What kind of file a document is, from its name (and type when the name has no extension). */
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

const ICONS: Record<FileKind, ComponentType<LucideProps>> = {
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

const MIME: Record<string, string> = {
  pdf: "application/pdf", doc: "application/msword", docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  odt: "application/vnd.oasis.opendocument.text", rtf: "application/rtf", xls: "application/vnd.ms-excel",
  xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ods: "application/vnd.oasis.opendocument.spreadsheet",
  csv: "text/csv", ppt: "application/vnd.ms-powerpoint", pptx: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  odp: "application/vnd.oasis.opendocument.presentation", jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png", gif: "image/gif",
  webp: "image/webp", heic: "image/heic", tif: "image/tiff", tiff: "image/tiff", mp3: "audio/mpeg", m4a: "audio/mp4", wav: "audio/wav",
  mp4: "video/mp4", mov: "video/quicktime", zip: "application/zip", txt: "text/plain", md: "text/markdown",
};

/** A file name that ends in its kind's extension, taken from its type when the name has none. */
export function withExtension(filename: string, contentType?: string | null): string {
  if (extensionOf(filename) || !contentType) return filename;
  const type = contentType.split(";")[0].trim().toLowerCase();
  const ext = Object.keys(MIME).find((k) => MIME[k] === type && k !== "jpeg" && k !== "tiff");
  return ext ? `${filename}.${ext}` : filename;
}

/** "pdf", "docx"... from a file name; "" when it has none. */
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

/** The icon for a document's kind of file. */
export function fileIcon(filename: string | null | undefined, contentType?: string | null) {
  return ICONS[fileKind(filename, contentType)];
}

/** "PDF", "DOCX", "JPG"; "" when the name has no extension. */
export function extensionLabel(filename: string | null | undefined): string {
  return extensionOf(filename).toUpperCase();
}

/** The type to save a file as, from its name when the server didn't say. */
export function mimeFor(filename: string | null | undefined, contentType?: string | null): string {
  return contentType || MIME[extensionOf(filename)] || "application/octet-stream";
}
