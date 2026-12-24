import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Animated, AppState, Easing, Text, View, type TextInput } from "react-native";
import { WorkingNotes } from "@/design/WorkingNotes";
import { useAsk } from "@/lib/useAsk";
import { router, useFocusEffect, useLocalSearchParams } from "expo-router";
import { CalendarDays, CircleCheck, Clock, Menu, MessageCircle, ReceiptText, SquarePen, Volume2 } from "lucide-react-native";
import { ActionCardView } from "@/design/ActionCardView";
import { TaskCardView } from "@/design/TaskCardView";
import { LiveMark, Press, Rise, tick } from "@/design/anim";
import { Answer, revealMs } from "@/design/Answer";
import { Composer } from "@/design/Composer";
import { FONT } from "@/design/fonts";
import { JobView } from "@/design/JobView";
import { KeptQuestions, LaterButton, LaterForm } from "@/design/Later";
import { LiveDock } from "@/design/live";
import { ModeSwitch, type Mode } from "@/design/ModeSwitch";
import { MoreButton } from "@/design/MoreButton";
import { SidePanel, useSidePanel } from "@/design/SidePanel";
import { Sources } from "@/design/Sources";
import { useListening } from "@/design/TalkButton";
import { Body, ErrorNote, IconButton, LinkButton, Mark, Meta, Screen, useToast, type Icon } from "@/design/ui";
import { useTheme } from "@/design/theme";
import { PART_LABEL, TELL_MORE, useAssistantStatus, type ActionCard, type AnswerSource, type AssistantMessage, type AssistantTask, type Conversation, type KeptQuestion } from "@/lib/assistant";
import { errorText } from "@/lib/api";
import { openInFamilyApp } from "@/lib/navigation";
import { openWeb } from "@/lib/web";
import { Pictures } from "@/design/Pictures";
import { saidOf } from "@/lib/voice";
import { placeOf } from "@/lib/texts";
import { phoneName } from "@/lib/textsPhone";
import { PhoneActions } from "@/modules/phone-actions";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useLive } from "@/lib/useLive";

