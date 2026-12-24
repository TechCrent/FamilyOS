"use client";

import { useEffect, useState } from "react";
import { Contrast, Monitor, Moon, Sun, type LucideIcon } from "lucide-react";
import {
  applyDocumentTheme,
  readAccountPreference,
  writeAccountPreference,
  type Preference,
} from "@/design/appearance";

const CHOICES: { id: Preference; label: string; icon: LucideIcon }[] = [
  { id: "system", label: "System", icon: Monitor },
  { id: "light", label: "Light", icon: Sun },
  { id: "dark", label: "Dark", icon: Moon },
  { id: "gray", label: "Gray", icon: Contrast },
];

/**
 * Four appearance choices writing the one account-scoped key.
 * Compact shows icons with accessible names and tooltips; full shows icon and word.
 */
export function AppearanceSwitch({ compact = false }: { compact?: boolean }) {
  const [preference, setPreference] = useState<Preference>("system");

  useEffect(() => {
    setPreference(readAccountPreference());
  }, []);

  function choose(next: Preference) {
    setPreference(next);
    try {
      writeAccountPreference(next);
    } catch {
      // Storage can be blocked. The paint still changes for this view.
    }
    applyDocumentTheme(next);
  }

  return (
    <div className={compact ? "appearance-switch compact" : "appearance-switch"} role="group" aria-label="Appearance">
      {CHOICES.map((choice) => {
        const Icon = choice.icon;
        return (
          <button
            key={choice.id}
            type="button"
            aria-pressed={preference === choice.id}
            aria-label={compact ? `${choice.label} appearance` : undefined}
            title={compact ? choice.label : undefined}
            onClick={() => choose(choice.id)}
          >
            <Icon size={14} aria-hidden="true" />
            {compact ? null : choice.label}
          </button>
        );
      })}
    </div>
  );
}
