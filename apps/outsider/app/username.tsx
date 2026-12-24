import { useState } from "react";
import { View } from "react-native";
import { router } from "expo-router";
import { ErrorNote, Meta, PrimaryButton, Screen, TextField, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

/** Change your username, once a month. */
export default function UsernameScreen() {
  const { call, renamed, session } = useSession();
  const toast = useToast();
  const me = useApi<{ username_change_from: string | null }>("/auth/session/");
  const from = me.data?.username_change_from || null;
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    if (!username.trim() || !password) return;
    setBusy(true);
    setError(null);
    try {
      const out = await call<{ username: string; former_usernames: string[] }>("/auth/username/change/", {
        method: "POST", body: JSON.stringify({ username, password }),
      });
      await renamed(out);
      toast(`Your username is now ${out.username}`);
      router.back();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen back title="Change username" bell={false}>
      <View style={{ marginTop: 16 }}>
        <Meta style={{ marginBottom: 14 }}>{`Your username is ${session?.username || ""}.`}</Meta>
        <TextField label="New username" value={username} onChangeText={setUsername} autoCapitalize="none" autoCorrect={false} autoComplete="username-new" hint="3 to 30 letters, numbers, dots, dashes or underscores." />
        <TextField label="Your password" value={password} onChangeText={setPassword} secureTextEntry autoComplete="password" />
        {error ? <View style={{ marginBottom: 12 }}><ErrorNote message={error} /></View> : null}
        <PrimaryButton label="Change username" onPress={() => void save()} busy={busy} disabled={Boolean(from) || !username.trim() || !password} />
        <Meta style={{ marginTop: 10 }}>{from ? `You can change it again on ${formatDate(from)}.` : "You can change it once a month."}</Meta>
      </View>
    </Screen>
  );
}