const greeting = (h: number) => (h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening");
/** A picture for a starting question, from what it asks about. */
const suggestionIcon = (q: string): Icon =>
  /calendar|event/i.test(q) ? CalendarDays : /approv/i.test(q) ? CircleCheck : /due|late|week/i.test(q) ? Clock : MessageCircle;

/**
 * FamilyAI's home (stage 3), laid out like Gemini's: ask, read the answer with where each part came from, and confirm or cancel its
 * cards. Push-to-talk (3E): spoken words go into the box to be checked, and the answer to a spoken question is read
 * aloud when "Speak replies" is on.
 */
export default function Home() {
  const { colors } = useTheme();
  const status = useAssistantStatus();
  const { call } = useSession();
  const toast = useToast();
  const panel = useSidePanel();
  const waiting = useApi<ActionCard[]>(status.data?.available && status.data.actions_enabled ? "/assistant/actions/" : null);
  const [question, setQuestion] = useState("");
  const asker = useAsk();
  const { conversation, setConversation, asking, speaking, stopSpeaking } = asker;
  // A question that came from speech gets its answer read aloud. The words go into the box first, to be checked.
  const [fromVoice, setFromVoice] = useState(false);
  const box = useRef<TextInput>(null);
  const [pending, setPending] = useState(""); // the question being answered, shown straight away
  const [touch, setTouch] = useState(0);
  const [newest, setNewest] = useState(0); // where the newest question sits
  // Answers that were already here aren't written out again; only one that arrives while you watch is.
  const old = useRef(new Set((conversation?.messages || []).map((m) => m.id)));
  const { catchUp } = asker;
  useFocusEffect(useCallback(() => {
    (catchUp()?.messages || []).forEach((m) => old.current.add(m.id));
  }, [catchUp]));
  // Spoken questions are sent as soon as you stop talking (3 seconds of quiet); tap the question to edit it.
  const listen = useListening((text) => {
    if (live.active()) return; // Live asks by itself
    const typed = question.trim();
    void ask(typed ? `${typed} ${text}` : text, true);
  });
  const live = useLive(listen, (text, aloud) => ask(text, aloud), stopSpeaking, status.data?.first_name || "");
  // Opening Live, the greeting sinks to the middle and the suggestions fade away, like Gemini's.
  const calm = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    Animated.timing(calm, { toValue: live.on ? 1 : 0, duration: 380, easing: Easing.out(Easing.cubic), useNativeDriver: true }).start();
  }, [calm, live.on]);
  // Chat is a plain Home; Action shows examples of what it can do, and the greeting makes room for them.
  const [mode, setMode] = useState<Mode>("chat");
  const acting = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    Animated.timing(acting, { toValue: mode === "action" ? 1 : 0, duration: 320, easing: Easing.bezier(0.2, 0.9, 0.25, 1), useNativeDriver: true }).start();
  }, [acting, mode]);
  const examples = useRef(Animated.multiply(acting, calm.interpolate({ inputRange: [0, 1], outputRange: [1, 0] }))).current;
  const editQuestion = (text: string) => {
    live.end();
    setQuestion(text);
    setFromVoice(false);
    setTimeout(() => box.current?.focus(), 50);
  };
  // The wake word opened FamilyAI (familyai://listen): start listening straight away.
  const { listen: woke, chat } = useLocalSearchParams<{ listen?: string; chat?: string }>();
  useEffect(() => {
    if (!woke) return;
    router.setParams({ listen: undefined });
    asker.setConversation(null); // each wake starts a fresh conversation
    void listen.start();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [woke]);
  // The pill, or its notification, was tapped (familyai:///?chat=...): the conversation it belongs to.
  useEffect(() => {
    if (!chat) return;
    router.setParams({ chat: undefined });
    live.end();
    void openPast(chat);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chat]);
  const reloadAll = () => {
    void status.refresh();
    void waiting.reload();
  };

  // The family app may have changed a switch meanwhile: look again whenever FamilyAI comes back to the front.
  useEffect(() => {
    const sub = AppState.addEventListener("change", (state) => {
      if (state === "active") reloadAll();
    });
    return () => sub.remove();
  });

  async function ask(text?: string, spoken: boolean | (() => boolean) = false) {
    const q = (text ?? question).trim();
    if (asking || q.length < (conversation ? 1 : 3)) return;
    setPending(q);
    setQuestion("");
    const answered = await asker.ask(q, spoken);
    if (answered) {
      tick("done");
      setFromVoice(false);
      void waiting.reload();
    } else if (typeof spoken !== "function") {
      setQuestion((now) => now || q); // not answered: back in the box, to try again
    }
  }

  /** A question kept until usage refreshed: asked now, or let go. It's only forgotten once it has an answer. */
  async function askKept(k: KeptQuestion) {
    if (asking) return;
    setPending(k.question);
    if (await asker.ask(k.question)) await dropKept(k);
  }
  async function dropKept(k: KeptQuestion) {
    try {
      await call(`/assistant/usage/later/?id=${k.id}`, { method: "DELETE" });
      await status.refresh();
    } catch (err) {
      toast(errorText(err));
    }
  }

  /** From the history: the whole conversation, as it was, ready for a follow-up. */
  async function openPast(id: string) {
    try {
      const c = await call<Conversation>(`/assistant/conversations/${id}/`);
      c.messages.forEach((m) => old.current.add(m.id)); // nothing writes itself out again
      stopSpeaking();
      setConversation(c);
      return true;
    } catch (err) {
      toast(errorText(err, "That conversation didn't open. Try again."));
      return false;
    }
  }

  const count = status.data?.available ? waiting.data?.length || 0 : 0;
  const menu = { icon: Menu, label: count ? `Menu, ${count} waiting for you` : "Menu", badge: count, onPress: () => { live.end(); panel.show(); } };
  const side = (screen: ReactNode) => (
    <View style={{ flex: 1 }} {...(panel.open || live.on ? {} : panel.swipe)}>
      <View style={{ flex: 1 }} importantForAccessibility={panel.open ? "no-hide-descendants" : "auto"}>{screen}</View>
      <SidePanel panel={panel} name={status.data?.first_name || ""} waiting={count} current={conversation?.id}
        onNew={() => { if (!asking) setConversation(null); }} onOpen={asking ? async () => false : openPast}
        onDeleted={(id) => setConversation((c) => (c?.id === id ? null : c))} />
    </View>
  );
  if (status.loading && !status.data) return side(<Screen title="FamilyAI" menu={menu} glow={{ level: 0.3, alive: true }}>
    {/* The logo, turning, where the start screen left it. */}
    <View accessible accessibilityLabel="Loading" style={{ flex: 1, alignItems: "center", justifyContent: "center", paddingBottom: 60 }}><LiveMark size={60} thinking /></View>
  </Screen>);
  if (status.error) return side(<Screen title="FamilyAI" menu={menu} onRefresh={reloadAll}><ErrorNote message={status.error} onRetry={status.refresh} /></Screen>);
  const s = status.data!;
  if (!s.available) {
    return side(
      <Screen title="FamilyAI" menu={menu} onRefresh={reloadAll} refreshing={status.loading}>
        <View style={{ flex: 1, alignItems: "center", justifyContent: "center", gap: 24, paddingBottom: 80 }}>
          <LiveMark size={72} />
          <Body style={{ textAlign: "center" }}>
            {s.status === "off_for_family" ? "Get authorization from Family Manager."
              : s.status === "off_for_you" ? "FamilyAI is turned off for you."
              : s.status === "coming_soon" ? "FamilyAI isn't available right now." : s.detail || s.label}
          </Body>
          {s.status === "paused_cap" ? <LaterForm /> : null}
        </View>
      </Screen>
    );
  }

  const actions = conversation && !asking && !live.on ? [{ icon: SquarePen, label: "New chat", onPress: () => setConversation(null) }] : [];
  const messages = conversation?.messages || [];
  const lastQuestion = [...messages].reverse().find((m) => m.role === "question")?.id;
  const lastAnswer = [...messages].reverse().find((m) => m.role === "answer")?.id;
  const chatting = messages.length > 0 || asking;
  const showExamples = mode === "action" && !live.on;

  return side(
    <Screen title={live.on ? "" : "FamilyAI"} menu={menu} actions={actions} onRefresh={reloadAll} refreshing={status.loading && Boolean(status.data)}
      anchor={chatting ? { y: newest, key: `${messages.length}-${asking}` } : null}
      glow={{ level: chatting ? 0.45 : 1, alive: asking || listen.listening || live.on, touch }}
      footer={
        <>
        {!chatting && !live.on ? <ModeSwitch mode={mode} onChange={(m) => { setMode(m); setTouch((n) => n + 1); }} /> : null}
        <LiveDock live={live} listen={listen} speaking={speaking || live.greeting} thinking={asking}>
        <Composer replying={Boolean(conversation)} l={live.on ? { ...listen, listening: false } : listen} onLive={listen.available ? () => void live.start() : undefined} boxRef={box} value={question} asking={asking && !live.on} onStop={asker.stop} speaking={speaking && !live.on} onStopSpeaking={stopSpeaking}
          onTouch={() => setTouch((n) => n + 1)}
          onChange={(t) => {
            setQuestion(t);
            if (!t.trim()) setFromVoice(false);
          }}
          onSend={() => void ask(undefined, fromVoice)} placeholder={conversation ? "Ask a follow-up" : mode === "action" && s.actions_enabled ? "Describe an action" : "Ask FamilyAI"}
          hints={conversation || mode === "action" ? undefined : (s.suggested || []).map((q) => `Try “${q}”`)} />
        </LiveDock>
        </>
      }>
      {!chatting ? (
        <View style={{ flex: 1 }}>
          {!live.on ? <KeptQuestions items={s.later || []} onAsk={(k) => void askKept(k)} onRemove={(k) => void dropKept(k)} /> : null}
          <Animated.View style={{ flex: 1, minHeight: 250, alignItems: "center", justifyContent: "center", paddingVertical: 24,
            transform: [{ translateY: examples.interpolate({ inputRange: [0, 1], outputRange: [84, 0] }) }] }}>
            <LiveMark size={76} thinking={listen.listening} />
            <Rise delay={180}>
            <Text accessibilityRole="header" style={{ color: colors.text, fontFamily: FONT.serifRegular, fontSize: 31, lineHeight: 39, textAlign: "center", marginTop: 22 }}>
              {`${greeting(new Date().getHours())}${s.first_name ? `, ${s.first_name}` : ""}`}
            </Text>
            </Rise>
          </Animated.View>
          <Animated.View pointerEvents={showExamples ? "auto" : "none"} importantForAccessibility={showExamples ? "auto" : "no-hide-descendants"}
            style={{ opacity: examples, transform: [{ translateY: examples.interpolate({ inputRange: [0, 1], outputRange: [28, 0] }) }] }}>
            {(s.suggested || []).map((q) => {
              const I = suggestionIcon(q);
              return (
                <Press key={q} scale={0.97} accessibilityRole="button" accessibilityLabel={q}
                  onPress={() => { if (!asking && !listen.listening) void ask(q); }}
                  style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: 18, minHeight: 56, paddingHorizontal: 12, borderRadius: 28, backgroundColor: pressed ? colors["surface-2"] : "transparent" })}>
                  <I size={22} color={colors.accent} strokeWidth={1.6} />
                  <Text style={{ flex: 1, color: colors.text, fontFamily: FONT.body, fontSize: 17, lineHeight: 23 }}>{q}</Text>
                </Press>
              );
            })}
          </Animated.View>
        </View>
      ) : null}
      {messages.map((m, i) => (
        <View key={m.id} onLayout={!asking && m.id === lastQuestion ? (e) => setNewest(e.nativeEvent.layout.y) : undefined}>
          <Message m={m} chat={conversation?.id} asked={messages[i - 1]?.role === "question" ? messages[i - 1].text : ""} fresh={m.role === "answer" && !old.current.has(m.id)} onEdit={editQuestion}
            onMore={m.id === lastAnswer && !asking && !live.on ? () => void ask(TELL_MORE) : undefined}
            onListen={m.id === lastAnswer && listen.ready && !speaking && !asking && !live.on ? () => void asker.readAloud() : undefined}
            onCard={(next) => {
              setConversation((c) => c && { ...c, messages: c.messages.map((x) => x.id === m.id
                ? { ...x, cards: (x.cards || []).map((k) => (k.id === next.id ? next : k)) } : x) });
              void waiting.reload();
            }} onTask={(next) => {
              setConversation((c) => c && { ...c, messages: c.messages.map((x) => x.id === m.id
                ? { ...x, tasks: (x.tasks || []).map((t) => (t.id === next.id ? next : t)) } : x) });
              void waiting.reload();
            }} />
        </View>
      ))}
      {asking ? (
        <View onLayout={(e) => setNewest(e.nativeEvent.layout.y)}>
          <Rise from={70}><Bubble text={pending} /></Rise>
          <Rise delay={220} style={{ flexDirection: "row", gap: 14, marginTop: 20 }}>
            <LiveMark size={30} thinking />
            <View style={{ flex: 1, marginTop: -6 }}><WorkingNotes notes={asker.notes} /></View>
          </Rise>
        </View>
      ) : null}
      {conversation && !asking ? <Meta style={{ marginTop: 20 }}>Tap a question to change it and ask again.</Meta> : null}
    </Screen>
  );
}

