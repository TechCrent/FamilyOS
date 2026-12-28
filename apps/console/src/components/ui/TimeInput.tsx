"use client";

import { useEffect, useLayoutEffect, useRef, useState, type InputHTMLAttributes } from "react";
import { createPortal } from "react-dom";
import { Clock as ClockIcon } from "lucide-react";
import { AM_PM, HOURS, MINUTES, fromClock, toClock, type Clock } from "@/lib/clock";

const WIDTH = 252;
const HEIGHT = 300;
const two = (n: number) => String(n).padStart(2, "0");

/** Set the real input's value and fire its event, so React handlers and forms see it as usual. */
function write(input: HTMLInputElement, value: string) {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(input, value);
  input.dispatchEvent(new Event("input", { bubbles: true }));
}

/** A time, or a date and time: typed as usual, or chosen on a digital clock with hour, minute, and AM or PM. */
export function TimeInput({ type, clockLabel, ...props }: InputHTMLAttributes<HTMLInputElement> & { type: "time" | "datetime-local"; clockLabel?: string }) {
  const input = useRef<HTMLInputElement>(null);
  const [open, setOpen] = useState<Opened | null>(null);

  function pick(clock: Clock) {
    const el = input.current;
    if (!el) return;
    const today = new Date();
    const day = el.value.slice(0, 10) || `${today.getFullYear()}-${two(today.getMonth() + 1)}-${two(today.getDate())}`;
    write(el, type === "time" ? fromClock(clock) : `${day}T${fromClock(clock)}`);
  }

  /** Under the box, or above it near the bottom of the window. */
  function show(button: HTMLElement) {
    const el = input.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    const above = window.innerHeight - r.bottom < HEIGHT + 12 && r.top > HEIGHT + 12;
    setOpen({
      button, value: (type === "time" ? el.value : el.value.slice(11)).slice(0, 5), into: el.closest<HTMLElement>('[aria-modal="true"]') ?? document.body,
      left: Math.max(8, Math.min(r.left, window.innerWidth - WIDTH - 8)),
      top: above ? r.top - HEIGHT - 4 : Math.max(8, Math.min(r.bottom + 4, window.innerHeight - HEIGHT - 8)),
    });
  }

  return (
    <span className="time-input">
      <input ref={input} type={type} {...props} />
      <button type="button" disabled={props.disabled} aria-label={`Choose ${clockLabel ? clockLabel.toLowerCase() : "the time"} on a clock`} aria-haspopup="dialog" aria-expanded={Boolean(open)}
        onClick={(e) => { e.preventDefault(); if (open) setOpen(null); else show(e.currentTarget); }}><ClockIcon size={16} aria-hidden="true" /></button>
      {open ? <ClockPanel {...open} onPick={pick} onClose={() => setOpen(null)} /> : null}
    </span>
  );
}

type Opened = { button: HTMLElement; into: HTMLElement; value: string; left: number; top: number };

function ClockPanel({ button, into, value, left, top, onPick, onClose }: Opened & { onPick: (c: Clock) => void; onClose: () => void }) {
  const [now, setNow] = useState<Clock>(() => toClock(value));
  const panel = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  useEffect(() => { close.current = onClose; });

  useLayoutEffect(() => {
    panel.current?.querySelectorAll<HTMLElement>("[aria-selected=true]").forEach((el, i) => {
      if (el.parentElement) el.parentElement.scrollTop = el.offsetTop - el.parentElement.offsetTop - 80;
      if (!i) el.focus({ preventScroll: true });
    });
  }, []);

  // A click elsewhere, or scrolling the page, closes it. The time is already in the box.
  useEffect(() => {
    const inside = (e: Event) => e.target instanceof Node && Boolean(panel.current?.contains(e.target) || button.contains(e.target));
    const away = (e: Event) => { if (!inside(e)) close.current(); };
    const opened = Date.now();
    const moved = (e: Event) => { if (Date.now() - opened > 200) away(e); }; // the opening itself can nudge a scrolled container
    document.addEventListener("mousedown", away, true);
    window.addEventListener("scroll", moved, true);
    window.addEventListener("resize", moved);
    return () => {
      document.removeEventListener("mousedown", away, true);
      window.removeEventListener("scroll", moved, true);
      window.removeEventListener("resize", moved);
    };
  }, [button]);

  const set = (part: Partial<Clock>) => {
    const next = { ...now, ...part };
    setNow(next);
    onPick(next);
  };
  const column = (label: string, items: readonly string[], key: keyof Clock) => (
    <div role="listbox" aria-label={label} onKeyDown={(e) => {
      const step = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
      if (!step) return;
      e.preventDefault();
      const next = (now[key] + step + items.length) % items.length;
      set({ [key]: next });
      (e.currentTarget.children[next] as HTMLElement | undefined)?.focus();
    }}>
      {items.map((item, i) => (
        <button key={item} type="button" role="option" aria-selected={now[key] === i} tabIndex={now[key] === i ? 0 : -1} onClick={() => set({ [key]: i })}>{item}</button>
      ))}
    </div>
  );

  return createPortal(
    <div ref={panel} className="clock-panel" role="dialog" aria-label="Choose a time" style={{ left, top, width: WIDTH, height: HEIGHT }}
      onClick={(e) => e.stopPropagation()}
      onKeyDown={(e) => {
        if (e.key !== "Escape" && e.key !== "Enter") return;
        // The clock's own keys: a form underneath must not also close or be sent.
        e.preventDefault();
        e.stopPropagation();
        e.nativeEvent.stopImmediatePropagation();
        onClose();
        button.focus();
      }}>
      <p aria-live="polite">{`${HOURS[now.hour]}:${MINUTES[now.minute]} ${AM_PM[now.half]}`}</p>
      <div className="clock-columns">
        {column("Hour", HOURS, "hour")}
        {column("Minute", MINUTES, "minute")}
        {column("AM or PM", AM_PM, "half")}
      </div>
      <button type="button" className="ui-btn small" onClick={() => { onPick(now); onClose(); button.focus(); }}>Done</button>
    </div>,
    into,
  );
}
