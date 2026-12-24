import { DEPARTMENT_ROUTES } from "../components/shell/navigation.ts";
import { recordPage } from "./recordPages.ts";

export type NoticeTarget = {
  id?: string; department?: string; source_object_type?: string; source_object_id?: string; restricted?: boolean;
  /** The record that opens for something with no page of its own: a repair's property, a contribution's fund. */
  opens?: { type: string; id: string } | null;
};

const CC = "/command-centre";
/** Kinds with a page of their own in the console, whatever department sent them. D01 sends notices about many things, so
 *  its own page is never where one goes by default (a briefing opened the approvals area). */
const BY_SOURCE: Record<string, string> = {
  AssistantBriefing: `${CC}/ask?view=briefing`, AssistantReminder: `${CC}/ask?view=briefing`, ApprovalRequest: `${CC}/approvals`,
  ApprovalDelegation: `${CC}/approvals`, DecisionChainHead: `${CC}/approvals`, PrivateAccessRequest: `${CC}/private-access`,
  AdminEditDispute: `${CC}/activity`, FullLogRequest: `${CC}/activity`, RegisteredDevice: `${CC}/security`, UserAccount: `${CC}/security`,
  AuthSession: `${CC}/security`, AppUpdate: `${CC}/operations`,
};

/** Where a notice leads: what it's about, else its area. Undefined: nowhere. */
export function hrefOfNotice(n: NoticeTarget): string | undefined {
  if (n.restricted) return undefined;
  const type = n.source_object_type || "";
  if (type === "AssistantJob") return `${CC}/ask?job=${encodeURIComponent(n.source_object_id || "")}`;
  if (BY_SOURCE[type]) return type === "AssistantBriefing" ? `${BY_SOURCE[type]}&briefing=${encodeURIComponent(n.source_object_id || "")}` : BY_SOURCE[type];
  const page = (n.source_object_id ? recordPage(type, n.source_object_id) : null) || (n.opens ? recordPage(n.opens.type, n.opens.id) : null);
  return page || (n.department && n.department !== "D01" ? DEPARTMENT_ROUTES[n.department] : undefined);
}
