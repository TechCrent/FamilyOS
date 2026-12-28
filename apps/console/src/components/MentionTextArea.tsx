"use client";

import { useEffect, useLayoutEffect, useRef, type ComponentPropsWithoutRef, type Ref } from "react";
import { mentionParts } from "@/lib/mentions";

/** The box grows up to this many lines, or this share of the window height on a short screen, then scrolls inside itself. */
const MAX_LINES = 6;
const MAX_WINDOW_SHARE = 0.4;

/** Grow or shrink a text box to fit its words, then keep the words drawn behind it level with it. */
function fit(area: HTMLTextAreaElement, behind: HTMLDivElement | null) {
  area.style.height = "auto";
  const style = getComputedStyle(area);
  const line = parseFloat(style.lineHeight) || parseFloat(style.fontSize) * 1.45;
  const edges = parseFloat(style.paddingTop) + parseFloat(style.paddingBottom) + parseFloat(style.borderTopWidth) + parseFloat(style.borderBottomWidth);
  const cap = Math.max(Math.min(MAX_LINES * line + edges, window.innerHeight * MAX_WINDOW_SHARE), parseFloat(style.minHeight) || 0);
  const wanted = area.scrollHeight + parseFloat(style.borderTopWidth) + parseFloat(style.borderBottomWidth);
  area.style.height = `${Math.min(wanted, cap)}px`;
  area.style.overflowY = wanted > cap ? "auto" : "hidden";
  if (behind) behind.scrollTop = area.scrollTop;
}

/**
 * A text box that shows @names in green as they're typed. A text box can't colour part of its own words, so the same words
 * are drawn behind it, in step with it, and its own are see-through; the caret, selection and typing stay the box's.
 * The browser's spelling check marks the whole box or none of it, so it is off only while an @name is in the message.
 * The box grows with what is typed, up to a few lines, then scrolls; the words behind follow its height and scroll.
 */
export function MentionTextArea({ value, usernames, everyone, areaRef, ...props }: Omit<ComponentPropsWithoutRef<"textarea">, "value"> & {
  value: string; usernames: string[]; everyone: boolean; areaRef: Ref<HTMLTextAreaElement>;
}) {
  const behind = useRef<HTMLDivElement | null>(null);
  const field = useRef<HTMLDivElement | null>(null);
  const own = () => field.current?.querySelector("textarea") ?? null;

  // Every change of the words (typing, a draft put in, a send clearing it) and of the box's width.
  useLayoutEffect(() => {
    const area = own();
    if (area) fit(area, behind.current);
  }, [value]);
  useEffect(() => {
    const area = field.current?.querySelector("textarea") ?? null;
    if (!area) return;
    let width = area.clientWidth;
    const refit = () => {
      if (area.clientWidth === width) return;
      width = area.clientWidth;
      fit(area, behind.current);
    };
    const watch = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(refit);
    watch?.observe(area);
    window.addEventListener("resize", refit);
    return () => { watch?.disconnect(); window.removeEventListener("resize", refit); };
  }, []);

  return (
    <div className="mention-field" ref={field}>
      <div className="mention-behind" aria-hidden="true" ref={behind}>
        {mentionParts(value, usernames, everyone, null).map((p, i) => (p.kind === "plain" ? p.text : <span key={i} className="mention-typed">{p.text}</span>))}
        {/* A last empty line only takes up room if something follows it. */}
        {"\u200b"}
      </div>
      <textarea
        {...props}
        ref={areaRef}
        value={value}
        spellCheck={!/(^|\s)@/.test(value)}
        onScroll={(e) => { if (behind.current) behind.current.scrollTop = e.currentTarget.scrollTop; props.onScroll?.(e); }}
      />
    </div>
  );
}
