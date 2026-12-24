"use client";

import { Check } from "lucide-react";
import type { CSSProperties } from "react";

export const STEPS = ["Setup code", "Your family", "About you", "Sign-ins", "Authenticator"] as const;
const CODE_LENGTH = 6;
const MIN_PASSWORD = 8;

export function StepRail({ step }: { step: number }) {
  return (
    <div className="setup-rail">
      <ol aria-label="Progress">
        {STEPS.map((name, i) => (
          <li key={name} data-state={i < step ? "done" : i === step ? "now" : "next"} aria-current={i === step ? "step" : undefined}>
            <span className="setup-dot">{i < step ? <Check size={12} strokeWidth={3} aria-hidden="true" /> : i + 1}</span>
            <span className="sr-only">{name}{i < step ? ", done" : ""}</span>
          </li>
        ))}
      </ol>
      <span className="setup-rail-line" aria-hidden="true"><i style={{ transform: `scaleX(${Math.min(step, STEPS.length - 1) / (STEPS.length - 1)})` }} /></span>
    </div>
  );
}

/** Ticks appear as the password meets each rule the server checks. */
export function PasswordHints({ value: typed, other: typedOther }: { value: string; other?: string }) {
  // Spaces around a password never count.
  const value = typed.trim();
  const other = typedOther?.trim();
  const rules = [
    { label: `${MIN_PASSWORD} characters or more`, ok: value.length >= MIN_PASSWORD },
    { label: "Not only numbers", ok: /\D/.test(value) },
    ...(other === undefined ? [] : [{ label: "Different from the console one", ok: value !== "" && value !== other }]),
  ];
  return (
    <ul className="setup-hints">
      {rules.map((r) => (
        <li key={r.label} data-ok={r.ok}>
          <span aria-hidden="true"><Check size={10} strokeWidth={4} /></span>
          {r.label}<span className="sr-only">{r.ok ? ": yes" : ": not yet"}</span>
        </li>
      ))}
    </ul>
  );
}

/** One real input under six drawn boxes, so pasting and phone keyboards work normally. */
export function CodeBoxes({ value, onChange, disabled, invalid }: {
  value: string; onChange: (code: string) => void; disabled: boolean; invalid: boolean;
}) {
  return (
    <label className="setup-code" data-invalid={invalid}>
      <span>6-digit code</span>
      <span className="setup-code-wrap">
        <input
          value={value}
          onChange={(e) => onChange(e.target.value.replace(/\D/g, "").slice(0, CODE_LENGTH))}
          inputMode="numeric"
          autoComplete="one-time-code"
          disabled={disabled}
          aria-invalid={invalid || undefined}
        />
        <span className="setup-code-boxes" aria-hidden="true">
          {Array.from({ length: CODE_LENGTH }, (_, i) => (
            <span key={i} data-filled={i < value.length} data-now={i === value.length}>{value[i] ?? ""}</span>
          ))}
        </span>
      </span>
    </label>
  );
}

function initials(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  return [words[0], words.length > 1 ? words[words.length - 1] : ""].map((w) => (w ? [...w][0] : "")).join("").toUpperCase();
}

const BRANCHES = [
  { from: 1, d: "M160 330 C158 290 164 262 160 214" },
  { from: 2, d: "M160 250 C150 222 118 214 92 190" },
  { from: 2, d: "M160 236 C172 208 204 202 230 176" },
  { from: 3, d: "M160 216 C158 180 162 156 160 118" },
  { from: 4, d: "M92 190 C76 176 66 160 62 138" },
  { from: 4, d: "M230 176 C246 162 256 146 258 124" },
  { from: 5, d: "M92 190 C98 164 104 140 102 104" },
  { from: 5, d: "M230 176 C222 150 216 122 218 88" },
  { from: 5, d: "M160 118 C152 92 146 72 148 44" },
];
const LEAVES = [
  { from: 2, x: 92, y: 190, r: 8 }, { from: 2, x: 230, y: 176, r: 8 },
  { from: 4, x: 62, y: 134, r: 11 }, { from: 4, x: 258, y: 120, r: 11 },
  { from: 5, x: 102, y: 98, r: 9 }, { from: 5, x: 218, y: 82, r: 9 }, { from: 5, x: 148, y: 40, r: 9 },
];

/** The family's tree: it grows one stage as each step is finished. */
export function GrowingTree({ stage, family, person }: { stage: number; family: string; person: string }) {
  const mine = initials(person);
  return (
    <div className="setup-tree" data-full={stage >= STEPS.length}>
      <svg viewBox="0 0 320 350" aria-hidden="true">
        <ellipse className="setup-ground" cx="160" cy="332" rx="92" ry="7" />
        <circle className="setup-seed" cx="160" cy="330" r="6" />
        {BRANCHES.map((b) => <path key={b.d} d={b.d} pathLength={1} data-on={stage >= b.from} />)}
        {LEAVES.map((l, i) => (
          <circle key={`${l.x}-${l.y}`} className="setup-leaf" cx={l.x} cy={l.y} r={l.r} data-on={stage >= l.from} style={{ "--i": i } as CSSProperties} />
        ))}
        <g className="setup-me" data-on={mine !== "" && stage >= 2}>
          <circle cx="160" cy="112" r="24" />
          <text x="160" y="119" textAnchor="middle">{mine}</text>
        </g>
      </svg>
      <p className="setup-family" data-on={family.trim() !== ""}>{family.trim() || "Your family"}</p>
    </div>
  );
}
