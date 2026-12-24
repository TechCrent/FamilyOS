"use client";

import { forwardRef, useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type MouseEvent, type SelectHTMLAttributes } from "react";
import { createPortal } from "react-dom";

/** Up to this many choices open the browser's own list; more open a list with search. */
export const MAX_PLAIN_OPTIONS = 4;

type Choice = { value: string; label: string; disabled: boolean; group: string | null };

function choicesOf(select: HTMLSelectElement): Choice[] {
  return Array.from(select.options).map((o) => ({
    value: o.value,
    label: o.label || o.text,
    disabled: o.disabled,
    group: o.parentElement instanceof HTMLOptGroupElement ? o.parentElement.label : null,
  }));
}

function labelOf(select: HTMLSelectElement): string {
  const text = select.labels?.[0]?.textContent || "";
  return text.replace(/\s+/g, " ").trim().slice(0, 60);
}

/** Set the real select's value and fire its change event, so React handlers and forms see it as usual. */
function choose(select: HTMLSelectElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value")?.set;
  setter?.call(select, value);
  select.dispatchEvent(new Event("change", { bubbles: true }));
}

/**
 * A drop-down list. It is a real <select> (same look, forms and handlers); with five or more
 * options, opening it shows a list with a search box instead of the browser's own menu.
 */
export const SearchSelect = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement>>(function SearchSelect(
  { onMouseDown, onKeyDown, ...props },
  forwarded,
) {
  const own = useRef<HTMLSelectElement | null>(null);
  const setRef = useCallback(
    (node: HTMLSelectElement | null) => {
      own.current = node;
      if (typeof forwarded === "function") forwarded(node);
      else if (forwarded) forwarded.current = node;
    },
    [forwarded],
  );
  const [open, setOpen] = useState(false);

  const wantsSearch = () => {
    const select = own.current;
    // Touch screens keep the browser's own picker: an on-screen keyboard would fight the panel.
    const coarse = typeof window !== "undefined" && window.matchMedia?.("(pointer: coarse)").matches;
    return Boolean(select && !coarse && !select.disabled && !props.multiple && !(props.size && Number(props.size) > 1) && select.options.length > MAX_PLAIN_OPTIONS);
  };

  return (
    <>
      <select
        ref={setRef}
        {...props}
        aria-haspopup={props.multiple ? undefined : "listbox"}
        aria-expanded={open || undefined}
        onMouseDown={(event: MouseEvent<HTMLSelectElement>) => {
          onMouseDown?.(event);
          if (event.defaultPrevented || event.button !== 0 || !wantsSearch()) return;
          event.preventDefault();
          own.current?.focus({ preventScroll: true });
          setOpen((was) => !was);
        }}
        onKeyDown={(event: KeyboardEvent<HTMLSelectElement>) => {
          onKeyDown?.(event);
          if (event.defaultPrevented || !wantsSearch()) return;
          const opens = event.key === "Enter" || event.key === " " || event.key === "F4" || (event.altKey && (event.key === "ArrowDown" || event.key === "ArrowUp"));
          if (opens) {
            event.preventDefault();
            setOpen(true);
          }
        }}
      />
      {open && own.current ? <SearchList select={own.current} label={props["aria-label"] || labelOf(own.current)} onClose={() => setOpen(false)} /> : null}
    </>
  );
});

