import { useEffect, useRef, useState } from "react";
import { View } from "react-native";
import { errorText } from "@/lib/api";
import { setPasskeyAsker, type Question } from "@/lib/passkeyAsk.web";
import { Body, PrimaryButton, SecondaryButton, Sheet, Title } from "./ui";

type Open = Question & { done: () => void; refused: (reason: Error) => void };

/** Asks for the passkey before money, votes, approvals and private things. Pressing the button lets the browser show its
 *  own passkey window, which Safari only allows right after a press. */
export function PasskeyAsk() {
  const [waiting, setWaiting] = useState<Open[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const all = useRef(waiting);
  all.current = waiting;
  const now = waiting[0];

  useEffect(() => {
    setPasskeyAsker((question) => new Promise<void>((done, refused) => setWaiting((list) => [...list, { ...question, done, refused }])));
    return () => {
      setPasskeyAsker(null);
      all.current.forEach((q) => q.refused(new Error("Not confirmed.")));
    };
  }, []);

  function next() {
    setError(null);
    setWaiting((list) => list.slice(1));
  }

  async function use() {
    if (!now) return;
    setBusy(true);
    setError(null);
    try {
      await now.use();
      now.done();
      next();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  function cancel() {
    now?.refused(new Error("Not confirmed."));
    next();
  }

  // Made only when asked for: a browser puts each sheet above the ones made before it, and this one must be above any form.
  if (!now) return null;
  return (
    <Sheet open title="Confirm it's you" onClose={cancel}>
      <View style={{ gap: 14, paddingBottom: 8 }}>
        <Body tone="secondary">{now.words}</Body>
        {now.amount ? <Title size={24}>{now.amount}</Title> : null}
        {error ? <Body tone="danger">{error}</Body> : null}
        <PrimaryButton label="Use my passkey" onPress={() => void use()} busy={busy} />
        <SecondaryButton label="Cancel" onPress={cancel} />
      </View>
    </Sheet>
  );
}
