import { Voice } from "@/modules/voice";
import type { VoicePrefs } from "./voice";

/** In Live, how long it waits for words before greeting the person (once each time Live starts). */
export const LIVE_GREET_AFTER_MS = 2500;

export function greetingWords(name: string): [string, string] {
  const h = new Date().getHours();
  const part = h < 12 ? "morning" : h < 18 ? "afternoon" : "evening";
  return [`Good ${part}${name ? `, ${name}` : ""}.`, "How can I help you?"];
}

/** Live is a conversation, so it opens like one, not with the text mode's greeting. */
export function liveGreetingWords(name: string): [string, string] {
  return [`Hey${name ? ` ${name}` : ""}, I'm here.`, "What's on your mind?"];
}

/** Greets by name: two sentences with a real pause between them. `gone` stops it half way. */
export async function greetAloud([hello, offer]: [string, string], prefs: Pick<VoicePrefs, "voice" | "speed">, gone: () => boolean) {
  try {
    await Voice?.speak(hello, prefs.voice, prefs.speed);
    if (gone()) return;
    await new Promise((r) => setTimeout(r, 350));
    if (gone()) return;
    await Voice?.speak(offer, prefs.voice, prefs.speed);
  } catch {
    // Not spoken: it simply listens again.
  }
}
