import { Linking } from "react-native";

/**
 * "Take me to" and record links open the family app at that screen (FamilyAI stage 3): FamilyAI shows no
 * records of its own, and the family app checks access again when it opens them.
 */
const FAMILY_SCHEME = "familyos://";

const RECORD_ROUTES: Record<string, string> = {
  ApprovalRequest: "approval/", FinancialEntity: "book/", Business: "business/", WelfareCase: "case/",
  ContactRecord: "contact/", Document: "document/", Event: "event/", Household: "household/",
  Investment: "investment/", Person: "person/", Property: "property/", Task: "task/", Conversation: "conversation/",
};

const AREA_ROUTES: Record<string, string> = {
  home: "home", documents: "documents", calendar: "calendar", tasks: "tasks", finance: "finance",
  contacts: "contacts", households: "households", education: "education", properties: "properties",
  messages: "messages", workflows: "workflows", approvals: "approvals", family: "family",
  businesses: "businesses", assistant: "assistant-settings", welfare: "welfare", vault: "vault", investments: "finance",
  notifications: "notifications", directory: "more", governance: "more", analytics: "more",
};

export function familyUrl(target: { record?: { type: string; id: string }; area?: string; draft?: string }): string | null {
  if (target.record) {
    const base = RECORD_ROUTES[target.record.type];
    if (!base) return null;
    const draft = target.draft ? `?draft=${encodeURIComponent(target.draft)}` : "";
    return `${FAMILY_SCHEME}${base}${encodeURIComponent(target.record.id)}${draft}`;
  }
  const area = target.area ? AREA_ROUTES[target.area] : undefined;
  return area ? `${FAMILY_SCHEME}${area}` : null;
}

export async function openInFamilyApp(target: Parameters<typeof familyUrl>[0]): Promise<boolean> {
  const url = familyUrl(target);
  if (!url) return false;
  try {
    await Linking.openURL(url);
    return true;
  } catch {
    return false;
  }
}
