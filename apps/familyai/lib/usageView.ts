import type { MyUsage } from "./assistant";

/** What the Settings usage strip shows: two shares and one plain line. Never money. */
export type UsageView = { monthPercent: number; dayPercent: number; line: string; low: boolean };

const clamp = (n: number) => (Number.isFinite(n) ? Math.max(0, Math.min(100, Math.round(n))) : 0);

export function usageView(u: MyUsage): UsageView {
  const monthPercent = clamp(u.month.used_percent);
  const dayPercent = u.day.limit > 0 ? clamp((u.day.used / u.day.limit) * 100) : 0;
  const left = Math.max(0, u.day.limit - u.day.used);
  const line = left === 0 ? "No questions left for now" : `${left} ${left === 1 ? "question" : "questions"} left today`;
  return { monthPercent, dayPercent, line, low: monthPercent >= 90 || left === 0 };
}
