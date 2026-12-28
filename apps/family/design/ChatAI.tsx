import { Linked } from "@/design/Linked";
import { useState } from "react";
import { Text, View } from "react-native";
import { CalendarCheck, Check, Sparkles, X } from "lucide-react-native";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { ActionCard } from "@/lib/assistant";
import { formatTime } from "@/lib/format";
import { ActionCardView } from "./ActionCardView";
import { FONT } from "./fonts";
import { Appear, Tap } from "./Motion";
import { PeopleSheet } from "./PeopleSheet";
import { useApi } from "@/lib/useApi";
import { useTheme } from "./theme";
import { Body, Card, greenText, LinkButton, Meta, PrimaryButton, Sheet, TextField, useToast } from "./ui";

/** What FamilyAI's chat message carries (messaging `_message`, key `ai`). Others see a card's label and state only. */
export type OtherCard = { id: string; label: string; status: string; status_label: string };
export type Draft = {
  id: string; status: "draft" | "added" | "dropped" | "expired"; mine: boolean; sensitive: boolean; title: string;
  summary: string; date: string | null; place: string; can_add: boolean;
  facts: { label: string; value: string; by: string; at: string; sure: boolean }[]; uncertain: string[];
  suggestions: { by: string; text: string; at: string }[]; privacy_options: { id: string; label: string }[];
  people?: Who[];
};
type Who = { id: string; name: string };
export type AiInfo = { asked_by: string | null; mine: boolean; cards: (ActionCard | OtherCard)[]; draft: Draft | null };

const isFull = (c: ActionCard | OtherCard): c is ActionCard => "rows" in c;

/** FamilyAI's reply in a chat: its words, then any card it made (in full for the person who asked) and any event draft. */
export function AiMessage({ body, ai, askedBy, time, chat, onChange }: {
  body: string; chat: string; ai: AiInfo | undefined; askedBy: string; time: string; onChange: () => void;
}) {
  const { colors } = useTheme();
  // A card or a draft needs the room: as narrow as a short reply, its buttons would break in two.
  const wide = Boolean(ai?.draft || ai?.cards?.length);
  return (
    <Appear style={{ alignSelf: "flex-start", maxWidth: "92%", gap: 8, ...(wide ? { width: "92%" } : null) }}>
      <View
        accessible accessibilityLabel={`FamilyAI, ${time}. ${body}`}
        style={{ backgroundColor: colors.surface, borderRadius: 18, borderTopLeftRadius: 6, padding: 12, borderWidth: 1, borderColor: colors.border }}
      >
        <View style={{ flexDirection: "row", alignItems: "center", gap: 6, marginBottom: 4 }}>
          <Sparkles size={15} color={greenText(colors)} />
          <Text style={{ color: greenText(colors), fontFamily: FONT.strong, fontSize: 13 }}>FamilyAI</Text>
          {askedBy ? <Meta>for {askedBy}</Meta> : null}
        </View>
        <Body><Linked text={body} /></Body>
      </View>
      {(ai?.cards || []).map((c) => (isFull(c)
        ? <ActionCardView key={c.id} card={c} onChange={onChange} />
        : <OtherCardRow key={c.id} card={c} />))}
      {ai?.draft ? <EventDraft draft={ai.draft} chat={chat} onChange={onChange} /> : null}
    </Appear>
  );
}

function OtherCardRow({ card }: { card: OtherCard }) {
  const { colors } = useTheme();
  const done = card.status === "done";
  return (
    <Card style={{ padding: 12, flexDirection: "row", alignItems: "center", gap: 10 }}>
      <View style={{ width: 28, height: 28, borderRadius: 14, alignItems: "center", justifyContent: "center", backgroundColor: done ? colors.accent : colors["surface-2"] }}>
        {done ? <Check size={16} color={colors.bg} strokeWidth={3} /> : <Sparkles size={15} color={colors["text-muted"]} />}
      </View>
      <View style={{ flex: 1 }}>
        <Body style={{ fontWeight: "600" }}>{card.label}</Body>
        <Meta>{card.status_label}</Meta>
      </View>
    </Card>
  );
}

