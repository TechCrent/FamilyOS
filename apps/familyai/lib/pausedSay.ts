import { Voice } from "@/modules/voice";

/** What voice, the wake word and Live say, instead of listening, while the server is switched off. */
export const PAUSED_SPOKEN = "FamilyAI is paused for now. Please try again later.";

/** Says it aloud when the voice is ready; always safe to call. */
export async function sayPaused(prefs: { voice: number; speed: number }, voiceReady: boolean) {
  if (!Voice || !voiceReady) return;
  await Voice.speak(PAUSED_SPOKEN, prefs.voice, prefs.speed)?.catch(() => undefined);
}
