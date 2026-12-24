import { useState } from "react";
import { Linking, View } from "react-native";
import * as Clipboard from "expo-clipboard";
import { router } from "expo-router";
import { Body, Card, ErrorNote, Meta, PrimaryButton, Screen, SecondaryButton, TextField, Title, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type Mfa = { totp_enabled: boolean; totp_pending_confirmation: boolean; recovery_codes_remaining: number };

/**
 * Turning on two-step sign-in (copied from the family app, where it is required for every adult: after the deadline, this is the only screen that works until it's on.
 *
 * 1. Your password. 2. Add the key to an authenticator app (opened directly when the phone
 * has one). 3. Type the code it shows. 4. Save the backup codes, shown once.
 */
export default function TwoStepScreen() {
  const { call, signOut } = useSession();
  const toast = useToast();
  const status = useApi<Mfa>("/auth/mfa/");
  const [password, setPassword] = useState("");
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function begin() {
    setBusy(true);
    setError(null);
    try {
      setSetup(await call("/auth/mfa/totp/setup/", { method: "POST", body: JSON.stringify({ password }) }));
      setPassword("");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      const result = await call<{ recovery_codes: string[] }>("/auth/mfa/totp/confirm/", { method: "POST", body: JSON.stringify({ code: code.trim() }) });
      setCodes(result.recovery_codes);
      toast("Two-step sign-in is on");
      void status.refresh();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const on = status.data?.totp_enabled;

  return (
    <Screen back title="Two-step sign-in">
      {codes ? (
        <Card>
          <View style={{ padding: 16, gap: 12 }}>
            <Title size={20}>Save your backup codes</Title>
            <Body>Each code signs you in once if you lose your phone. Write them down or keep them somewhere safe: they won&apos;t be shown again.</Body>
            <Body>{codes.join("   ")}</Body>
            <SecondaryButton label="Copy the codes" onPress={() => void Clipboard.setStringAsync(codes.join("\n")).then(() => toast("Copied"))} />
            <PrimaryButton label="Done" onPress={() => router.replace("/")} />
          </View>
        </Card>
      ) : on ? (
        <View style={{ gap: 12 }}>
          <Body>Two-step sign-in is on. When you sign in on a new phone, you&apos;ll be asked for a code from your authenticator app.</Body>
          <Meta>{status.data?.recovery_codes_remaining ?? 0} backup codes left.</Meta>
        </View>
      ) : setup ? (
        <View style={{ gap: 14 }}>
          <Body>Add this key to an authenticator app (such as Google Authenticator or Microsoft Authenticator), then type the 6-digit code it shows.</Body>
          <SecondaryButton label="Open my authenticator app" onPress={() => void Linking.openURL(setup.otpauth_uri).catch(() => setError("No authenticator app was found. Install one, or type the key into it."))} />
          <Card>
            <View style={{ padding: 16, gap: 8 }}>
              <Meta>Key</Meta>
              <Body>{setup.secret.replace(/(.{4})/g, "$1 ").trim()}</Body>
              <SecondaryButton label="Copy the key" onPress={() => void Clipboard.setStringAsync(setup.secret).then(() => toast("Key copied"))} />
            </View>
          </Card>
          <TextField label="6-digit code" value={code} onChangeText={setCode} keyboardType="number-pad" autoComplete="one-time-code" maxLength={6} />
          {error ? <ErrorNote message={error} /> : null}
          <PrimaryButton label="Turn on two-step sign-in" busy={busy} disabled={code.trim().length < 6 || busy} onPress={() => void confirm()} />
        </View>
      ) : (
        <View style={{ gap: 14 }}>
          <Body>
            A code from an authenticator app, as well as your password. It&apos;s optional.
          </Body>
          {status.error ? <ErrorNote message={status.error} onRetry={status.refresh} /> : null}
          <TextField label="Your password" value={password} onChangeText={setPassword} secureTextEntry />
          {error ? <ErrorNote message={error} /> : null}
          <PrimaryButton label="Start" busy={busy} disabled={!password || busy} onPress={() => void begin()} />
          <SecondaryButton label="Sign out" danger onPress={() => void signOut()} />
        </View>
      )}
    </Screen>
  );
}

