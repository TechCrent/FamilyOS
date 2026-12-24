/** Circle management: an adult member's own Circle people, invites and removals. */

export type CirclePerson = {
  account_id: string;
  name: string;
  types: string[];
  shares: number;
  last_active: string | null;
  removal_waiting: boolean;
};

export type CircleInvite = {
  id: string;
  kind: "invite" | "removal";
  status: "waiting" | "approved" | "refused" | "withdrawn";
  name: string;
  created_at: string;
  decided_at: string | null;
  expired: boolean;
  opened: boolean;
};

export type MyCircle = {
  people: CirclePerson[];
  invites: CircleInvite[];
  types: { id: string; name: string }[];
};

export type CircleShare = {
  kind: "business" | "fund";
  id: string;
  name: string;
  access: string;
  purpose: string;
  until: string | null;
  since: string;
};

export type CirclePersonDetail = {
  account_id: string;
  name: string;
  types: string[];
  last_active: string | null;
  shared: CircleShare[];
  activity: { summary: string; at: string }[];
  messages: boolean;
  removal_waiting: boolean;
};

/** What an invite's status reads as, for the member who made it. */
export function inviteStatus(invite: CircleInvite): string {
  if (invite.status === "waiting") {
    if (invite.expired) return "Expired";
    return invite.opened ? "Waiting for approval" : "Not scanned yet";
  }
  if (invite.status === "approved") return "Approved";
  if (invite.status === "refused") return "Refused";
  return "Withdrawn";
}
