import { useState } from "react";
import { View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { Sun } from "lucide-react-native";
import { Body, Empty, ErrorNote, LinkButton, Meta, Rows, Row, Screen, SecondaryButton, SectionHead, Skeleton } from "@/design/ui";
import { briefingLine, type Briefing, type BriefingSummary } from "@/lib/assistant";
import { formatDate } from "@/lib/format";
import { openInFamilyApp } from "@/lib/navigation";
import { speechText } from "@/lib/speech";
import { useApi } from "@/lib/useApi";
import { useVoice } from "@/lib/voice";
import { Voice } from "@/modules/voice";

/** The words read aloud: the summary, then each list. */
function briefingWords(b: Briefing): string {
  const parts = b.summary ? [b.summary] : [];
  for (const s of b.sections) {
    parts.push(`${s.title}.`);
    parts.push(...(s.items.length ? s.items.map((i) => `${i.text}.`) : [s.empty]));
  }
  return parts.join(" ");
}

/** Today's briefing (stage 6). Records open in the family app, which checks access again. */
export default function BriefingScreen() {
  const { id } = useLocalSearchParams<{ id?: string }>();
  const data = useApi<{ briefing: Briefing | null }>(id ? `/assistant/briefing/?id=${encodeURIComponent(id)}` : "/assistant/briefing/");
  const voice = useVoice();
  const [speaking, setSpeaking] = useState(false);
  const past = useApi<{ briefings: BriefingSummary[] }>("/assistant/briefing/?all=1");
  const b = data.data?.briefing;
  const others = (past.data?.briefings || []).filter((x) => x.id !== b?.id);

  async function readAloud(brief: Briefing) {
    if (!Voice) return;
    setSpeaking(true);
    try {
      await Voice.speak(speechText(briefingWords(brief)), voice.prefs.voice, voice.prefs.speed);
    } catch {
      // Still on screen.
    } finally {
      setSpeaking(false);
    }
  }

  return (
    <Screen back title="Briefing" onRefresh={() => void Promise.all([data.reload(), past.reload()])} refreshing={data.loading}
      lead={b ? formatDate(b.on, { weekday: true }) : undefined}>
      {data.loading && !data.data ? <Skeleton rows={4} /> : data.error ? <ErrorNote message={data.error} onRetry={data.reload} /> : b ? (
        <View>
          {b.summary ? <Body>{b.summary}</Body> : null}
          {voice.status?.ready ? (
            <View style={{ marginTop: 12 }}>
              {speaking
                ? <LinkButton label="Stop reading" onPress={() => { Voice?.stopSpeaking(); setSpeaking(false); }} />
                : <SecondaryButton label="Read it to me" onPress={() => void readAloud(b)} />}
            </View>
          ) : null}
          {b.sections.map((s) => (
            <View key={s.key}>
              <SectionHead title={s.title} />
              {s.items.length ? (
                <Rows>
                  {s.items.map((i, n) => (
                    <Row key={`${s.key}-${n}`} title={i.text}
                      onPress={i.id ? () => void openInFamilyApp({ record: { type: i.type, id: i.id } }) : undefined} />
                  ))}
                </Rows>
              ) : <Meta>{s.empty}</Meta>}
            </View>
          ))}
          <Meta style={{ marginTop: 16 }}>Anything you can no longer see has been left out.</Meta>
          {others.length ? (
            <>
              <SectionHead title="Other days" aside={others.length} />
              <Rows>
                {others.map((x) => (
                  <Row key={x.id} icon={Sun} title={formatDate(x.on, { weekday: true })} meta={briefingLine(x)} strong={false}
                    onPress={() => router.push({ pathname: "/briefing", params: { id: x.id } })} />
                ))}
              </Rows>
              <Meta style={{ marginTop: 6 }}>Kept for 30 days.</Meta>
            </>
          ) : null}
        </View>
      ) : <Empty icon={Sun}>No briefing yet. Turn it on in Settings, under Briefing and reminders.</Empty>}
    </Screen>
  );
}
