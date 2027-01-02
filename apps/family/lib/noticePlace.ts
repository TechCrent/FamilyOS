import { routeFor } from "./recordRoutes.ts";

/** Each department's area in the app, for a notice about something with no page of its own. D01 has none: it sends notices
 *  about many things, and its own say what they are about (a briefing opened Approvals). */
const PLACE: Record<string, string> = {
  D02: "/family", D03: "/relationships", D04: "/contacts", D05: "/properties", D06: "/businesses", D07: "/finance",
  D08: "/calendar", D14: "/governance", D18: "/services", D09: "/tasks", D10: "/messages", D11: "/documents", D12: "/vault", D13: "/me",
  D15: "/welfare", D16: "/education", D17: "/households", D19: "/reports",
};
/** What some kinds open, whatever department sent them. */
const BY_SOURCE: Record<string, string> = {
  ConsoleOffice: "/console-office", AuthSession: "/me", UserAccount: "/me", RegisteredDevice: "/me", SuccessionRelease: "/vault",
  AdminEditDispute: "/family-log", FullLogRequest: "/family-log", LifeStatusReport: "/family",
  FamilyTree: "/family?page=review", FamilyNews: "/family", Dashboard: "/boards", CircleRequest: "/circle", Office: "/governance?part=offices", GovernanceBody: "/governance", Subscription: "/services", DirectoryRequest: "/services",
  ApprovalRequest: "/approvals", PlaceRequest: "/approvals", Handover: "/approvals", PlaceSuccessor: "/approvals", ApprovalDelegation: "/approvals-away",
  AssistantJob: "/assistant", PrivateAccessRequest: "/private-access", MessageReport: "/messages", SocialRelationship: "/relationships",
};

export type Notice = {
  source_object_type?: string | null; source_object_id?: string | null; department?: string | null; metadata?: { conversation?: string } | null;
  /** What it's about can't be seen by this person: it leads nowhere. */
  restricted?: boolean;
  /** Its picture: "briefing", "office", "two_step" and so on; "" is its department's. */
  look?: string;
  /** The record that opens for something with no page of its own: a repair's property, a contribution's fund. */
  opens?: { type: string; id: string } | null;
};

/** Where opening a notice goes: the record itself when it has a screen, else what it belongs to, else its area. Null:
 *  nowhere. From the list or a phone notice. */
export function placeOfNotice(n: Notice): string | null {
  if (n.restricted) return null;
  if (n.look === "two_step") return "/two-step";
  if (n.source_object_type === "AssistantJob" && n.metadata?.conversation) return `/assistant?id=${encodeURIComponent(n.metadata.conversation)}`;
  // A new version of this app, or of FamilyAI on the same phone, which has its own page for it.
  if (n.source_object_type === "AppUpdate") return n.source_object_id === "familyai" ? "familyai://settings/update?check=1" : "/update?check=1";
  const page = (r?: { type?: string | null; id?: string | null } | null) => (r?.type && r.id ? routeFor({ type: r.type, id: r.id }) : null);
  return page({ type: n.source_object_type, id: n.source_object_id }) || page(n.opens)
    // A repair whose property they can't open is their own job (a contractor's).
    || (n.source_object_type === "MaintenanceRequest" && n.source_object_id ? `/property/job/${n.source_object_id}` : null)
    || (n.source_object_type ? BY_SOURCE[n.source_object_type] : undefined) || (n.department ? PLACE[n.department] : undefined) || null;
}
