/** What one approver decided about money, and a dispute over it. The server says who may dispute (`can`) and enforces it.
 *  The same file is in apps/family/lib and apps/console/src/lib; a test keeps them the same. */
export type DisputeNow = {
  id: string; status: string; status_label: string; by: string | null; reason: string; answer: string; closed_at?: string | null; can_withdraw: boolean;
};
export type DecisionDispute = { can: boolean; verdict: string | null; by: string | null; reason: string; current: DisputeNow | null };

const DAYS_SHOWN = 30;

/** "Rejected by Ama: Too much". Null when nobody has decided. */
export function decisionLine(d?: DecisionDispute | null): string | null {
  if (!d?.verdict || !d.by) return null;
  return `${d.verdict === "rejected" ? "Rejected" : "Approved"} by ${d.by}${d.reason ? `: ${d.reason}` : ""}`;
}

/** Where a dispute stands, in one line. */
export function disputeLine(d?: DecisionDispute | null): string | null {
  const now = d?.current;
  if (!now) return null;
  const who = `Disputed${now.by ? ` by ${now.by}` : ""}`;
  if (now.status === "open") return `${who}, waiting for the console`;
  if (now.status === "vote") return `${who}, the family is voting`;
  const answer = now.answer ? `: ${now.answer}` : "";
  return now.status === "changed" ? `Changed after a dispute${answer}` : `${who}, and kept${answer}`;
}

/** Everything to say about it. A changed decision carries the answer as its reason already, so it's said once. */
export function outcome(d?: DecisionDispute | null): string[] {
  const dispute = disputeLine(d);
  return [d?.current?.status === "changed" ? null : decisionLine(d), dispute].filter((x): x is string => Boolean(x));
}

/** The label while a dispute is open, in place of the decision it's about. Null when none is. */
export function openLabel(d?: DecisionDispute | null): { label: string; tone: "warning" | "info" } | null {
  if (d?.current?.status === "open") return { label: "Disputed", tone: "warning" };
  return d?.current?.status === "vote" ? { label: "Family voting", tone: "info" } : null;
}

/** Still worth a place on the Waiting page: it can be disputed, or a dispute is open or was answered lately. */
export function decidedLately(d?: DecisionDispute | null, now = Date.now()): boolean {
  if (!d) return false;
  if (d.can) return true;
  if (!d.current) return false;
  return !d.current.closed_at || now - Date.parse(d.current.closed_at) < DAYS_SHOWN * 86_400_000;
}
