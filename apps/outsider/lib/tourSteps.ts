/** Family Circle's guides (guides.ts) with each area's icon, for the Tutorial page. */
import { Bell, CircleUser, FolderOpen, MessageSquare } from "lucide-react-native";
import type { Icon } from "@/design/ui";
import { GUIDE_AREAS } from "./guides";
import type { Tour } from "./tour";

const ICONS: Record<string, Icon> = { shared: FolderOpen, messages: MessageSquare, inbox: Bell, me: CircleUser };

export const CIRCLE_TOURS: Tour<Icon>[] = GUIDE_AREAS.map((area) => ({ ...area, icon: ICONS[area.id] || CircleUser }));
