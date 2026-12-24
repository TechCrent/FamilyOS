"use client";

import { useId, useState, type ReactNode } from "react";
import { Info } from "lucide-react";

/**
 * Page title and at most one primary action. What the page covers and its privacy rules (`intro`, `note`) open from the
 * small button beside the title, so pages stay clean. `always` keeps a line on the page itself:
 * use it only for a warning about danger, money or something that can't be undone.
 */
export function PageHeader({ title, intro, action, note, always }: {
  title: string;
  intro?: ReactNode;
  action?: ReactNode;
  note?: ReactNode;
  always?: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <header className="page-header">
      <div className="page-header-row">
        <div className="page-title-row">
          <h1 className="page-title">{title}</h1>
          {intro || note ? (
            <button type="button" className="page-about-btn" aria-expanded={open} aria-controls={id} aria-label="About this page" title="About this page"
              onClick={() => setOpen((v) => !v)}>
              <Info size={17} aria-hidden="true" />
            </button>
          ) : null}
        </div>
        {action ? <div className="page-header-action">{action}</div> : null}
      </div>
      {always ? <p className="page-intro">{always}</p> : null}
      {open ? (
        <div className="page-about" id={id}>
          {intro ? <p className="page-intro">{intro}</p> : null}
          {note ? <p className="page-note muted small">{note}</p> : null}
        </div>
      ) : null}
    </header>
  );
}
