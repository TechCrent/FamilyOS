/**
 * What the tutorial says, one entry per area of the console. The areas themselves (and who may open them)
 * come from the console's navigation (components/shell/navigation.ts); this file only holds the words and the
 * parts to light up. Captions are one short line (15 words at most). A part that isn't on the screen is
 * skipped by the engine, so a step for something only some people have is safe.
 */
import type { TourStep } from "./engine";

export const TUTORIAL_ROUTE = "/command-centre/tutorial";

type AreaSteps = { label: string; summary: string; steps?: TourStep[] };

const FINANCE = "/command-centre/finance";

export const AREA_TOURS: Record<string, AreaSteps> = {
  "/command-centre": { label: "Home", summary: "Your day at a glance." },
  "/command-centre/approvals": { label: "Approvals", summary: "Requests waiting for your decision." },
  "/command-centre/tasks": { label: "Tasks", summary: "Jobs for the family: who does what, and by when." },
  "/command-centre/calendar": { label: "Calendar", summary: "Family events and dates in one place." },
  "/command-centre/messages": { label: "Messages", summary: "Family conversations and groups." },
  "/command-centre/ask": { label: "Ask FamilyAI", summary: "Ask about your family's records, or have something done." },
  "/command-centre/members": { label: "Family", summary: "Everyone in the family, and the family tree." },
  "/command-centre/relationships": { label: "Relationships", summary: "How people in the family are related." },
  "/command-centre/contacts": { label: "Contacts", summary: "Outside people and organisations the family deals with." },
  "/command-centre/property": { label: "Property", summary: "Land, houses and other property the family owns." },
  "/command-centre/business": { label: "Business", summary: "The family's businesses and who is involved." },
  "/command-centre/deals": { label: "Deals", summary: "The family's one-off deals, their partners and their money." },
  [FINANCE]: {
    label: "Finance",
    summary: "Funds, accounts, investments and who may do what with money.",
    steps: [{ target: '[data-tour="finance-permissions"]', text: "Who may view and approve money matters is set here.", wait: 900 }],
  },
  "/command-centre/documents": { label: "Documents", summary: "Important documents, stored and organised." },
  "/command-centre/directory": { label: "Services", summary: "Service providers the family uses." },
  "/command-centre/households": { label: "Households", summary: "The homes people live in, and who lives there." },
  "/command-centre/welfare": { label: "Welfare", summary: "Care and support for family members who need it." },
  "/command-centre/education": { label: "Education", summary: "Schooling records for family members." },
  "/command-centre/governance": { label: "Governance", summary: "Family decisions and votes." },
  "/command-centre/security": { label: "Security", summary: "Sign-in, devices and protection for your account." },
  "/command-centre/roles": { label: "Roles", summary: "Who holds which role in the family." },
  "/command-centre/private-access": { label: "Private access", summary: "Ask a member for consent to see something private." },
  "/command-centre/activity": { label: "Activity", summary: "A record of what has happened across the family." },
  "/command-centre/analytics": { label: "Analytics", summary: "Charts and figures about the family." },
  "/command-centre/operations": {
    label: "Operations",
    summary: "How the system is running, and the emergency shutdown.",
    steps: [{ target: ".shutdown-zone", text: "The emergency shutdown is kept apart down here.", wait: 900 }],
  },
  "/command-centre/console": { label: "Console", summary: "Settings for the console itself." },
  "/command-centre/assistant": { label: "Assistant", summary: "Settings for FamilyAI, the family's assistant." },
  [TUTORIAL_ROUTE]: { label: "Tutorial", summary: "Come back here to replay any part of this tour." },
  "/command-centre/circle": { label: "Circle home", summary: "The wider family who use Family Circle." },
  "/command-centre/circle/people": { label: "Directory", summary: "Everyone in Family Circle." },
  "/command-centre/circle/requests": { label: "Requests", summary: "Requests from Circle people waiting for you." },
  "/command-centre/circle/types": { label: "Member types", summary: "The kinds of Circle member." },
  "/command-centre/circle/shared": { label: "Shared with the circle", summary: "What is shared with the Circle." },
  "/command-centre/circle/permissions": { label: "Permissions", summary: "What each kind of Circle person may open." },
  "/command-centre/circle/security": { label: "Security", summary: "Circle sign-in and devices." },
};

/** The first stop of a full tour: how to get around. Lights the left menu, or the menu button on a phone. */
export const MENU_STEP: TourStep = {
  target: ".phone-bar .phone-menu, .sidebar-nav",
  text: "Everything in the console opens from this menu.",
};

/** The steps for one area: where it sits in the menu, what it is, then the parts most pages share. */
export function stepsForArea(href: string): TourStep[] {
  const area = AREA_TOURS[href];
  if (!area) return [];
  const own = (step: TourStep): TourStep => ({ ...step, route: href });
  return [
    { target: `[data-tour="nav:${href}"]`, text: `${area.label} lives here in the menu.`, wait: 250 },
    { target: "main .page-title", text: area.summary },
    ...(area.steps || []),
    { target: 'main [role="tablist"]', text: "Switch between views of this area here.", wait: 900 },
    { target: "main .page-header-action", text: "The main thing to add or start in this area.", wait: 900 },
    { target: "main .page-about-btn", text: "Open this to read what the page covers.", wait: 900 },
  ].map(own);
}

export function stepsForAreas(hrefs: readonly string[]): TourStep[] {
  return hrefs.flatMap((href) => stepsForArea(href));
}
