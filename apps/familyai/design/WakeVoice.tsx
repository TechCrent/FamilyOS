import { useState } from "react";
import { View } from "react-native";
import { Voice } from "@/modules/voice";
import { useVoice } from "@/lib/voice";
import { useWake, wakeAvailable } from "@/lib/wake";
import { Meta, LinkButton, PrimaryButton, SectionHead, useToast } from "./ui";
import { Fact, Learn } from "./SettingsKit";
import { Pop } from "./anim";

const MAX_SAMPLES = 12;

/** Settings, "Your voice": teach the wake word how you say it, so only you wake FamilyAI. */
export function WakeVoice() {
  const v = useVoice();
  const w = useWake();
  const toast = useToast();
  const [recording, setRecording] = useState(false);
  const [speakNow, setSpeakNow] = useState(false); // the microphone is on: say it
  if (!wakeAvailable() || !w.prefs || !v.available) return null;
  const count = w.status?.voice_samples || 0;

  async function sample() {
    setRecording(true);
    setSpeakNow(false);
    const sub = Voice?.addListener?.("onReady", () => setSpeakNow(true));
    try {
      const n = await w.addSample();
      toast(n === 5 ? "Saved. Only your voice wakes FamilyAI now." : n > 5 ? `Got it (${n}). It knows you better now.` : `Got it (${n} of 5). Say it again.`);
    } catch (err) {
      toast((err as { message?: string }).message || "That didn't work. Try again.");
    } finally {
      sub?.remove();
      setSpeakNow(false);
      setRecording(false);
    }
  }

  return (
    <View style={{ gap: 14 }}>
      <Meta>{w.status?.voice_set
        ? "Only your voice wakes FamilyAI."
        : count ? `${count} of 5 recordings. Keep going.` : "Say \u201cFamilyAI\u201d 5 times so only your voice wakes it."}</Meta>
      {w.status?.voice_set ? <Pop><Meta>{`${count} recordings saved.`}</Meta></Pop> : null}
      {count < MAX_SAMPLES ? (
        <PrimaryButton label={recording ? (speakNow ? "Say \u201cFamilyAI\u201d now" : "Getting ready…") : (count ? "Record another" : "Record my voice")}
          busy={recording} onPress={() => void sample()} />
      ) : null}
      {count ? <LinkButton label="Forget my voice" danger onPress={w.forgetVoice} /> : null}
      <Learn>
        <Fact>Only a voice print (numbers, not sound) is kept, on this phone.</Fact>
        <Fact>The first time downloads a file of about {Math.round((w.status?.voice_bytes || 0) / 1e6)} MB.</Fact>
        <Fact>A recording of your voice could still wake it, so FamilyAI&apos;s own lock still applies.</Fact>
        <Fact>More recordings (up to 12), said quietly, quickly or from further away, make it surer.</Fact>
      </Learn>
      {w.status?.events?.length ? (
        <>
          <SectionHead title="Recently" />
          {w.status.events.map((e) => <Meta key={e}>{describe(e)}</Meta>)}
        </>
      ) : null}
    </View>
  );
}

/** "<ms> heard" or "<ms> nomatch 0.31" as a plain line. */
function describe(e: string) {
  const [ms, what] = e.split(" ");
  const when = new Date(Number(ms)).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" });
  return what === "heard" ? `${when}: heard you and opened` : `${when}: heard the name, but not your voice`;
}
