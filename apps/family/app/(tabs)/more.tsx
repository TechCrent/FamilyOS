import { router } from "expo-router";
import { Gavel, Handshake, AppWindow, BarChart3, BookOpen, Bot, LayoutDashboard, ListChecks, Briefcase, Building2, Calendar, CircleUser, Contact, Eye, FileText, GraduationCap, HandHeart, House, Lock, ScrollText, Search, Stamp, Users } from "lucide-react-native";
import { ShieldCheck, UserRoundPlus } from "lucide-react-native";
import { Children, type ReactNode } from "react";
import { Text, useWindowDimensions, View } from "react-native";
import { ON_WEB } from "@/lib/onWeb";
import { greenText, RADIUS, Screen, SectionHead, type Icon } from "@/design/ui";
import { FONT } from "@/design/fonts";
import { Appear, Tap } from "@/design/Motion";
import { useTheme } from "@/design/theme";
import { TourTarget } from "@/design/Tour";
import { useApi } from "@/lib/useApi";
import { OFFICER_CODES } from "@/lib/officer";

/** Two to a line; one to a line when the phone's text is very large. */
function Tiles({ children }: { children: ReactNode }) {
  const single = useWindowDimensions().fontScale >= 1.5;
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", marginHorizontal: -5, rowGap: 10 }}>
      {Children.toArray(children).map((tile, i) => (
        <Appear key={i} index={i} style={{ width: single ? "100%" : "50%", paddingHorizontal: 5 }}>{tile}</Appear>
      ))}
    </View>
  );
}

/** One place to go. What it holds is read out, not shown. */
function Tile({ icon: I, title, meta, onPress, tour }: { icon: Icon; title: string; meta: string; onPress: () => void; tour?: string }) {
  const { colors } = useTheme();
  const tile = (
    <Tap accessibilityRole="button" accessibilityLabel={title} accessibilityHint={meta} onPress={onPress}
      style={{ minHeight: 80, borderRadius: RADIUS, padding: 14, justifyContent: "space-between", gap: 10, backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.bg === "#090909" ? colors.surface : colors.border }}>
      <I size={20} color={greenText(colors)} strokeWidth={1.75} />
      <Text style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 15 }}>{title}</Text>
    </Tap>
  );
  return tour ? <TourTarget id={tour} press={onPress}>{tile}</TourTarget> : tile;
}

/** Everything that isn't a tab. Later phases add their departments here. */
export default function MoreScreen() {
  // The officer area shows only to people given an officer role.
  const me = useApi<{ permissions: string[]; adult?: boolean }>("/authz/me/");
  const officer = (me.data?.permissions || []).some((c) => OFFICER_CODES.includes(c));
  const adult = Boolean(me.data?.adult);
  return (
    <Screen title="More">
      <SectionHead title="Today" />
      <Tiles>
        <Tile tour="more.ai" icon={Bot} title="FamilyAI" meta="Ask, briefings, reminders and memory" onPress={() => router.push("/ai")} />
        <Tile tour="more.search" icon={Search} title="Search" meta="Everything you can see, in one place" onPress={() => router.push("/search")} />
        <Tile tour="more.calendar" icon={Calendar} title="Calendar" meta="Your month, events and replies" onPress={() => router.push("/calendar")} />
        <Tile tour="more.approvals" icon={Stamp} title="Approvals" meta="Requests waiting for your decision" onPress={() => router.push("/approvals")} />
        <Tile tour="more.private-access" icon={Eye} title="Private access" meta="Consent requests, family votes and access you granted" onPress={() => router.push("/private-access")} />
        <Tile tour="more.family-log" icon={ScrollText} title="Family log" meta="What was done, admin changes you can dispute, and the full log" onPress={() => router.push("/family-log")} />
      </Tiles>
      <SectionHead title="People" />
      <Tiles>
        <Tile tour="more.family" icon={Users} title="Family" meta="Everyone in the family, and adding a person" onPress={() => router.push("/family")} />
        <Tile tour="more.contacts" icon={Contact} title="Contacts" meta="Who to call, text or email" onPress={() => router.push("/contacts")} />
        <Tile tour="more.relationships" icon={Handshake} title="Relationships" meta="People and organisations the family knows, and what is next" onPress={() => router.push("/relationships")} />
        <Tile tour="more.history" icon={BookOpen} title="Family history" meta="Stories and the archive of pictures and papers" onPress={() => router.push("/history")} />
        <Tile tour="more.governance" icon={Gavel} title="Meetings and votes" meta="Meetings, elections, offices and the family's rules" onPress={() => router.push("/governance")} />
        {adult ? <Tile tour="more.circle" icon={UserRoundPlus} title="Circle" meta="People you brought into the Circle, and inviting someone" onPress={() => router.push("/circle")} /> : null}
      </Tiles>
      <SectionHead title="Holdings" />
      <Tiles>
        <Tile tour="more.property" icon={Building2} title="Property" meta="Land and houses, upkeep and tenancies" onPress={() => router.push("/properties")} />
        <Tile tour="more.business" icon={Briefcase} title="Business" meta="The family's businesses and your work in them" onPress={() => router.push("/businesses")} />
        <Tile tour="more.deals" icon={Handshake} title="Deals" meta="One-off deals with partners, and money in someone else's business" onPress={() => router.push("/deals")} />
        <Tile tour="more.documents" icon={FileText} title="Documents" meta="Find, open and add documents" onPress={() => router.push("/documents")} />
      </Tiles>
      <SectionHead title="Care" />
      <Tiles>
        <Tile tour="more.households" icon={House} title="Households" meta="Chores, shopping, meals, repairs and visitors at home" onPress={() => router.push("/households")} />
        <Tile tour="more.education" icon={GraduationCap} title="Education" meta="Schools, courses, qualifications and goals" onPress={() => router.push("/education")} />
        <Tile tour="more.reports" icon={BarChart3} title="Reports" meta="Your own figures, monthly summaries and records to tidy" onPress={() => router.push("/reports")} />
        <Tile tour="more.services" icon={AppWindow} title="Services" meta="Apps, providers and subscriptions the family uses" onPress={() => router.push("/services")} />
        <Tile tour="more.boards" icon={LayoutDashboard} title="Boards" meta="Boards shared with you, with figures from what you can see" onPress={() => router.push("/boards")} />
        <Tile tour="more.workflows" icon={ListChecks} title="Workflows" meta="Step-by-step checklists: a new household, a family event, school fees, repairs" onPress={() => router.push("/workflows")} />
        <Tile tour="more.welfare" icon={HandHeart} title="Welfare" meta="Report an emergency, ask for support, your emergency contacts" onPress={() => router.push("/welfare")} />
        {officer ? <Tile tour="more.officer" icon={ShieldCheck} title="Officer" meta="Cases, emergencies and responsibilities for your roles" onPress={() => router.push("/officer")} /> : null}
      </Tiles>
      <SectionHead title="Personal" />
      <Tiles>
        {ON_WEB ? null : <Tile tour="more.vault" icon={Lock} title="Vault" meta="Passwords and secrets, encrypted on this phone" onPress={() => router.push("/vault")} />}
        <Tile tour="more.me" icon={CircleUser} title="Me" meta="Appearance, your devices and signing out" onPress={() => router.push("/me")} />
      </Tiles>
    </Screen>
  );
}
