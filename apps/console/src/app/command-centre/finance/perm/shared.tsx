import type { ReactNode } from "react";
import type { Who } from "../lib";
import type { Person } from "./types";

/** "Ama, Kofi and 2 more": short enough for a card. */
export function nameList(list: (Who | Person)[], max = 2): ReactNode {
  const names = list.map((p) => p.name || "Someone");
  if (!names.length) return <span className="muted">Nobody</span>;
  if (names.length <= max) return names.join(", ");
  return `${names.slice(0, max).join(", ")} and ${names.length - max} more`;
}

export function firstName(name: string | null | undefined): string {
  return (name || "Someone").split(" ")[0];
}
