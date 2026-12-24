import type { ReactNode } from "react";
import { fileIcon } from "@/lib/fileKinds";

/** A document's title with the icon for its kind of file (PDF, Word, spreadsheet, photo...). */
export function FileTitle({ filename, contentType, children }: { filename?: string | null; contentType?: string | null; children: ReactNode }) {
  const Icon = fileIcon(filename, contentType);
  return (
    <span className="file-title">
      <Icon size={16} aria-hidden="true" className="file-title-icon" />
      <span>{children}</span>
    </span>
  );
}
