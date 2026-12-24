import {
  Activity,
  Bot,
  BellRing,
  BookOpen,
  Briefcase,
  Building2,
  Calendar,
  Contact,
  DoorOpen,
  FileText,
  Gavel,
  GraduationCap,
  HandHeart,
  HeartHandshake,
  Landmark,
  ListTodo,
  Lock,
  MessageSquare,
  Shield,
  ShieldCheck,
  Stamp,
  Sunrise,
  Megaphone,
  CircleArrowUp,
  Users,
} from "lucide-react-native";
import type { Icon } from "./ui";

/** Department codes, named and drawn as in the console's navigation (apps/console/src/components/shell/navigation.ts). */
export const DEPARTMENTS: Record<string, { label: string; icon: Icon }> = {
  D01: { label: "Approvals", icon: Stamp },
  D02: { label: "Family", icon: Users },
  D03: { label: "Relationships", icon: HeartHandshake },
  D04: { label: "Contacts", icon: Contact },
  D05: { label: "Property", icon: Building2 },
  D06: { label: "Business", icon: Briefcase },
  D07: { label: "Finance", icon: Landmark },
  D08: { label: "Calendar", icon: Calendar },
  D09: { label: "Tasks", icon: ListTodo },
  D10: { label: "Messages", icon: MessageSquare },
  D11: { label: "Documents", icon: FileText },
  D12: { label: "Vault", icon: Lock },
  D13: { label: "Security", icon: Shield },
  D14: { label: "Governance", icon: Gavel },
  D15: { label: "Welfare", icon: HandHeart },
  D16: { label: "Education", icon: GraduationCap },
  D17: { label: "Households", icon: DoorOpen },
  D18: { label: "Services", icon: BookOpen },
};

export function departmentIcon(code?: string | null): Icon {
  return (code && DEPARTMENTS[code]?.icon) || Activity;
}

/** A notice's own picture (the server's `look`), before its department's. */
const LOOKS: Record<string, Icon> = {
  briefing: Sunrise, reminder: BellRing, answer: Bot, office: Megaphone, update: CircleArrowUp, two_step: ShieldCheck,
};
export const noticeIcon = (look?: string | null, code?: string | null): Icon => (look && LOOKS[look]) || departmentIcon(code);
