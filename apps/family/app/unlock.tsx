import { useState } from "react";
import { ScrollView, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useTheme } from "@/design/theme";
import { Body, LinkButton, Mark, PrimaryButton, TextField, Title } from "@/design/ui";
import { Appear } from "@/design/Motion";

/** The server locked the session after inactivity. Protected screens stay hidden until the password is given again. */
export default function UnlockScreen() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const { session, call, unlocked, signOut } = useSession();
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function unlock() {
    if (!password) return;
    setBusy(true);
    setError(null);
    try {
      await call("/auth/reauthenticate/", { method: "POST", body: JSON.stringify({ password }) });
      setPassword("");
      unlocked();
    } catch (err) {
      setError(errorText(err, "Unlock failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <ScrollView
      keyboardShouldPersistTaps="handled"
      style={{ backgroundColor: colors.bg }}
      contentContainerStyle={{ flexGrow: 1, justifyContent: "center", paddingHorizontal: 24, paddingTop: insets.top + 24, paddingBottom: insets.bottom + 24 }}
    >
      <Appear style={{ marginBottom: 32 }}>
        <Mark size={64} />
      </Appear>
      <Title size={34}>Locked</Title>
      <Body tone="secondary" style={{ fontSize: 16, lineHeight: 24, marginTop: 10, marginBottom: 28 }}>
        {`Your session locked after a while without use. Enter the password for ${session?.username || "your account"} to carry on.`}
      </Body>
      <TextField label="Password" value={password} onChangeText={setPassword} secureTextEntry autoComplete="password" returnKeyType="go" onSubmitEditing={unlock} error={error} />
      <PrimaryButton label="Unlock" onPress={unlock} busy={busy} disabled={!password} />
      <View style={{ marginTop: 12, alignItems: "flex-start" }}>
        <LinkButton label="Sign out" onPress={() => void signOut()} />
      </View>
    </ScrollView>
  );
}
