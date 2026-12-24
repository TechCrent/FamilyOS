"use client";

import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { MoreHorizontal } from "lucide-react";

export type MenuAction = {
  label: string;
  onSelect: () => void;
  destructive?: boolean;
  disabled?: boolean;
  hidden?: boolean;
};

/**
 * Secondary actions behind one "More actions" button, so a record shows one primary action
 * and not a row of equal buttons. Keyboard: arrows move, Escape closes, focus returns.
 */
export function ActionMenu({
  actions,
  label = "More actions",
  icon,
  align = "end",
}: {
  actions: MenuAction[];
  label?: string;
  /** Trigger icon; defaults to the three dots. */
  icon?: ReactNode;
  align?: "start" | "end";
}) {
  const shown = actions.filter((a) => !a.hidden);
  const [open, setOpen] = useState(false);
  const id = useId();
  const buttonRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLUListElement>(null);

  useEffect(() => {
    if (!open) return;
    const items = () => [...(menuRef.current?.querySelectorAll<HTMLButtonElement>("button:not(:disabled)") || [])];
    items()[0]?.focus();
    function onDown(event: MouseEvent) {
      if (!menuRef.current?.contains(event.target as Node) && !buttonRef.current?.contains(event.target as Node)) setOpen(false);
    }
    function onKey(event: KeyboardEvent) {
      const list = items();
      const index = list.indexOf(document.activeElement as HTMLButtonElement);
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        setOpen(false);
        buttonRef.current?.focus();
      } else if (event.key === "ArrowDown") {
        event.preventDefault();
        list[(index + 1) % list.length]?.focus();
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        list[(index - 1 + list.length) % list.length]?.focus();
      } else if (event.key === "Tab") {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey, true);
    };
  }, [open]);

  if (shown.length === 0) return null;

  return (
    <div className="action-menu">
      <button
        ref={buttonRef}
        type="button"
        className="ui-icon-btn"
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => setOpen((v) => !v)}
      >
        {icon ?? <MoreHorizontal size={18} aria-hidden="true" />}
      </button>
      {open ? (
        <ul className={align === "start" ? "action-menu-list start" : "action-menu-list"} role="menu" id={id} ref={menuRef}>
          {shown.map((action) => (
            <li key={action.label} role="none">
              <button
                type="button"
                role="menuitem"
                className={action.destructive ? "danger" : undefined}
                disabled={action.disabled}
                onClick={() => {
                  setOpen(false);
                  buttonRef.current?.focus();
                  action.onSelect();
                }}
              >
                {action.label}
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
