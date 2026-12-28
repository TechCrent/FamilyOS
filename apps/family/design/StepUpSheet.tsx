import { useState } from "react";
import { View } from "react-native";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { LinkButton, Meta, PrimaryButton, Sheet, TextField } from "./ui";

/** "Confirm it's you": the password again (and the authenticator code, if set up) before something that hands data out. */
export function StepUpSheet({ open, onDone, onClose }: { open: boolean; onDone: () => Promise<void> | void; onClose: () => void }) {
  const { call } = useSession();
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [working, setWorking] = useState(false);

  async function confirm() {
    setError(null);
    setWorking(true);
    try {
      await call("/auth/step-up/", { method: "POST", body: JSON.stringify({ password, code }) });
      setPassword("");
      setCode("");
      await onDone();
    } catch (err) {
      setError(errorText(err, "Could not confirm it's you."));
    } finally {
      setWorking(false);
    }
  }

  return (
    <Sheet open={open} title="Confirm it's you" onClose={onClose}>
      <Meta style={{ marginBottom: 12 }}>Your sign-in password, and your authenticator code if you use one.</Meta>
      <TextField label="Sign-in password" secureTextEntry autoCapitalize="none" value={password} onChangeText={setPassword} />
      <TextField label="Authenticator code (if set up)" keyboardType="number-pad" value={code} onChangeText={setCode} error={error} />
      <PrimaryButton label="Confirm" disabled={!password} busy={working} onPress={() => void confirm()} />
      <View style={{ marginTop: 8, alignItems: "center" }}>
        <LinkButton label="Cancel" onPress={onClose} />
      </View>
    </Sheet>
  );
}
