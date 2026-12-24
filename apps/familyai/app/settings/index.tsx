import { useCallback, useState } from "react";
import { View } from "react-native";
import { router, useFocusEffect } from "expo-router";
import { AudioLines, Compass, Feather, Bell, BellRing, Brain, Ear, MessageSquare, Phone, ShieldCheck, Smartphone, Trash2, Unlink, CircleArrowUp } from "lucide-react-native";
import { ActionSheet, Group, Row, Rows, Screen, SectionHead, useToast } from "@/design/ui";
import { Setting } from "@/design/SettingsKit";
import { TourTarget } from "@/design/Tour";
import { UsageStrip } from "@/design/UsageStrip";
import { Rise } from "@/design/anim";
import { useStatusBar, statusBarAvailable } from "@/lib/statusBar";
import type { MyUsage } from "@/lib/assistant";
import { errorText } from "@/lib/api";
import { callsAvailable, useCallsOn } from "@/lib/callsPhone";
import { openInFamilyApp } from "@/lib/navigation";
import { useNotificationPrefs } from "@/lib/notificationsPhone";
import type { AssistantStatus } from "@/lib/assistant";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { installedVersion, updatesAvailable } from "@/lib/updates";
import { textsAvailable, useTextPrefs } from "@/lib/textsPhone";
import { appsAvailable, useAppPrefs } from "@/lib/useAppsPhone";
import { useVoice, VOICE_CHOICES } from "@/lib/voice";
import { useWake, wakeAvailable } from "@/lib/wake";

const onOff = (on: boolean) => (on ? "On" : "Off");

/** Settings: grouped rows showing how each area is set; each opens its own page (like Gemini). */
export default function SettingsScreen() {
  const { call, unlink } = useSession();
  const toast = useToast();
  const voice = useVoice();
  const wake = useWake();
  const texts = useTextPrefs();
  const calls = useCallsOn();
  const notes = useNotificationPrefs();
  const apps = useAppPrefs();
  const me = useApi<AssistantStatus>("/assistant/status/");
  useFocusEffect(useCallback(() => { void me.reload(); }, [me.reload]));  // eslint-disable-line react-hooks/exhaustive-deps
  const usage = useApi<MyUsage>("/assistant/usage/me/");
  const bar = useStatusBar();
  useFocusEffect(useCallback(() => { void usage.reload(); }, [usage.reload]));  // eslint-disable-line react-hooks/exhaustive-deps
  const [confirm, setConfirm] = useState<"delete" | "unlink" | null>(null);

  async function deleteQuestions() {
    try {
      await call("/assistant/conversations/", { method: "DELETE" });
      toast("All your questions are deleted.");
    } catch (err) {
      toast(errorText(err));
    }
  }

  const voiceState = voice.progress !== null ? "Downloading…"
    : !voice.status?.ready ? "Voice files not downloaded"
    : VOICE_CHOICES.find((v) => v.id === String(voice.prefs.voice))?.label;

  return (
    <Screen back title="Settings">
      <Rise from={10}><TourTarget id="settings.usage"><UsageStrip usage={usage.data} /></TourTarget></Rise>

      {voice.available ? (
        <>
          <SectionHead title="Talking" />
          <TourTarget id="settings.talking"><Rows>
            <Row icon={AudioLines} title="Voice" meta={voiceState} onPress={() => router.push("/settings/voice")} />
            {wakeAvailable() && wake.prefs ? (
              <Row icon={Ear} title="Wake word" meta={onOff(wake.prefs.enabled)} onPress={() => router.push("/settings/wake")} />
            ) : null}
          </Rows></TourTarget>
        </>
      ) : null}

      <SectionHead title="What it can use" />
      <TourTarget id="settings.use"><Rows>
        {texts.prefs && textsAvailable() ? (
          <Row icon={MessageSquare} title="Your texts" meta={onOff(texts.prefs.enabled)} onPress={() => router.push("/settings/texts")} />
        ) : null}
        {calls.on !== null && callsAvailable() ? (
          <Row icon={Phone} title="Your calls" meta={onOff(calls.on)} onPress={() => router.push("/settings/calls")} />
        ) : null}
        {notes.prefs ? (
          <Row icon={Bell} title="Your notifications" onPress={() => router.push("/settings/notifications")}
            meta={!notes.prefs.enabled ? "Off" : !notes.access ? "Not allowed in Android yet" : `On, ${notes.prefs.apps.length} ${notes.prefs.apps.length === 1 ? "app" : "apps"}`} />
        ) : null}
        {apps.prefs && appsAvailable() ? (
          <Row icon={Smartphone} title="Use other apps" meta={onOff(apps.prefs.enabled)} onPress={() => router.push("/settings/apps")} />
        ) : null}
      </Rows></TourTarget>

      <SectionHead title="Helping you" />
      <TourTarget id="settings.helping"><Rows>
        <Row icon={Feather} title="Easy mode" meta={me.data?.easy_mode ? "On" : "Off"} onPress={() => router.push("/settings/easy")} />
        <Row icon={Brain} title="Memory" onPress={() => router.push("/memory")} />
        <Row icon={BellRing} title="Briefing and reminders" onPress={() => router.push("/proactive")} />
      </Rows></TourTarget>

      {statusBarAvailable() && bar.on !== null ? (
        <>
          <SectionHead title="On this phone" />
          <TourTarget id="settings.phone"><Group>
            <Setting label="Always in the notification bar" value={bar.on} onChange={(v) => void bar.turn(v)}
              short={bar.on ? "Tap it to open FamilyAI." : "Off."} />
          </Group></TourTarget>
        </>
      ) : null}

      <SectionHead title="Account" />
      <TourTarget id="settings.account"><Rows>
        <Row icon={ShieldCheck} title="What FamilyAI may do" meta="Set in the family app"
          onPress={() => void openInFamilyApp({ area: "assistant" }).then((ok) => { if (!ok) toast("That didn't open. Try again."); })} />
        <Row icon={Compass} title="Tutorial" meta="A quick look around" onPress={() => router.push("/settings/tutorial")} />
        {updatesAvailable() ? <Row icon={CircleArrowUp} title="App update" meta={`Version ${installedVersion()?.name || ""}`} onPress={() => router.push("/settings/update")} /> : null}
        <Row icon={Trash2} danger title="Delete all my questions" meta="Kept 30 days, only for you" onPress={() => setConfirm("delete")} />
        <Row icon={Unlink} danger title="Unlink FamilyAI" onPress={() => setConfirm("unlink")} />
      </Rows></TourTarget>
      <View style={{ height: 8 }} />

      <ActionSheet open={Boolean(confirm)} title={confirm === "unlink" ? "Unlink FamilyAI?" : "Delete all your questions?"}
        actions={confirm ? [{ label: confirm === "unlink" ? "Unlink" : "Delete", destructive: true,
          onPress: () => void (confirm === "unlink" ? unlink() : deleteQuestions()) }] : []}
        onClose={() => setConfirm(null)} />
    </Screen>
  );
}
