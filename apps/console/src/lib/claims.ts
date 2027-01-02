/** What the console says about an expense claim: it never approves one, so it names who can. */

type Named = { name: string | null };

/** The line above the claims. Only someone who can approve is told about their own. */
export function claimsNote(canApprove: boolean, approvers: Named[]): string {
  if (canApprove) return "You can't review your own claims. Approving books what's owed and any keeper of the fund then releases the money.";
  return approvers.length ? "The console doesn't approve claims." : "The console doesn't approve claims, and this fund has no approver yet. Add one under Access & settings.";
}

/** Who a claim is waiting for, never the person who made it. Empty once it's decided, or when no approver is set. */
export function claimWaitingFor(claim: { status: string; claimant: string; claimant_name?: string }, approvers: Named[]): string {
  if (claim.status !== "submitted" && claim.status !== "disputed") return "";
  const names = approvers.map((a) => a.name).filter((n): n is string => !!n);
  const others = names.filter((n) => n !== (claim.claimant_name || claim.claimant));
  if (others.length) return `Waiting for ${others.join(" or ")}`;
  return names.length ? "Needs another approver" : "";
}
