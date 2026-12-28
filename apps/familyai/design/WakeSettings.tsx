import { View } from "react-native";
import { Fingerprint, MousePointerClick } from "lucide-react-native";
import { Voice } from "@/modules/voice";
import { useVoice } from "@/lib/voice";
import { useWake, wakeAvailable } from "@/lib/wake";
import { router } from "expo-router";
import { Group, Meta, Row, Rows, SectionHead, Segmented, useToast } from "./ui";
import { Blocked, Fact, Setting } from "./SettingsKit";
import { Rise } from "./anim";

const LEVELS = [
  { id: "0", label: "Lower" },
  { id: "1", label: "Normal" },
  { id: "2", label: "Higher" },
];

/** Settings, "Wake word" (stage 7d): say "FamilyAI" to start talking. Off by default. Buttons and Your voice have their own pages. */
export function WakeSettings() {
  const v = useVoice();
  const w = useWake();
  const toast = useToast();
  if (!wakeAvailable() || !w.prefs || !v.available) return null;
  const voiceReady = Boolean(v.status?.ready);

  async function toggle(on: boolean) {
    try {
      await w.setOn(on);
      if (on) toast("Say \u201cFamilyAI\u201d to start talking.");
    } catch (err) {
      toast((err as { message?: string }).message || "The wake word couldn't start. Try again.");
    }
  }

  return (
    <View style={{ gap: 14 }}>
      {!voiceReady ? (
        <Meta>Download the voice files in Settings, Voice first.</Meta>
      ) : w.progress !== null ? (
        <Meta>{`Getting the wake word ready… ${Math.round(w.progress * 100)}%`}</Meta>
      ) : (
        <>
          <Group>
            <Setting label={"Start when I say \u201cFamilyAI\u201d"} value={w.prefs.enabled} onChange={(on) => void toggle(on)}
              short={w.prefs.enabled ? "Listening on this phone." : "Off. Turning it on downloads about 18 MB once."}
              more={<>
                <Fact>Listening happens only on this phone, and stops while it&apos;s locked or the screen is off. Nothing is kept or sent until you say it.</Fact>
                <Fact>A notification and Android&apos;s green dot show while it listens. Tap Pause there to stop until you next open FamilyAI.</Fact>
              </>} />
          </Group>
          {w.prefs.enabled ? (
            <Rise from={10}>
              <View style={{ gap: 14 }}>
                {w.status && !w.status.running ? <Meta>Paused. It starts again when you open FamilyAI.</Meta> : null}
                {w.status && !w.status.can_open ? (
                  <Blocked text="Allow popping up over other apps" label="Allow popping up" onFix={() => Voice?.openOverlaySettings()} />
                ) : null}
                {w.status && !w.status.unrestricted ? (
                  <Blocked text="Let it run in the background" label="Allow it" onFix={() => Voice?.askUnrestricted()} />
                ) : null}
                <SectionHead title="How easily it wakes" />
                <Segmented label="How easily it wakes" value={String(w.prefs.sensitivity)} options={LEVELS}
                  onChange={(id) => void w.setSensitivity(Number(id) as 0 | 1 | 2)} />
                <Meta>Lower if it wakes by mistake. Higher if it misses you.</Meta>
                <Rows>
                  <Row icon={MousePointerClick} title="Buttons" meta={w.status?.buttons ? "On" : "Off"} onPress={() => router.push("/settings/wake-buttons")} />
                  <Row icon={Fingerprint} title="Your voice" meta={w.status?.voice_set ? "Only your voice wakes it" : "Anyone's voice wakes it"}
                    onPress={() => router.push("/settings/wake-voice")} />
                </Rows>
              </View>
            </Rise>
          ) : null}
        </>
      )}
    </View>
  );
}
