import { useState } from "react";
import { View } from "react-native";
import { errorText } from "@/lib/api";
import type { KeptQuestion } from "@/lib/assistant";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { Body, Group, GroupItem, LinkButton, Meta, PrimaryButton, SecondaryButton, TextField, useToast } from "./ui";

/** Keeps a question until usage refreshes, with a notification then (ADR 0005 C67). */
function useKeep() {
  const { call } = useSession();
  const toast = useToast();
  const [kept, setKept] = useState<KeptQuestion | null>(null);
  const [busy, setBusy] = useState(false);
  async function keep(question: string) {
    if (busy) return;
    setBusy(true);
    try {
      setKept(await call<KeptQuestion>("/assistant/usage/later/", { method: "POST", body: JSON.stringify({ question }) }));
    } catch (err) {
      toast(errorText(err, "The reminder wasn't set. Try again."));
    } finally {
      setBusy(false);
    }
  }
  return { kept, busy, keep };
}

const when = (k: KeptQuestion) => `You'll be reminded on ${formatDateTime(k.remind_at)}.`;

/** Under an answer that said the request won't fit in what's left. */
export function LaterButton({ label, question }: { label: string; question: string }) {
  const { kept, keep } = useKeep();
  return kept ? <Meta>{when(kept)}</Meta> : <LinkButton label={label} onPress={() => void keep(question)} />;
}

/** When nothing is left: asking has stopped, but a question can still be kept. */
export function LaterForm() {
  const { kept, busy, keep } = useKeep();
  const [question, setQuestion] = useState("");
  if (kept) return <Body style={{ textAlign: "center" }}>{when(kept)}</Body>;
  return (
    <View style={{ alignSelf: "stretch", gap: 12 }}>
      <TextField label="What do you want to ask?" value={question} onChangeText={setQuestion} maxLength={1000} multiline />
      <PrimaryButton label="Remind me when it refreshes" busy={busy} disabled={question.trim().length < 3} onPress={() => void keep(question)} />
    </View>
  );
}

/** Home, once usage has refreshed: the questions that were waiting. */
export function KeptQuestions({ items, onAsk, onRemove }: {
  items: KeptQuestion[]; onAsk: (k: KeptQuestion) => void; onRemove: (k: KeptQuestion) => void;
}) {
  if (!items.length) return null;
  return (
    <View style={{ marginBottom: 12 }}>
      <Meta style={{ paddingHorizontal: 16, marginBottom: 6 }}>Your usage has refreshed. You wanted to ask:</Meta>
      <Group>
        {items.map((k) => (
          <GroupItem key={k.id}>
            <Body>{k.question}</Body>
            <View style={{ flexDirection: "row", gap: 10 }}>
              <SecondaryButton label="Ask now" onPress={() => onAsk(k)} />
              <LinkButton label="Remove" onPress={() => onRemove(k)} />
            </View>
          </GroupItem>
        ))}
      </Group>
    </View>
  );
}
