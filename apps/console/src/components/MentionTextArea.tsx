"use client";

import { useRef, type ComponentPropsWithoutRef, type Ref } from "react";
import { mentionParts } from "@/lib/mentions";

/**
 * A text box that shows @names in green as they're typed. A text box can't colour part of its own words, so the same words
 * are drawn behind it, in step with it, and its own are see-through; the caret, selection and typing stay the box's.
 * The browser's spelling check marks the whole box or none of it, so it is off only while an @name is in the message.
 */
export function MentionTextArea({ value, usernames, everyone, areaRef, ...props }: Omit<ComponentPropsWithoutRef<"textarea">, "value"> & {
  value: string; usernames: string[]; everyone: boolean; areaRef: Ref<HTMLTextAreaElement>;
}) {
  const behind = useRef<HTMLDivElement | null>(null);
  return (
    <div className="mention-field">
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
        onScroll={(e) => { if (behind.current) behind.current.scrollTop = e.currentTarget.scrollTop; }}
      />
    </div>
  );
}
