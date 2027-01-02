import { DEPARTMENT_ROUTES } from "../components/shell/navigation.ts";
import { INVESTMENT_PAGE, recordPage } from "./recordPages.ts";

export type NoticeTarget = {
  id?: string; department?: string; source_object_type?: string; source_object_id?: string; restricted?: boolean;
  /** The record that opens for something with no page of its own: a repair's property, a contribution's fund. */
  opens?: { type: string; id: string } | null;
};

const CC = "/command-centre";
/** Kinds with a page of their own in the console, whatever department sent them. D01 sends notices about many things, so
 *  its own page is never where one goes by default (a briefing opened the approvals area). */
const BY_SOURCE: Record<string, string> = {
  LifeStatusReport: `${CC}/members?section=review`,
  AssistantBriefing: `${CC}/ask?view=briefing`, AssistantReminder: `${CC}/ask?view=briefing`,
  ApprovalDelegation: `${CC}/approvals`, PlaceRequest: `${CC}/approvals`, Handover: `${CC}/approvals`, PlaceSuccessor: `${CC}/approvals`, DecisionChainHead: `${CC}/approvals`, WorkflowInstance: `${CC}/approvals`,
  AdminEditDispute: `${CC}/activity?tab=disputes`, DecisionDispute: `${CC}/activity?tab=disputes`, FullLogRequest: `${CC}/activity?tab=full-log`, RegisteredDevice: `${CC}/security`, UserAccount: `${CC}/security`,
  AuthSession: `${CC}/security`, AppUpdate: `${CC}/operations`, HostingPlan: `${CC}/operations`,
  Dashboard: `${CC}/boards`, CircleRequest: `${CC}/circle`, Incident: `${CC}/welfare?section=emergencies`,
  GovernanceBody: `${CC}/governance?section=bodies`, Office: `${CC}/governance?section=offices`,
};
/** Kinds that open the record itself, on a page that holds more than one kind. The id goes on the end. */
const OPENS: Record<string, string> = {
  Task: `${CC}/tasks?id=`, Project: `${CC}/tasks?section=projects&project=`, ApprovalRequest: `${CC}/approvals?id=`,
  PrivateAccessRequest: `${CC}/private-access?id=`, Conversation: `${CC}/messages?id=`, SocialRelationship: `${CC}/relationships?id=`,
  WelfareCase: `${CC}/welfare?section=cases&id=`, Meeting: `${CC}/governance?section=meetings&id=`, Election: `${CC}/governance?section=elections&id=`,
  Proposal: `${CC}/governance?section=decisions&id=`, FamilyDebt: `${CC}/finance?view=debt&debt=`,
  Investment: INVESTMENT_PAGE,
};
const opens = (type: string, id?: string): string | null =>
  !id ? null : OPENS[type] ? `${OPENS[type]}${encodeURIComponent(id)}` : recordPage(type, id);

/** Where a notice leads: what it's about, else its area. Undefined: nowhere. */
export function hrefOfNotice(n: NoticeTarget): string | undefined {
  if (n.restricted) return undefined;
  const type = n.source_object_type || "";
  if (type === "AssistantJob") return `${CC}/ask?job=${encodeURIComponent(n.source_object_id || "")}`;
  if (BY_SOURCE[type]) return type === "AssistantBriefing" ? `${BY_SOURCE[type]}&briefing=${encodeURIComponent(n.source_object_id || "")}` : BY_SOURCE[type];
  const page = opens(type, n.source_object_id) || (n.opens ? opens(n.opens.type, n.opens.id) : null);
  return page || (n.department && n.department !== "D01" ? DEPARTMENT_ROUTES[n.department] : undefined);
}
