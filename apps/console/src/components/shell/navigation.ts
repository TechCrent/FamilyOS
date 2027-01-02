import type { LucideIcon } from "lucide-react";
import {
  Activity,
  BarChart3,
  Bell,
  BookOpen,
  Briefcase,
  DoorOpen,
  Eye,
  Gavel,
  HandHeart,
  Stamp,
  Building2,
  Calendar,
  Contact,
  FileText,
  GraduationCap,
  Handshake,
  HeartHandshake,
  House,
  Landmark,
  ListTodo,
  MessageSquare,
  Search,
  KeyRound,
  BadgeCheck,
  Shield,
  Users,
  Wrench,
  Sparkles,
  Bot,
  CircleDot,
  Contact2,
  Share2,
  Tags,
  Inbox,
  Compass,
} from "lucide-react";

export type NavItem = {
  href: string;
  label: string;
  icon: LucideIcon;
  group: "Today" | "People" | "Holdings" | "Care" | "Authority" | "Oversight" | "Insight" | "System" | "Wider family" | "Access";
  operatorOnly?: boolean;
  holderOnly?: boolean;
};

export const NAV_GROUPS = [
  "Today",
  "People",
  "Holdings",
  "Care",
  "Authority",
  "Oversight",
  "Insight",
  "System",
] as const;

export const NAV_ITEMS: NavItem[] = [
  { href: "/command-centre", label: "Home", icon: House, group: "Today" },
  { href: "/command-centre/approvals", label: "Approvals", icon: Stamp, group: "Today" },
  { href: "/command-centre/tasks", label: "Tasks", icon: ListTodo, group: "Today" },
  { href: "/command-centre/calendar", label: "Calendar", icon: Calendar, group: "Today" },
  { href: "/command-centre/messages", label: "Messages", icon: MessageSquare, group: "Today" },
  { href: "/command-centre/ask", label: "Ask FamilyAI", icon: Sparkles, group: "Today" },
  { href: "/command-centre/members", label: "Family", icon: Users, group: "People" },
  { href: "/command-centre/relationships", label: "Relationships", icon: HeartHandshake, group: "People" },
  { href: "/command-centre/contacts", label: "Contacts", icon: Contact, group: "People" },
  { href: "/command-centre/property", label: "Property", icon: Building2, group: "Holdings" },
  { href: "/command-centre/business", label: "Business", icon: Briefcase, group: "Holdings" },
  { href: "/command-centre/deals", label: "Deals", icon: Handshake, group: "Holdings" },
  { href: "/command-centre/finance", label: "Finance", icon: Landmark, group: "Holdings" },
  { href: "/command-centre/documents", label: "Documents", icon: FileText, group: "Holdings" },
  { href: "/command-centre/directory", label: "Services", icon: BookOpen, group: "Holdings" },
  { href: "/command-centre/households", label: "Households", icon: DoorOpen, group: "Care" },
  { href: "/command-centre/welfare", label: "Welfare", icon: HandHeart, group: "Care" },
  { href: "/command-centre/education", label: "Education", icon: GraduationCap, group: "Care" },
  { href: "/command-centre/governance", label: "Governance", icon: Gavel, group: "Authority" },
  { href: "/command-centre/security", label: "Security", icon: Shield, group: "Oversight" },
  { href: "/command-centre/roles", label: "Roles", icon: BadgeCheck, group: "Oversight", holderOnly: true },
  { href: "/command-centre/private-access", label: "Private access", icon: Eye, group: "Oversight" },
  { href: "/command-centre/activity", label: "Activity", icon: Activity, group: "Insight" },
  { href: "/command-centre/analytics", label: "Analytics", icon: BarChart3, group: "Insight" },
  { href: "/command-centre/operations", label: "Operations", icon: Wrench, group: "System", operatorOnly: true },
  { href: "/command-centre/console", label: "Console", icon: KeyRound, group: "System", holderOnly: true },
  { href: "/command-centre/assistant", label: "Assistant", icon: Bot, group: "System", holderOnly: true },
  { href: "/command-centre/tutorial", label: "Tutorial", icon: Compass, group: "System" },
];

/**
 * Circle mode: the wider family who use Family Circle, managed
 * apart from the family. Everything lives under /command-centre/circle, so a link opens in the right mode.
 */
export const CIRCLE_HOME = "/command-centre/circle";
export const CIRCLE_GROUPS = ["Wider family", "Access"] as const;
export const CIRCLE_ITEMS: NavItem[] = [
  { href: CIRCLE_HOME, label: "Circle home", icon: CircleDot, group: "Wider family" },
  { href: `${CIRCLE_HOME}/people`, label: "Directory", icon: Contact2, group: "Wider family" },
  { href: `${CIRCLE_HOME}/requests`, label: "Requests", icon: Inbox, group: "Wider family" },
  { href: `${CIRCLE_HOME}/types`, label: "Member types", icon: Tags, group: "Wider family" },
  { href: `${CIRCLE_HOME}/shared`, label: "Shared with the circle", icon: Share2, group: "Access" },
  { href: `${CIRCLE_HOME}/permissions`, label: "Permissions", icon: KeyRound, group: "Access" },
  { href: `${CIRCLE_HOME}/security`, label: "Security", icon: Shield, group: "Access" },
];

export function isCirclePath(pathname: string): boolean {
  return pathname === CIRCLE_HOME || pathname.startsWith(`${CIRCLE_HOME}/`);
}

export const SHELL_LINKS = [
  { href: "/command-centre/search", label: "Search", icon: Search },
  { href: "/command-centre/notifications", label: "Notifications", icon: Bell },
];

/** Existing department codes to existing routes. Unknown codes are not given a record URL. */
export const DEPARTMENT_ROUTES: Record<string, string> = {
  D01: "/command-centre",
  D02: "/command-centre/members",
  D03: "/command-centre/relationships",
  D04: "/command-centre/contacts",
  D05: "/command-centre/property",
  D06: "/command-centre/business",
  D07: "/command-centre/finance",
  D08: "/command-centre/calendar",
  D09: "/command-centre/tasks",
  D10: "/command-centre/messages",
  D11: "/command-centre/documents",
  D12: "/command-centre/vault",
  D13: "/command-centre/security",
  D14: "/command-centre/governance",
  D15: "/command-centre/welfare",
  D16: "/command-centre/education",
  D17: "/command-centre/households",
  D18: "/command-centre/directory",
  D19: "/command-centre/analytics",
  D20: "/command-centre/operations",
};

export const DEPARTMENT_LABELS: Record<string, string> = {
  D01: "Approvals",
  D02: "Family",
  D03: "Relationships",
  D04: "Contacts",
  D05: "Property",
  D06: "Business",
  D07: "Finance",
  D08: "Calendar",
  D09: "Tasks",
  D10: "Messages",
  D11: "Documents",
  D12: "Vault",
  D13: "Security",
  D14: "Governance",
  D15: "Welfare",
  D16: "Education",
  D17: "Households",
  D18: "Services",
  D19: "Analytics",
  D20: "Operations",
};

export const NAV_COMMANDS: Record<string, string> = {
  "d02.open_members": "/command-centre/members",
  "d01.open_approvals": "/command-centre/approvals",
};

export function isNavActive(pathname: string, href: string): boolean {
  if (href === "/command-centre" || href === CIRCLE_HOME) return pathname === href;
  return pathname === href || pathname.startsWith(`${href}/`);
}
