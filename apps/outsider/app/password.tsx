import { useState } from "react";
import { View } from "react-native";
import { router } from "expo-router";
import { ErrorNote, Meta, PrimaryButton, Screen, TextField, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";

/** Change your password. Other places you're signed in are signed out. */
export default function PasswordScreen() {
  const { call } = useSession();
  const toast = useToast();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const mismatch = again.length > 0 && next !== again;

  async function save() {
    if (!current || !next || next !== again) return;
    setBusy(true);
    setError(null);
    try {
      await call("/auth/password/change/", { method: "POST", body: JSON.stringify({ current_password: current, new_password: next }) });
      toast("Password changed");
      router.back();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen back title="Change password" bell={false}>
      <View style={{ marginTop: 16 }}>
        <TextField label="Current password" value={current} onChangeText={setCurrent} secureTextEntry autoComplete="password" />
        <TextField label="New password" value={next} onChangeText={setNext} secureTextEntry autoComplete="new-password" hint="At least 12 characters. A few unrelated words work well." />
        <TextField label="New password again" value={again} onChangeText={setAgain} secureTextEntry autoComplete="new-password" error={mismatch ? "The two new passwords don't match." : null} />
        {error ? <View style={{ marginBottom: 12 }}><ErrorNote message={error} /></View> : null}
        <PrimaryButton label="Change password" onPress={() => void save()} busy={busy} disabled={!current || !next || next !== again} />
        <Meta style={{ marginTop: 10 }}>Anywhere else you're signed in will be signed out.</Meta>
      </View>
    </Screen>
  );
}