function SearchList({ select, label, onClose }: { select: HTMLSelectElement; label: string; onClose: () => void }) {
  const id = useId();
  // Read the options on every render, so ones that load while the list is open appear.
  const choices = choicesOf(select);
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  const shown = q ? choices.filter((c) => c.label.toLowerCase().includes(q) || (c.group || "").toLowerCase().includes(q)) : choices;
  const pickable = shown.filter((c) => !c.disabled);
  const [active, setActive] = useState(() => Math.max(0, pickable.findIndex((c) => c.value === select.value)));
  const panel = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [place, setPlace] = useState<{ left: number; top: number; width: number; maxHeight: number; above: boolean } | null>(null);

  // Sit under the select (or above it near the bottom of the window), as wide as it or wider.
  useLayoutEffect(() => {
    const r = select.getBoundingClientRect();
    const below = window.innerHeight - r.bottom - 12;
    const above = below < 220 && r.top > below;
    const room = above ? r.top - 12 : below;
    setPlace({ left: Math.max(8, Math.min(r.left, window.innerWidth - Math.max(r.width, 280) - 8)), top: above ? r.top - 4 : r.bottom + 4, width: Math.max(r.width, 280), maxHeight: Math.max(160, Math.min(380, room)), above });
  }, [select]);

  // The panel renders once it has been placed; focus the search box then.
  const placed = place !== null;
  useEffect(() => {
    if (placed) input.current?.focus();
  }, [placed]);
  // Typing starts again from the top; on opening, the current choice is highlighted.
  const firstQuery = useRef(q);
  useEffect(() => {
    if (q !== firstQuery.current) setActive(0);
  }, [q]);

  const close = useCallback(
    (refocus: boolean) => {
      onClose();
      if (refocus) select.focus();
    },
    [onClose, select],
  );

  // A click elsewhere, scrolling the page or resizing the window closes the list.
  useEffect(() => {
    const away = (event: Event) => {
      const target = event.target as Node | null;
      if (target && (panel.current?.contains(target) || target === select)) return;
      close(false);
    };
    const opened = Date.now();
    const moved = (event: Event) => {
      if (panel.current && event.target instanceof Node && panel.current.contains(event.target)) return;
      if (Date.now() - opened < 150) return; // the opening itself can nudge a scrolled container
      close(false);
    };
    document.addEventListener("mousedown", away, true);
    window.addEventListener("scroll", moved, true);
    window.addEventListener("resize", moved);
    return () => {
      document.removeEventListener("mousedown", away, true);
      window.removeEventListener("scroll", moved, true);
      window.removeEventListener("resize", moved);
    };
  }, [close, select]);

  useEffect(() => {
    document.getElementById(`${id}-opt-${active}`)?.scrollIntoView({ block: "nearest" });
  }, [active, id, placed]);

  const pick = (value: string) => {
    const still = Array.from(select.options).some((o) => o.value === value && !o.disabled);
    if (still && value !== select.value) choose(select, value);
    close(true);
  };

  if (!place) return null;
  let group: string | null = null;
  return createPortal(
    <div
      ref={panel}
      className="search-select-panel"
      role="dialog"
      aria-label={label ? `Choose ${label}` : "Choose"}
      onMouseDown={(event) => {
        // Clicks on the panel's padding or a group heading keep focus in the search box.
        if (event.target !== input.current) event.preventDefault();
      }}
      style={{ left: place.left, width: place.width, ...(place.above ? { bottom: window.innerHeight - place.top } : { top: place.top }) }}
      onKeyDown={(event) => {
        if (event.key === "Escape" || event.key === "Tab") {
          // The list's own keys: a form dialog underneath must not also close or move focus.
          event.preventDefault();
          event.stopPropagation();
          event.nativeEvent.stopImmediatePropagation();
          close(true);
        } else if (event.key === "ArrowDown") {
          event.preventDefault();
          setActive((a) => Math.min(a + 1, pickable.length - 1));
        } else if (event.key === "ArrowUp") {
          event.preventDefault();
          setActive((a) => Math.max(a - 1, 0));
        } else if (event.key === "Enter") {
          event.preventDefault();
          if (pickable[active]) pick(pickable[active].value);
        }
      }}
    >
      <input
        ref={input}
        type="search"
        className="search-select-input"
        placeholder={`Search ${choices.length} options`}
        aria-label={label ? `Search ${label}` : "Search the options"}
        aria-controls={`${id}-list`}
        aria-activedescendant={pickable.length ? `${id}-opt-${active}` : undefined}
        value={query}
        onChange={(event) => setQuery(event.target.value)}
      />
      <ul id={`${id}-list`} role="listbox" aria-label={label ? `${label} options` : "Options"} className="search-select-list" style={{ maxHeight: place.maxHeight - 52 }}>
        {shown.map((c, i) => {
          const heading = c.group !== group ? (group = c.group) : null;
          const index = pickable.indexOf(c);
          return (
            <li key={`${c.group || ""}|${c.value}|${i}`} role="presentation">
              {heading ? <span className="search-select-group">{heading}</span> : null}
              <div
                id={index >= 0 ? `${id}-opt-${index}` : undefined}
                role="option"
                aria-selected={c.value === select.value}
                aria-disabled={c.disabled || undefined}
                data-active={index === active || undefined}
                className="search-select-option"
                onMouseEnter={() => index >= 0 && setActive(index)}
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => !c.disabled && pick(c.value)}
              >
                {c.label || " "}
              </div>
            </li>
          );
        })}
        {!shown.length ? <li className="search-select-empty muted">Nothing matches "{query.trim()}".</li> : null}
      </ul>
    </div>,
    // Inside a modal dialog or drawer, so screen readers (which hide what's outside it) reach it.
    (select.closest('[aria-modal="true"]') as HTMLElement | null) ?? document.body,
  );
}
