/** D11 documents: shapes and file wording. The server applies every access rule. */

export type Doc = {
  id: string;
  title: string;
  owner_type: string;
  classification: string;
  category: { id: string; name: string } | null;
  tags: string[];
  uploaded_by: string;
  file: { filename: string; size_bytes: number };
  created_at: string;
  status?: string;
  current_version?: number;
  /** Where it's attached (the kind of record and what it is there), never which record. */
  attached?: { area: string; record_type: string; kind: string; kind_label: string }[];
};

/** Record types that take documents, for the "Attached to" filter. */
export type RecordType = { record_type: string; area: string; label: string; kinds: { code: string; label: string }[] };

export type DocDetail = {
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
  file: { filename: string; content_type: string };
};

export type Version = { number: number; summary: string; by: string | null; at: string; size_bytes: number; filename: string; current: boolean; scan_status: string };

export const OWNER_LABELS: Record<string, string> = { personal: "Mine", family: "Family", business: "Business", household: "Household" };

/** "2.4 MB", "830 KB", "120 bytes". */
export function sizeText(bytes: number | null | undefined) {
  if (bytes === null || bytes === undefined || Number.isNaN(bytes)) return "";
  if (bytes < 1024) return `${bytes} bytes`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** A filename safe to save on the phone: no path separators or odd characters. */
export function safeFilename(name: string, fallback = "document") {
  const cleaned = (name || "").replace(/[\\/:*?"<>|]+/g, "_").replace(/\s+/g, " ").trim();
  return cleaned || fallback;
}

/** Files the scanner hasn't cleared aren't opened on the phone. */
export function canOpen(scanStatus: string | undefined) {
  return !scanStatus || scanStatus === "clean" || scanStatus === "skipped" || scanStatus === "not_scanned";
}
