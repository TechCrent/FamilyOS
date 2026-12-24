import { useState } from "react";
import { View } from "react-native";
import { Body, Card, ErrorNote, Facts, Meta, PrimaryButton, Screen, SecondaryButton, TextField, Title, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";

/**
 * Taking over the family console, for the successor who was told it is waiting for them. Nobody else learns anything here: every refusal
 * reads the same. Taking over makes a separate console account; this app's account
 * stays a family account. Declining passes it to the next in line.
 */
export default function ConsoleOfficeScreen() {
  const { call } = useSession();
  const toast = useToast();
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState<"take" | "decline" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<{ console_username: string; console_password: string } | null>(null);
  const [declined, setDeclined] = useState(false);

  async function act(kind: "take" | "decline") {
    setBusy(kind);
    setError(null);
    try {
      if (kind === "take") {
        setCreated(await call("/auth/console/transfer/", { method: "POST", body: JSON.stringify({ password }) }));
      } else {
        await call("/auth/console/decline/", { method: "POST", body: JSON.stringify({ password }) });
        setDeclined(true);
        toast("Declined. The next in line will be told.");
      }
      setPassword("");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(null);
    }
  }

  return (
    <Screen back title="Family console">
      {created ? (
        <Card>
          <View style={{ padding: 16, gap: 12 }}>
            <Title size={20}>The console is yours</Title>
            <Body>Sign in to the console on a computer with these details. Write the password down now: it is shown only once.</Body>
            <Facts items={[["Username", created.console_username], ["Password", created.console_password]]} />
            <Meta>Your family app account is unchanged. You still vote and take part as a member.</Meta>
          </View>
        </Card>
      ) : declined ? (
        <Body>You declined. Nothing else is needed from you.</Body>
      ) : (
        <View style={{ gap: 14 }}>
          <Body>
            If you were told the family console is waiting for you, confirm with your password to take it over, or decline so the
            next person in line is asked.
          </Body>
          <TextField label="Your password" value={password} onChangeText={setPassword} secureTextEntry />
          {error ? <ErrorNote message={error} /> : null}
          <PrimaryButton label="Take over the console" busy={busy === "take"} disabled={!password || busy !== null} onPress={() => void act("take")} />
          <SecondaryButton label="Decline" danger disabled={!password || busy !== null} onPress={() => void act("decline")} />
        </View>
      )}
    </Screen>
  );
}