/** A question, on the right like Gemini's. Tapping it puts it back in the box to change and send again. */
function Bubble({ text, onPress }: { text: string; onPress?: () => void }) {
  const { colors } = useTheme();
  return (
    <Press scale={0.97} disabled={!onPress} accessibilityRole={onPress ? "button" : undefined} onPress={onPress}
      accessibilityHint={onPress ? "Puts the question in the box to change and send again" : undefined}
      style={({ pressed }) => ({ alignSelf: "flex-end", maxWidth: "86%", marginTop: 20, paddingHorizontal: 20, paddingVertical: 14, borderRadius: 26, backgroundColor: pressed ? colors.border : colors["surface-2"] })}>
      <Body style={{ fontSize: 17, lineHeight: 24 }}>{text}</Body>
    </Press>
  );
}

/** A part's label, arriving with its first words. */
const label = (fresh: boolean | undefined, delay: number, node: ReactNode) => fresh ? <Rise delay={delay} from={0}>{node}</Rise> : node;

/** One question or answer. Records and "Take me to" open the family app. */
function Message({ m, chat, asked, fresh, onCard, onTask, onEdit, onListen, onMore }: {
  /** The conversation it's in: its pictures come through it. */
  chat?: string;
  /** The question this answers. */
  asked: string;
  /** Asks for the detailed breakdown it offered (the newest answer). */
  onMore?: () => void;
  /** It has just arrived: the words write themselves out, and the rest follows. */
  fresh?: boolean;
  m: AssistantMessage; onCard: (next: ActionCard) => void; onTask: (next: AssistantTask) => void;
  onEdit: (text: string) => void;
  /** Reads this answer aloud (the newest one, when the voice files are there). */
  onListen?: () => void;
}) {
  const toast = useToast();
  const [sources, setSources] = useState(false);
  if (m.role === "question") {
    return <Bubble text={m.text} onPress={() => onEdit(m.text)} />;
  }
  // Where it came from is behind one button, so the answer reads as plain text; what isn't from the person's records
  // still says so when the rest is.
  const backed = m.parts.some((x) => x.kind !== "guess");
  const based = Boolean(m.sources.length || m.checked?.length);
  const open = async (target: Parameters<typeof openInFamilyApp>[0]) => {
    if (!(await openInFamilyApp(target))) toast("Open the family app to see it.");
  };
  /** The text itself, in the phone's messages app (C73). */
  const openText = async (x: AnswerSource) => {
    const place = placeOf(x);
    if (!place) return;
    try {
      if (!PhoneActions?.openText) throw new Error("Update FamilyAI to open texts.");
      await PhoneActions.openText(place.from, place.at, place.within);
    } catch (err) {
      setSources(false);
      toast(m.phone && m.phone !== phoneName() ? `That text is on ${m.phone}.` : errorText(err, "That text didn't open."));
    }
  };
  const starts = m.parts.map((_, i) => m.parts.slice(0, i).reduce((ms, p) => ms + revealMs(p.text), 0));
  const said = m.parts.reduce((ms, p) => ms + revealMs(p.text), 0);
  const written = said + (m.offer ? revealMs(m.offer) : 0);
  let step = 0;
  /** What comes under the words appears after them, one thing at a time. */
  const then = (key: string, node: ReactNode) => fresh ? <Rise key={key} delay={written + 90 * step++}>{node}</Rise> : <View key={key}>{node}</View>;
  return (
    <View style={{ marginTop: 24, gap: 14 }}>
      <Mark size={24} />
      {m.parts.map((p, i) => (
        <View key={i} accessible accessibilityLabel={`${PART_LABEL[p.kind]}: ${saidOf(p)}`}
          style={{ gap: 4 }}>
          {(p.kind === "guess" && backed) || p.kind === "online"
            ? label(fresh, starts[i], <Meta>{PART_LABEL[p.kind]}</Meta>) : null}
          <Answer text={p.text} muted={p.kind === "guess"} reveal={fresh ? starts[i] : undefined} />
        </View>
      ))}
      {m.offer ? <Answer text={m.offer} reveal={fresh ? said : undefined} /> : null}
      {m.offer && onMore ? then("more", <View style={{ alignItems: "flex-start" }}><MoreButton onPress={onMore} /></View>) : null}
      {m.pictures?.length && chat ? then("pictures", <Pictures conversation={chat} pictures={m.pictures} />) : null}
      {(m.cards || []).map((c) => then(c.id, <ActionCardView card={c} onChange={onCard} />))}
      {m.job ? then("job", <JobView job={m.job} />) : null}
      {(m.tasks || []).map((t) => then(t.id, <TaskCardView task={t} onChange={onTask} />))}
      {m.suggestions.map((g) => then(g.record ? `${g.record.type}:${g.record.id}` : g.area || g.label,
        g.area === "usage_later" ? (asked ? <LaterButton label={g.label} question={asked} /> : null)
          : g.area === "web" ? <LinkButton label={g.label} onPress={() => void openWeb(g.url).then((ok) => { if (!ok) toast("That page didn't open."); })} />
          : <LinkButton label={g.label}
          onPress={() => g.area === "use_apps" ? router.push("/settings/apps") : void open(g.record ? { record: g.record } : { area: g.area })} />
      ))}
      {onListen || based ? then("foot",
        <View style={{ flexDirection: "row", alignItems: "center", marginLeft: -12, marginVertical: -6 }}>
          {onListen ? <IconButton icon={Volume2} label="Listen" onPress={onListen} /> : null}
          {based ? <IconButton icon={ReceiptText} label="Sources" onPress={() => setSources(true)} /> : null}
        </View>
      ) : null}
      <Sources m={m} open={sources} onClose={() => setSources(false)}
        onText={(x) => void openText(x)} onPage={(x) => void openWeb(x.url)}
        onRecord={(x) => void open({ record: { type: x.type, id: x.id! } })} />
    </View>
  );
}
