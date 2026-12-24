/** FamilyAI's guides (guides.ts) with each area's icon, for the Tutorial page. */
import { AudioLines, Brain, MessageSquare, Settings, Sparkles } from "lucide-react-native";
import type { Icon } from "@/design/ui";
import { GUIDE_AREAS } from "./guides";
import type { Tour } from "./tour";

const ICONS: Record<string, Icon> = { ask: MessageSquare, voice: AudioLines, use: Sparkles, helping: Brain, settings: Settings };

export const AI_TOURS: Tour<Icon>[] = GUIDE_AREAS.map((area) => ({ ...area, icon: ICONS[area.id] || Settings }));