/** A family event written up from the chat. Anyone in the chat may suggest a change; only who asked chooses who sees it and adds it. */
function EventDraft({ draft, chat, onChange }: { draft: Draft; chat: string; onChange: () => void }) {
  const { colors } = useTheme();
  const { call } = useSession();
  const toast = useToast();
  const [privacy, setPrivacy] = useState<string | null>(null);
  const [about, setAbout] = useState<Who[]>(draft.people || []);
  const [suggesting, setSuggesting] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const closed = draft.status !== "draft";

  async function run(action: "suggest" | "add" | "drop", body: object, done: string) {
    setBusy(action);
    try {
      await call(`/messages/conversations/${chat}/drafts/${draft.id}/${action}/`, { method: "POST", body: JSON.stringify(body) });
      toast(done);
      setSuggesting(false);
      setText("");
      onChange();
    } catch (err) {
      toast(errorText(err, "That didn't work. Try again."));
    } finally {
      setBusy(null);
    }
  }

  return (
    <Card style={{ padding: 14, gap: 10 }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
        <CalendarCheck size={18} color={greenText(colors)} />
        <Meta>Event draft</Meta>
      </View>
      <Body style={{ fontWeight: "700", fontSize: 17 }}>{draft.title}</Body>
      {draft.summary ? <Body>{draft.summary}</Body> : null}
      {draft.facts.map((f, i) => (
        <Appear key={`${f.label}${i}`} index={i} style={{ flexDirection: "row", gap: 8 }}>
          <Text style={{ width: 56, color: colors["text-muted"], fontFamily: FONT.strong, fontSize: 13 }}>{f.label}</Text>
          <View style={{ flex: 1 }}>
            <Body>{f.value}</Body>
            <Meta>{f.sure ? `From ${f.by}, ${formatTime(new Date(f.at))}` : "Not sure"}</Meta>
          </View>
        </Appear>
      ))}
      {draft.uncertain.map((u) => <Meta key={u} style={{ fontStyle: "italic" }}>{u}</Meta>)}
      {draft.suggestions.map((s, i) => (
        <Appear key={`${s.at}${i}`} style={{ backgroundColor: colors["surface-2"], borderRadius: 12, padding: 10 }}>
          <Meta>{s.by} suggests</Meta>
          <Body>{s.text}</Body>
        </Appear>
      ))}
      {draft.status === "added" ? <Done label="Added to the family timeline" /> : null}
      {draft.status === "expired" ? <Meta>This draft has expired.</Meta> : null}
      {draft.status === "dropped" ? <Meta>This draft was dropped.</Meta> : null}
      {draft.sensitive && !closed && draft.mine ? <Meta>This one can't be added here. Finish it on the Timeline.</Meta> : null}
      {!closed && draft.can_add ? (
        <View style={{ gap: 8 }}>
          <About people={about} onChange={setAbout} />
          <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 15 }}>Who can see it?</Text>
          {draft.privacy_options.map((o) => {
            const on = privacy === o.id;
            return (
              <Tap
                key={o.id} accessibilityRole="radio" accessibilityState={{ selected: on }} onPress={() => setPrivacy(o.id)}
                style={{ minHeight: 48, borderRadius: 14, paddingHorizontal: 14, flexDirection: "row", alignItems: "center", gap: 10,
                  borderWidth: 1.5, borderColor: on ? colors.accent : colors.border, backgroundColor: on ? colors["surface-2"] : "transparent" }}
              >
                <View style={{ width: 20, height: 20, borderRadius: 10, borderWidth: 2, borderColor: on ? colors.accent : colors.border, alignItems: "center", justifyContent: "center" }}>
                  {on ? <Appear><View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: colors.accent }} /></Appear> : null}
                </View>
                <Body>{o.label}</Body>
              </Tap>
            );
          })}
          <PrimaryButton label="Add to the timeline" disabled={!privacy || (privacy === "restricted" && !about.length)} busy={busy === "add"}
            onPress={() => void run("add", { privacy, people_ids: about.map((p) => p.id) }, "Added to the timeline")} />
          <LinkButton label="Drop this draft" danger onPress={() => void run("drop", {}, "Draft dropped")} />
        </View>
      ) : null}
      {!closed && !draft.mine ? <LinkButton label="Suggest a change" onPress={() => setSuggesting(true)} /> : null}
      <Sheet open={suggesting} title="Suggest a change" onClose={() => setSuggesting(false)}>
        <TextField label="What should change?" value={text} onChangeText={setText} multiline maxLength={500} />
        <PrimaryButton label="Send suggestion" disabled={!text.trim()} busy={busy === "suggest"}
          onPress={() => void run("suggest", { text }, "Suggestion sent")} />
      </Sheet>
    </Card>
  );
}

/** Who the event is about: the family members FamilyAI recognised, to take out or add to. */
function About({ people, onChange }: { people: Who[]; onChange: (next: Who[]) => void }) {
  const { colors } = useTheme();
  const [adding, setAdding] = useState(false);
  const members = useApi<{ person_id: string; display_name: string; status: string; is_deceased: boolean }[]>(adding ? "/families/members/?with_generation=false" : null);
  const list = (members.data || []).filter((m) => m.status === "active" || m.is_deceased || m.status === "deceased");
  return (
    <View style={{ gap: 6, marginBottom: 4 }}>
      <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 15 }}>Who is it about?</Text>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
        {people.map((p) => (
          <Appear key={p.id}>
            <Tap
              accessibilityRole="button" accessibilityLabel={`Take out ${p.name}`} onPress={() => onChange(people.filter((x) => x.id !== p.id))}
              style={{ minHeight: 44, borderRadius: 22, paddingLeft: 14, paddingRight: 12, flexDirection: "row", alignItems: "center", gap: 8, backgroundColor: colors["surface-2"] }}
            >
              <Body style={{ flexShrink: 1 }}>{p.name}</Body>
              <X size={16} color={colors["text-muted"]} />
            </Tap>
          </Appear>
        ))}
      </View>
      <LinkButton label="Add people" onPress={() => setAdding(true)} />
      <PeopleSheet
        open={adding} title="Who is it about?" taken={people.map((p) => p.id)} onClose={() => setAdding(false)}
        people={list.map((m) => ({ username: m.person_id, name: m.display_name, meta: null }))}
        submitLabel={(n) => (n > 1 ? `Add ${n} people` : "Add")}
        onSubmit={async (ids) => onChange([...people, ...list.filter((m) => ids.includes(m.person_id)).map((m) => ({ id: m.person_id, name: m.display_name }))])}
      />
    </View>
  );
}

function Done({ label }: { label: string }) {
  const { colors } = useTheme();
  return (
    <Appear style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
      <View style={{ width: 24, height: 24, borderRadius: 12, backgroundColor: colors.accent, alignItems: "center", justifyContent: "center" }}>
        <Check size={14} color={colors.bg} strokeWidth={3} />
      </View>
      <Body style={{ fontWeight: "600" }}>{label}</Body>
    </Appear>
  );
}
