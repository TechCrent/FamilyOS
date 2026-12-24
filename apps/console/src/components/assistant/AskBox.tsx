"use client";

import { ArrowUp, Square } from "lucide-react";
import { forwardRef } from "react";
import { AiMark } from "@/components/brand/Mark";

/** The question box: Enter sends, Shift and Enter starts a new line, and the round button sends or stops. */
export const AskBox = forwardRef<HTMLTextAreaElement, {
  value: string; onChange: (v: string) => void; onSend: () => void; onStop: () => void;
  ready: boolean; busy: boolean; followUp: boolean;
}>(function AskBox({ value, onChange, onSend, onStop, ready, busy, followUp }, ref) {
  return (
    <form className="ask-box" onSubmit={(e) => { e.preventDefault(); onSend(); }}>
      <textarea ref={ref} aria-label="Your question" rows={1} maxLength={1000} value={value} disabled={!ready || busy}
        placeholder={followUp ? "Ask a follow-up" : "Ask FamilyAI"} onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            onSend();
          }
        }} />
      {busy
        ? <button key="stop" type="button" className="ask-send" aria-label="Stop" title="Stop" onClick={onStop}><Square size={14} fill="currentColor" aria-hidden="true" /></button>
        : <button key="ask" type="submit" className="ask-send" aria-label="Ask" title="Ask" disabled={!ready || value.trim().length < (followUp ? 1 : 3)}><ArrowUp size={19} aria-hidden="true" /></button>}
    </form>
  );
});

/** The question being answered, and what FamilyAI is looking at. */
export function AskWorking({ question, note }: { question: string; note: string }) {
  return (
    <>
      <p className="ask-question">{question}</p>
      <p className="ask-thinking" role="status"><AiMark size={20} /><span>{note}</span></p>
    </>
  );
}
