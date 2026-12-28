import { useState } from "react";
import { View } from "react-native";
import { errorText } from "@/lib/api";
import { confirmWithPasskey } from "@/lib/passkey";
import { useSession } from "@/lib/session";
import { WebEntry } from "@/design/WebEntry";
import { Body, LinkButton, PrimaryButton, Title } from "@/design/ui";

/** Locked after a while without use. The passkey opens it again. */
export default function UnlockScreen() {
  const { session, call, unlocked, signOut } = useSession();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function unlock() {
    setBusy(true);
    setError(null);
    try {
      await confirmWithPasskey(call);
      unlocked();
    } catch (err) {
      setError(errorText(err, "That didn't work. Try again."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <WebEntry>
      <Title size={26}>Locked</Title>
      <Body tone="secondary">{`Use your passkey to carry on as ${session?.username || "yourself"}.`}</Body>
      {error ? <Body tone="danger">{error}</Body> : null}
      <PrimaryButton label="Unlock" onPress={() => void unlock()} busy={busy} />
      <View style={{ alignItems: "flex-start" }}>
        <LinkButton label="Sign out" onPress={() => void signOut()} />
      </View>
    </WebEntry>
  );
}
