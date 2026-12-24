import { useState } from "react";
import { View } from "react-native";
import { Voice } from "@/modules/voice";
import { speechText } from "@/lib/speech";
import { megabytes, SPEEDS, useVoice, VOICE_CHOICES } from "@/lib/voice";
import { useTheme } from "./theme";
import { ActionSheet, Dropdown, Group, LinkButton, Meta, PrimaryButton, SecondaryButton, SectionHead, Segmented, useToast } from "./ui";
import { Fact, Learn, Setting } from "./SettingsKit";

const SAMPLE = "Hello. This is how FamilyAI will read your answers.";

/** Voice in Settings (stage 3E): download the voice files, choose a voice and speed, or delete the files. */
export function VoiceSettings() {
  const { colors } = useTheme();
  const toast = useToast();
  const v = useVoice();
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [playing, setPlaying] = useState(false);
  if (!v.available) return null;
  const ready = Boolean(v.status?.ready);

  async function download() {
    try {
      await v.download();
      toast("Voice is ready.");
    } catch (err) {
      const e = err as { code?: string; message?: string };
      if (e.code !== "ERR_CANCELLED") toast(e.message || "The voice files didn't download. Try again.");
    }
  }

  async function sample() {
    if (!Voice) return;
    setPlaying(true);
    try {
      await Voice.speak(speechText(SAMPLE), v.prefs.voice, v.prefs.speed);
    } catch (err) {
      toast((err as { message?: string }).message || "The sample couldn't be played.");
    } finally {
      setPlaying(false);
    }
  }

  return (
    <>
      {v.progress !== null ? (
        <View style={{ gap: 10 }}>
          <Meta>{`Downloading the voice files… ${Math.round(v.progress * 100)}%`}</Meta>
          <View accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: 100, now: Math.round(v.progress * 100) }}
            style={{ height: 6, borderRadius: 3, backgroundColor: colors["surface-2"], overflow: "hidden" }}>
            <View style={{ width: `${Math.round(v.progress * 100)}%`, height: 6, backgroundColor: colors.accent }} />
          </View>
          <LinkButton label="Cancel" onPress={v.cancelDownload} />
        </View>
      ) : !ready ? (
        <View style={{ gap: 12 }}>
          <Meta>{`Download the voice files once (about ${megabytes(v.status?.download_bytes || 0)}).`}</Meta>
          <Learn><Fact>They stay on this phone: what you say is turned into text here, and answers are spoken here.</Fact></Learn>
          <PrimaryButton label="Download voice files" onPress={() => void download()} />
        </View>
      ) : (
        <View style={{ gap: 12 }}>
          <Group>
            <Setting label="Speak replies" value={v.prefs.speak} onChange={(speak) => v.setPrefs({ speak })}
              short="Answers are read aloud when you ask by voice." />
          </Group>
          <SectionHead title="How it sounds" />
          <Dropdown label="Voice" value={String(v.prefs.voice)} options={VOICE_CHOICES}
            onChange={(id) => v.setPrefs({ voice: Number(id) })} />
          <Segmented label="Speed" value={String(v.prefs.speed)} options={SPEEDS.map((s) => ({ id: s.id, label: s.label }))}
            onChange={(id) => v.setPrefs({ speed: Number(id) })} />
          {playing ? (
            <SecondaryButton label="Stop the sample" onPress={() => { Voice?.stopSpeaking(); setPlaying(false); }} />
          ) : (
            <SecondaryButton label="Play a sample" onPress={() => void sample()} />
          )}
          <SectionHead title="Voice files" />
          <Meta style={{ paddingHorizontal: 16 }}>{`Voice files on this phone: ${megabytes(v.status?.bytes_on_phone || 0)}.`}</Meta>
          <SecondaryButton label="Delete voice files" danger onPress={() => setConfirmDelete(true)} />
        </View>
      )}
      <ActionSheet open={confirmDelete} title="Delete the voice files?"
        actions={[{ label: "Delete", destructive: true, onPress: () => void v.deleteFiles().then(() => toast("Voice files deleted.")) }]}
        onClose={() => setConfirmDelete(false)} />
    </>
  );
}
