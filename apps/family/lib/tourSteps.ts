/** The family app's guides (guides.ts) with each area's icon, for the Tutorial page. */
import { AppWindow, BarChart3, BookOpen, Bot, Gavel, Handshake, Building2, Calendar, CircleUser, Contact, FileText, GraduationCap, HandHeart, House, HousePlus, Landmark, ListTodo, Lock, MessageSquare, ShieldCheck, Stamp, UserRoundPlus, Users } from "lucide-react-native";
import type { Icon } from "@/design/ui";
import { GUIDE_AREAS } from "./guides";
import type { Tour } from "./tour";

const ICONS: Record<string, Icon> = {
  home: House, tasks: ListTodo, messages: MessageSquare, finance: Landmark, approvals: Stamp, family: Users, calendar: Calendar,
  documents: FileText, contacts: Contact, circle: UserRoundPlus, property: Building2, deals: Handshake, households: HousePlus, education: GraduationCap,
  welfare: HandHeart, history: BookOpen, governance: Gavel, services: AppWindow, relationships: Handshake, reports: BarChart3, vault: Lock, me: CircleUser, assistant: Bot, officer: ShieldCheck,
};

export const FAMILY_TOURS: Tour<Icon>[] = GUIDE_AREAS.map((area) => ({ ...area, icon: ICONS[area.id] || House }));
