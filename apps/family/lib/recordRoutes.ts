/** The screen of each kind of record and area: apart from the phone, so it can be tested. */
const RECORD_ROUTES: Record<string, string> = {
  ApprovalRequest: "/approval/", FinancialEntity: "/book/", Business: "/business/", Deal: "/deal/", WelfareCase: "/case/",
  ContactRecord: "/contact/", Document: "/document/", Event: "/event/", Household: "/household/", HomeAsk: "/home-ask/",
  Investment: "/investment/", Person: "/person/", Property: "/property/", Task: "/task/", Conversation: "/conversation/",
  Incident: "/incident/", WorkflowInstance: "/workflow/", ReportDefinition: "/report/",
  AssistantBriefing: "/assistant-briefing?id=", AssistantReminder: "/assistant-proactive?reminder=",
  ArchiveItem: "/archive-item/", FamilyDebt: "/family-debt?id=", PersonDebt: "/debt/", SocialRelationship: "/relationship/",
  Meeting: "/meeting/", Election: "/election/", Instrument: "/rule/",
};

const AREA_ROUTES: Record<string, string> = {
  home: "/home", tasks: "/tasks", messages: "/messages", finance: "/finance", calendar: "/calendar", documents: "/documents",
  properties: "/properties", businesses: "/businesses", households: "/households", family: "/family", contacts: "/contacts",
  education: "/education", welfare: "/welfare", vault: "/vault", approvals: "/approvals", notifications: "/notifications",
  investments: "/finance", history: "/history",
  directory: "/services", services: "/services", relationships: "/relationships", governance: "/governance",
};

export function routeFor(row: { kind?: string; type?: string; id: string }): string | null {
  if (row.kind === "area") return AREA_ROUTES[row.id] || null;
  const base = row.type ? RECORD_ROUTES[row.type] : undefined;
  return base ? `${base}${row.id}` : null;
}
