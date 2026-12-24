import { useCallback, useEffect, useRef, useState } from "react";
import { View } from "react-native";
import { Check } from "lucide-react-native";
import { useSession } from "@/lib/session";
import { Pop, Rise, Shimmer } from "./anim";
import { FONT } from "./fonts";
import { useTheme } from "./theme";
import { Meta } from "./ui";

const EVERY_MS = 700;

/** While a question is worked on: polls what the assistant is doing ("Checking the calendar"...). */
export function useProgress() {
  const { call } = useSession();
  const [notes, setNotes] = useState<string[]>([]);
  const id = useRef<string | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  const stop = useCallback(() => {
    if (timer.current) clearInterval(timer.current);
    timer.current = null;
    id.current = null;
    setNotes([]);
  }, []);

  const start = useCallback(() => {
    stop();
    const pid = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
    id.current = pid;
    timer.current = setInterval(() => {
      void call<{ notes: string[] }>(`/assistant/progress/${pid}/`).then((r) => {
        if (id.current === pid && r?.notes) setNotes(r.notes);
      }).catch(() => undefined);
    }, EVERY_MS);
    return pid;
  }, [call, stop]);

  useEffect(() => stop, [stop]);
  return { notes, start, stop };
}

/** The last few steps: done ones dimmed with a tick, the current one with light passing along it (like Gemini). */
export function WorkingNotes({ notes }: { notes: string[] }) {
  const { colors } = useTheme();
  const from = Math.max(0, notes.length - 4);
  const shown = notes.length ? notes.slice(from) : ["Thinking"];
  return (
    <View accessibilityLiveRegion="polite" style={{ marginTop: 10, gap: 6 }}>
      {shown.map((n, i) => {
        const text = n.replace(/[.…]+$/, "");
        return (
          <Rise key={`${from + i}-${n}`} from={8}>
            {i === shown.length - 1 ? (
              <Shimmer text={text} style={{ color: colors.text, fontFamily: FONT.body, fontSize: 16, lineHeight: 22 }} />
            ) : (
              <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
                <Pop><Check size={15} color={colors.accent} strokeWidth={2.4} /></Pop>
                <Meta style={{ flex: 1 }}>{text}</Meta>
              </View>
            )}
          </Rise>
        );
      })}
    </View>
  );
}
