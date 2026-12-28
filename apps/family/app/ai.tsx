import { useCallback } from "react";
import { Text, View } from "react-native";
import { router, useFocusEffect } from "expo-router";
import { BellRing, Bot, Brain, CircleCheck, History, MessageCircleQuestion, Settings2, Sunrise } from "lucide-react-native";
import { AssistantToggle } from "@/design/AssistantToggle";
import { GetFamilyAI } from "@/design/GetFamilyAI";
import { LinkedApps } from "@/design/LinkedApps";
import { FONT } from "@/design/fonts";
import { Tap } from "@/design/Motion";
import { useTheme } from "@/design/theme";
import { TourTarget } from "@/design/Tour";
import { Empty, ErrorNote, greenText, Row, Rows, Screen, SectionHead, Skeleton } from "@/design/ui";
import { briefingLine, useAssistantStatus, type ActionCard, type BriefingSummary, type MemoryOverview, type ProactiveSettings, type Reminder } from "@/lib/assistant";
import { formatDate, formatDateTime } from "@/lib/format";
import { useApi } from "@/lib/useApi";

/** How many of each list show here; the rest are one tap away. */
const FEW = 3;

/** FamilyAI's page, opened from its card in More: everything FamilyAI in one place. Asking, what waits for you, briefings,
 *  reminders, what it remembers, what it did, what it may do, and the linked FamilyAI apps. Nothing of it is in Me. */
export default function AssistantPage() {
  const status = useAssistantStatus();
  const s = status.data;
  const on = Boolean(s?.available);
  const cards = useApi<ActionCard[]>(on && s?.actions_enabled ? "/assistant/actions/" : null);
  const briefings = useApi<{ briefings: BriefingSummary[] }>(on ? "/assistant/briefing/?all=1" : null);
  const proactive = useApi<ProactiveSettings>(on ? "/assistant/proactive/" : null);
  const reminders = useApi<Reminder[]>(on ? "/assistant/reminders/" : null);
  const memory = useApi<MemoryOverview>(on ? "/assistant/memory/" : null);

  const all = [status, cards, briefings, proactive, reminders, memory];
  const reloadAll = () => void Promise.all(all.map((x) => x.reload()));
  // Coming back from one of its pages shows what changed there.
  const reload = useCallback(reloadAll, all.map((x) => x.reload)); // eslint-disable-line react-hooks/exhaustive-deps
  useFocusEffect(reload);

  const waiting = cards.data?.length || 0;
  const past = briefings.data?.briefings || [];
  const next = (reminders.data || []).filter((r) => r.status === "scheduled").sort((a, b) => a.remind_at.localeCompare(b.remind_at));
  const daily = proactive.data?.briefing;

  return (
    <Screen back title="FamilyAI" onRefresh={reload} refreshing={status.loading && Boolean(s)}>
      {!s ? (status.error ? <ErrorNote message={status.error} onRetry={status.refresh} /> : <Skeleton rows={5} />) : (
        <>
          {on ? (
            <>
              <AskBar />
              {waiting ? (
                <View style={{ marginTop: 12 }}>
                  <Rows><Row icon={CircleCheck} title="Waiting for you" meta="Confirm or cancel" badge={waiting} onPress={() => router.push("/assistant?show=waiting")} /></Rows>
                </View>
              ) : null}

              <SectionHead title="Briefings" action={past.length > FEW ? { label: "All", onPress: () => router.push("/assistant-briefing") } : undefined} />
              {past.length || daily ? (
                <Rows>
                  {past.slice(0, FEW).map((b, i) => (
                    <Row key={b.id} icon={Sunrise} title={i ? formatDate(b.on, { weekday: true }) : "See the latest briefing"} strong={!i}
                      meta={i ? briefingLine(b) : `${formatDate(b.on, { weekday: true })} · ${briefingLine(b)}`}
                      onPress={() => router.push({ pathname: "/assistant-briefing", params: { id: b.id } })} />
                  ))}
                  <Row icon={Settings2} title="Daily briefing" meta={daily?.enabled ? `Every day at ${daily.time}` : "Off"} strong={false}
                    onPress={() => router.push("/assistant-proactive")} />
                </Rows>
              ) : <Skeleton rows={1} />}

              <SectionHead title="Reminders" aside={next.length || undefined} action={reminders.data?.length ? { label: "All", onPress: () => router.push("/assistant-proactive") } : undefined} />
              {!reminders.data ? <Skeleton rows={1} /> : next.length ? (
                <Rows>
                  {next.slice(0, FEW).map((r) => <Row key={r.id} icon={BellRing} title={r.text} meta={formatDateTime(r.remind_at)} onPress={() => router.push("/assistant-proactive")} />)}
                </Rows>
              ) : proactive.data?.reminders.enabled === false ? (
                <Rows><Row icon={BellRing} title="Reminders are off" meta="Turn them on" strong={false} onPress={() => router.push("/assistant-proactive")} /></Rows>
              ) : <Empty icon={BellRing}>Nothing coming up. Say “remind me to…” when you ask.</Empty>}

              <SectionHead title="Memory" aside={memory.data?.enabled ? memory.data.count || undefined : undefined}
                action={memory.data?.enabled && memory.data.count ? { label: "All", onPress: () => router.push("/assistant-memory") } : undefined} />
              {!memory.data ? <Skeleton rows={1} /> : memory.data.enabled && memory.data.memories.length ? (
                <Rows>
                  {memory.data.memories.slice(0, FEW).map((m) => <Row key={m.id} icon={Brain} title={m.text} meta={m.kind_label} strong={false} onPress={() => router.push("/assistant-memory")} />)}
                </Rows>
              ) : (
                <Rows><Row icon={Brain} title={memory.data.enabled ? "Nothing remembered yet" : "Memory is off"} meta={memory.data.enabled ? "Add something" : "Turn it on"} strong={false}
                  onPress={() => router.push("/assistant-memory")} /></Rows>
              )}

              <SectionHead title="History" />
              <Rows>
                <Row icon={History} title="What it has done" meta="Only you see this" onPress={() => router.push("/assistant-activity")} />
                <Row icon={MessageCircleQuestion} title="Your past questions" meta="Kept for 30 days" onPress={() => router.push("/assistant?show=past")} />
              </Rows>
            </>
          ) : null}

          <SectionHead title="What it may do" />
          <AssistantToggle onChanged={reload} />
          <GetFamilyAI />
          <LinkedApps />
        </>
      )}
    </Screen>
  );
}

/** Looks like the box you'd type in, and opens it. */
function AskBar() {
  const { colors } = useTheme();
  const open = () => router.push("/assistant");
  return (
    <TourTarget id="ai.ask" press={open}>
      <Tap accessibilityRole="button" accessibilityLabel="Ask FamilyAI" onPress={open}
        style={{ marginTop: 12, minHeight: 60, borderRadius: 30, paddingHorizontal: 20, flexDirection: "row", alignItems: "center", gap: 14, backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.accent }}>
        <Bot size={22} color={greenText(colors)} strokeWidth={1.75} />
        <Text style={{ flex: 1, color: colors["text-muted"], fontFamily: FONT.body, fontSize: 16 }}>Ask FamilyAI</Text>
      </Tap>
    </TourTarget>
  );
}
