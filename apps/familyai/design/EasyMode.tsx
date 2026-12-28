import { useState } from "react";
import { View } from "react-native";
import { Check, Circle } from "lucide-react-native";
import { errorText } from "@/lib/api";
import type { AssistantStatus } from "@/lib/assistant";
import { useCallsOn } from "@/lib/callsPhone";
import { useEasySteps } from "@/lib/easy";
import { useNotificationPrefs } from "@/lib/notificationsPhone";
import { useSession } from "@/lib/session";
import { useTextPrefs } from "@/lib/textsPhone";
import { useApi } from "@/lib/useApi";
import { useAppPrefs } from "@/lib/useAppsPhone";
import { Body, ErrorNote, Group, GroupItem, Meta, PrimaryButton, SectionHead, Skeleton, useToast } from "./ui";
import { Fact, Setting } from "./SettingsKit";
import { Pop, Rise } from "./anim";
import { useTheme } from "./theme";

/** Settings, "Easy mode" (ADR 0005 C64): one switch that turns everything on and walks through Android's own
 * permissions, for someone who doesn't want to read or set things up. Banks and password apps stay off (C63). */
export function EasyMode() {
  const { call } = useSession();
  const { colors } = useTheme();
  const toast = useToast();
  const me = useApi<AssistantStatus>("/assistant/status/");
  const texts = useTextPrefs();
  const calls = useCallsOn();
  const notes = useNotificationPrefs();
  const apps = useAppPrefs();
  const { steps, allow } = useEasySteps();
  const [busy, setBusy] = useState(false);
  const on = Boolean(me.data?.easy_mode);

  async function turn(next: boolean) {
    setBusy(true);
    try {
      await call("/assistant/me/", { method: "PUT", body: JSON.stringify({ easy_mode: next }) });
      if (next) {
        await texts.setPrefs({ enabled: true, blocked: texts.prefs?.blocked || [] });
        await calls.setOn(true);
        await apps.setPrefs({ enabled: true, blocked: [] });
        await notes.turn(true);
      } else toast("Easy mode is off. What it can use stays on until you turn it off in Settings.");
      await me.reload();
    } catch (err) {
      toast(errorText(err, "That didn't work. Try again."));
    } finally {
      setBusy(false);
    }
  }

  if (me.loading && !me.data) return <Skeleton rows={3} />;
  if (!me.data) return <ErrorNote message={me.error || "That didn't load."} onRetry={me.reload} />;
  const left = (steps || []).filter((s) => !s.done);
  const next = left[0];
  return (
    <View>
      <Group>
        <Setting label="Easy mode" value={on} disabled={busy} onChange={(v) => void turn(v)}
          short={on ? "What you ask for is done straight away." : "Sets everything up for you."}
          more={<>
            <Fact>It can use your texts, calls, notifications and apps. Never bank or password apps.</Fact>
            <Fact>No cards to confirm, and it presses Send or Call for you. A family message can be undone.</Fact>
            <Fact>Money, sharing and removing ask for your fingerprint.</Fact>
            <Fact>If it read messages, texts or web pages to answer you, it still asks first.</Fact>
          </>} />
      </Group>
      {on && steps ? (
        <Rise from={10}><View style={{ marginTop: 12, gap: 12 }}>
          <SectionHead title={next ? `${steps.length - left.length} of ${steps.length} done` : "All set"} />
          <Group>
            {steps.map((s) => (
              <GroupItem key={s.id}>
                <View accessible accessibilityLabel={`${s.title}, ${s.done ? "done" : "not done yet"}`} style={{ flexDirection: "row", alignItems: "center", gap: 14 }}>
                  {s.done ? <Pop><Check size={22} color={colors.accent} /></Pop> : <Circle size={22} color={colors["text-muted"]} />}
                  <View style={{ flex: 1 }}>
                    <Body style={{ fontWeight: "600" }}>{s.title}</Body>
                    {s.id === next?.id ? <Meta>{s.why}</Meta> : null}
                  </View>
                </View>
              </GroupItem>
            ))}
          </Group>
          {next ? <PrimaryButton label={steps.length === left.length ? "Start" : "Next"}
            onPress={() => void allow(next.id).catch(() => toast("Android's settings didn't open."))} /> : null}
        </View></Rise>
      ) : null}
    </View>
  );
}
