import { formatRelative } from "@/lib/format";

export type Vote = { status: string; deadline_at: string | null; voters: number; approvals: number; rejections: number; not_voted: number } | null;

/** How a family vote stands, for the console, which never votes. */
export function VoteLine({ vote }: { vote: Vote }) {
  if (!vote) return null;
  return (
    <span className="muted small">
      Family vote: {vote.approvals} for, {vote.rejections} against, {vote.not_voted} yet to vote of {vote.voters}
      {vote.deadline_at && vote.status === "in_review" ? ` · closes ${formatRelative(vote.deadline_at)}` : ""}
      {vote.status === "in_review" ? <><br />You run the console, so you don&apos;t vote on this one.</> : null}
    </span>
  );
}
