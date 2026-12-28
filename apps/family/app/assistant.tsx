import { useCallback, useEffect, useState } from "react";
import { View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { FileText, Globe, MessageCircleQuestion } from "lucide-react-native";
import { AnswerText } from "@/design/AnswerText";
import { plainOf } from "@/lib/answerFormat";
import { ActionSheet, Body, Card, Empty, ErrorNote, LinkButton, Meta, PrimaryButton, Row, Rows, Screen, SectionHead, Skeleton, Tag, TextField, useToast } from "@/design/ui";
import { useTheme } from "@/design/theme";
import { errorText } from "@/lib/api";
import { ActionCardView } from "@/design/ActionCardView";
import { TaskCardView } from "@/design/TaskCardView";
import { AREA_ROUTES, FAMILYAI_ONLY, PART_LABEL, TELL_MORE, useAssistantStatus, type ActionCard, type AssistantMessage, type AssistantTask, type Conversation, type ConversationSummary } from "@/lib/assistant";
import { formatDateTime } from "@/lib/format";
import { routeFor } from "@/lib/navigation";
import { useSession } from "@/lib/session";
import { Linking } from "react-native";
import { Pictures } from "@/design/Pictures";
import { webAddress } from "@/lib/webAddress";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

/**
 * Ask the assistant (Batch 11). It only reads records you can see, never changes anything, and marks where each
 * part of an answer came from. Until it's set up on the server it shows as "Coming soon".
 */
export default function AssistantScreen() {
  // `area`, `about_type` and `about_id` come from "Ask about this": the server checks the record again.
  // `show` opens one list by itself: the cards waiting for you, or your past questions.
  const params = useLocalSearchParams<{ q?: string; id?: string; area?: string; about_type?: string; about_id?: string; show?: string }>();
  const only = params.show === "waiting" || params.show === "past" ? params.show : null;
  const { call } = useSession();
  const toast = useToast();
  const status = useAssistantStatus(params.area);
  const available = Boolean(status.data?.available);
  // What the question is about, named by the server only while they can see it: then it's really used in the answer.
  const [aboutOff, setAboutOff] = useState(false);
  const about = useApi<{ title: string | null }>(available && params.about_id && !aboutOff
    ? `/assistant/about/?type=${encodeURIComponent(params.about_type || "")}&id=${encodeURIComponent(params.about_id)}` : null);
  const past = useApi<ConversationSummary[]>(available ? "/assistant/conversations/" : null);
  const waitingCards = useApi<ActionCard[]>(available && status.data?.actions_enabled ? "/assistant/actions/" : null);
  const [question, setQuestion] = useState(params.q || "");
  const [conversation, setConversation] = useState<Conversation | null>(null);
  const [asking, setAsking] = useState(false);
  const [deleting, setDeleting] = useState<ConversationSummary | "all" | null>(null);

  const open = useCallback(async (id: string) => {
    try {
      setConversation(await call<Conversation>(`/assistant/conversations/${id}/`));
    } catch (err) {
      toast(errorText(err, "Couldn't open that question"));
    }
  }, [call, toast]);
  // Turned on, answered or confirmed somewhere else in the meantime.
  useRefocus(() => void Promise.all([status.reload(), past.reload(), waitingCards.reload()]));
  useEffect(() => {
    if (params.id && available) void open(params.id);
  }, [params.id, available, open]);

  async function ask(text?: string) {
    const q = (text ?? question).trim();
    if (q.length < (conversation ? 1 : 3)) return;
    setAsking(true);
    const context = !aboutOff && (params.area || params.about_id)
      ? { area: params.area, type: params.about_type, id: params.about_id } : undefined;
    try {
      const res = await call<Conversation>("/assistant/ask/", {
        method: "POST", body: JSON.stringify({ question: q, conversation: conversation?.id, context }),
      });
      setConversation(res);
      setQuestion("");
      void past.reload();
    } catch (err) {
      toast(errorText(err, "The assistant couldn't answer. Try again."));
    } finally {
      setAsking(false);
    }
  }

  async function remove(target: ConversationSummary | "all") {
    try {
      await call(target === "all" ? "/assistant/conversations/" : `/assistant/conversations/${target.id}/`, { method: "DELETE" });
      if (target === "all" || conversation?.id === target.id) setConversation(null);
      void past.reload();
      toast(target === "all" ? "All your questions are deleted." : "Deleted.");
    } catch (err) {
      toast(errorText(err));
    }
  }

  if (status.loading) return <Screen back title="Ask"><Skeleton rows={3} /></Screen>;
  if (status.error) return <Screen back title="Ask"><ErrorNote message={status.error} onRetry={status.refresh} /></Screen>;
  const s = status.data!;

  if (!available) {
    return (
      <Screen back title="Ask" lead="Answers come only from records you can see.">
        <View style={{ marginTop: 12 }}><Tag label={s.status === "coming_soon" ? "Coming soon" : s.label} /></View>
        <Card style={{ marginTop: 12, padding: 16 }}>
          <Body>{"Ask things like “When is the next school fee due?” or “Where is the land title for the beach house?”"}</Body>
          <Meta style={{ marginTop: 10 }}>
            It never reads the vault, welfare, health records or private relationships.
          </Meta>
        </Card>
        {s.status === "off_for_you" ? (
          <View style={{ marginTop: 16 }}><PrimaryButton label="Turn it on" onPress={() => router.navigate("/ai")} /></View>
        ) : (
          <Meta style={{ marginTop: 12 }}>{s.status === "coming_soon" ? "It isn't switched on yet." : s.detail}</Meta>
        )}
      </Screen>
    );
  }

  return (
    <Screen back title={conversation || !only ? "Ask" : only === "waiting" ? "Waiting for you" : "Your past questions"} lead={conversation || only ? undefined : "Answers come only from records you can see."}>
      {conversation ? (
        <>
          <View style={{ flexDirection: "row", justifyContent: "space-between", marginTop: 8 }}>
            <LinkButton label={only ? "Past questions" : "New question"} onPress={() => setConversation(null)} />
            <Meta>{`Kept until ${formatDateTime(conversation.expires_at)}`}</Meta>
          </View>
          {conversation.messages.map((m) => <Message key={m.id} m={m} chat={conversation.id} onMore={!asking && m === conversation.messages[conversation.messages.length - 1] ? () => void ask(TELL_MORE) : undefined} onCard={(next) => {
            setConversation((c) => c && { ...c, messages: c.messages.map((x) => x.id === m.id
              ? { ...x, cards: (x.cards || []).map((k) => k.id === next.id ? next : k) } : x) });
            void waitingCards.reload();
          }} onTask={(next) => {
            setConversation((c) => c && { ...c, messages: c.messages.map((x) => x.id === m.id
              ? { ...x, tasks: (x.tasks || []).map((t) => t.id === next.id ? next : t) } : x) });
            void waitingCards.reload();
          }} />)}
        </>
      ) : null}

      {conversation || !only ? <View style={{ marginTop: 16 }}>
        {!aboutOff && about.data?.title ? (
          <View style={{ flexDirection: "row", alignItems: "center", gap: 12, marginBottom: 8 }}>
            <View style={{ flex: 1 }}><Meta>{`About ${about.data.title}`}</Meta></View>
            <LinkButton label="Ask about anything" onPress={() => setAboutOff(true)} />
          </View>
        ) : null}
        <TextField label={conversation ? "Ask a follow-up" : "Your question"} value={question} onChangeText={setQuestion}
          placeholder="Where is the land title for the beach house?" multiline maxLength={1000} autoFocus={!conversation} />
        <View style={{ marginTop: 10 }}><PrimaryButton label="Ask" onPress={() => void ask()} busy={asking} disabled={question.trim().length < (conversation ? 1 : 3)} /></View>
      </View> : null}

      {!conversation && !only && s.suggested?.length ? (
        <View style={{ marginTop: 12, flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
          {s.suggested.map((q) => <LinkButton key={q} label={q} onPress={() => { if (!asking) void ask(q); }} />)}
        </View>
      ) : null}

      {only === "waiting" && !conversation && !waitingCards.data?.length ? (waitingCards.error ? <ErrorNote message={waitingCards.error} onRetry={waitingCards.reload} /> : waitingCards.data ? <Empty icon={MessageCircleQuestion}>Nothing is waiting for you.</Empty> : <Skeleton rows={2} />) : null}
      {!conversation && only !== "past" && waitingCards.data?.length ? (
        <>
          {only ? null : <SectionHead title="Waiting for you" aside={waitingCards.data.length} />}
          <View style={{ gap: 10 }}>
            {waitingCards.data.map((c) => (
              <ActionCardView key={c.id} card={c} onChange={() => void waitingCards.reload()} />
            ))}
          </View>
          <Meta style={{ marginTop: 6 }}>Cards expire after 10 minutes, or 30 in a plan.</Meta>
        </>
      ) : null}

      {!conversation && !only && s.actions_enabled ? (
        <View style={{ marginTop: 12 }}>
          <LinkButton label="What FamilyAI has done" onPress={() => router.push("/assistant-activity")} />
        </View>
      ) : null}

      {!conversation && only !== "waiting" ? (
        <>
          {only ? (past.data?.length ? <LinkButton label="Delete all" onPress={() => setDeleting("all")} /> : null) : (
            <SectionHead title="Your past questions" aside={past.data?.length || undefined}
              action={past.data?.length ? { label: "Delete all", onPress: () => setDeleting("all") } : undefined} />
          )}
          {past.loading ? <Skeleton rows={2} /> : past.data?.length ? (
            <Rows>
              {past.data.map((c) => (
                <Row key={c.id} icon={MessageCircleQuestion} title={c.title} strong={false} meta={formatDateTime(c.updated_at)}
                  onPress={() => void open(c.id)} onLongPress={() => setDeleting(c)} />
              ))}
            </Rows>
          ) : <Empty icon={MessageCircleQuestion}>No questions yet.</Empty>}
          {past.data?.length ? <Meta style={{ marginTop: 6 }}>Only you see these. Kept for 30 days; hold one to delete it.</Meta> : null}
        </>
      ) : null}

      <ActionSheet open={Boolean(deleting)} title={deleting === "all" ? "Delete all your questions?" : "Delete this question?"}
        actions={deleting ? [{ label: "Delete", destructive: true, onPress: () => void remove(deleting) }] : []}
        onClose={() => setDeleting(null)} />
    </Screen>
  );
}

/** One question or answer. Each part of an answer says where it came from. */
function Message({ m, chat, onCard, onTask, onMore }: {
  chat: string;
  /** Asks for the detailed breakdown it offered (the newest answer). */
  onMore?: () => void;
  m: AssistantMessage; onCard: (next: ActionCard) => void; onTask: (next: AssistantTask) => void;
}) {
  const { colors } = useTheme();
  if (m.role === "question") {
    return <Body style={{ marginTop: 20, fontWeight: "600" }}>{m.text}</Body>;
  }
  const byRef = new Map(m.sources.map((s) => [s.ref, s]));
  return (
    <View style={{ marginTop: 10, gap: 10 }}>
      {m.parts.map((p, i) => (
        <View key={i} accessible accessibilityLabel={`${PART_LABEL[p.kind]}: ${plainOf(p.text)}`}
          style={{ backgroundColor: colors["surface-2"], borderRadius: 14, paddingHorizontal: 14, paddingVertical: 10 }}>
          <Meta>{PART_LABEL[p.kind] + (p.sources.length ? ` · ${p.sources.map((r) => byRef.get(r)?.title || r).join(", ")}` : "")}</Meta>
          <AnswerText text={p.text} muted={p.kind === "guess"} />
        </View>
      ))}
      {m.offer ? <Body>{m.offer}</Body> : null}
      {m.offer && onMore ? <LinkButton label="Tell me more" onPress={onMore} /> : null}
      {m.sources.length ? (
        <Rows>
          {m.sources.map((s) => {
            if (s.type === "WebPage") {
              const href = webAddress(s.url);
              return <Row key={s.ref} icon={Globe} title={s.title} strong={false} aside={s.site} onPress={href ? () => void Linking.openURL(href) : undefined} />;
            }
            const place = s.available && s.id ? routeFor({ kind: "record", type: s.type, id: s.id }) : null;
            return <Row key={s.ref} icon={FileText} title={s.title} strong={false} muted={!s.available}
              aside={s.available ? null : "No access"} onPress={place ? () => router.push(place) : undefined} />;
          })}
        </Rows>
      ) : null}
      {m.pictures?.length ? <Pictures conversation={chat} pictures={m.pictures} /> : null}
      {(m.cards || []).map((c) => <ActionCardView key={c.id} card={c} onChange={onCard} />)}
      {(m.tasks || []).map((t) => <TaskCardView key={t.id} task={t} onChange={onTask} />)}
      {m.checked?.length ? <Meta>{`Checked: ${m.checked.join(", ")}`}</Meta> : null}
      {m.suggestions.map((g) => {
        if (g.area === "web") {
          const href = webAddress(g.url);
          return href ? <LinkButton key={href} label={g.label} onPress={() => void Linking.openURL(href)} /> : null;
        }
        const place = g.record ? routeFor({ kind: "record", type: g.record.type, id: g.record.id }) : FAMILYAI_ONLY.has(g.area) ? null : AREA_ROUTES[g.area] || "/home";
        return place ? (
          <LinkButton key={g.record ? `${g.record.type}:${g.record.id}` : g.area} label={g.label} onPress={() => router.push(place)} />
        ) : null;
      })}
    </View>
  );
}
