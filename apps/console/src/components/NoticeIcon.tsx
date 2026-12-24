import { BellRing, Bot, CircleArrowUp, Megaphone, ShieldCheck, Sunrise, type LucideIcon } from "lucide-react";

/** A notice's own picture, as in the family app: the briefing, a reminder, an answer, the family office. */
const LOOKS: Record<string, LucideIcon> = {
  briefing: Sunrise, reminder: BellRing, answer: Bot, office: Megaphone, update: CircleArrowUp, two_step: ShieldCheck,
};

export function NoticeIcon({ look }: { look?: string }) {
  const Icon = look ? LOOKS[look] : undefined;
  return Icon ? <Icon size={14} aria-hidden style={{ color: "var(--accent-text)", verticalAlign: "-2px", marginRight: 6 }} /> : null;
}

/** Who a notice is from, where its department's name would mislead: a briefing isn't from Approvals. */
const FROM: Record<string, string> = { briefing: "FamilyAI", reminder: "FamilyAI", answer: "FamilyAI", office: "Family office", update: "Updates" };
export const noticeFrom = (look?: string): string | undefined => (look ? FROM[look] : undefined);
