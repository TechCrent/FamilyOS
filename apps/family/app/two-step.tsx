import { useState } from "react";
import { Linking, View } from "react-native";
import * as Clipboard from "expo-clipboard";
import { router } from "expo-router";
import { Body, Card, ErrorNote, BRAND, Meta, PrimaryButton, Screen, SecondaryButton, TextField, Title, useToast } from "@/design/ui";
import { useTheme } from "@/design/theme";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type Mfa = { required?: boolean; blocking?: boolean; totp_enabled: boolean; totp_pending_confirmation: boolean; recovery_codes_remaining: number };

/**
 * Turning on two-step sign-in. It is required for every adult in the family: after the deadline, this is the only screen that opens until every step is done.
 *
 * 1. Your password. 2. Add the key to an authenticator app (opened directly when the phone
 * has one). 3. Type the code it shows. 4. Save the backup codes, shown once.
 */
export default function TwoStepScreen() {
  const { call, signOut, twoStepBlocked, twoStepDone } = useSession();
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
  /** The last step: the codes are saved, so the app opens again. */
  const finish = () => {
    twoStepDone();
    router.replace("/home");
  };

  return (
    <Screen back={!twoStepBlocked} bell={!twoStepBlocked} title={twoStepBlocked && !on ? "Add two-step sign-in" : "Two-step sign-in"}>
      {twoStepBlocked ? <Steps at={codes ? 3 : setup ? 2 : 1} /> : null}
      {codes ? (
        <Card>
          <View style={{ padding: 16, gap: 12 }}>
            <Title size={20}>Save your backup codes</Title>
            <Body>Each code signs you in once if you lose your phone. Write them down or keep them somewhere safe: they won&apos;t be shown again.</Body>
            <Body>{codes.join("   ")}</Body>
            <SecondaryButton label="Copy the codes" onPress={() => void Clipboard.setStringAsync(codes.join("\n")).then(() => toast("Copied"))} />
            <PrimaryButton label="I've saved them" onPress={finish} />
          </View>
        </Card>
      ) : on ? (
        <View style={{ gap: 12 }}>
          <Body>Two-step sign-in is on. When you sign in on a new phone, you&apos;ll be asked for a code from your authenticator app.</Body>
          <Meta>{status.data?.recovery_codes_remaining ?? 0} backup codes left.</Meta>
          {twoStepBlocked ? <PrimaryButton label="Continue" onPress={finish} /> : null}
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
            {twoStepBlocked ? "The time to add it has passed. Add it now to carry on using the app."
              : status.data?.required === false
              ? "A code from an authenticator app, as well as your password. It's optional."
              : "Every adult signs in with a code from an authenticator app, as well as a password."}
          </Body>
          {status.error ? <ErrorNote message={status.error} onRetry={status.refresh} /> : null}
          <TextField label="Your password" value={password} onChangeText={setPassword} secureTextEntry />
          {error ? <ErrorNote message={error} /> : null}
          <PrimaryButton label="Start" busy={busy} disabled={!password || busy} onPress={() => void begin()} />
        </View>
      )}
      {twoStepBlocked && !codes && !on ? <View style={{ marginTop: 14 }}><SecondaryButton label="Sign out" danger onPress={() => void signOut()} /></View> : null}
    </Screen>
  );
}

const NAMES = ["Password", "Authenticator", "Backup codes"];

/** Where they are of the three steps, while the app waits for them. */
function Steps({ at }: { at: number }) {
  const { colors } = useTheme();
  return (
    <View accessible accessibilityLabel={`Step ${at} of ${NAMES.length}: ${NAMES[at - 1]}`} style={{ flexDirection: "row", gap: 8, marginTop: 8, marginBottom: 18 }}>
      {NAMES.map((name, i) => (
        <View key={name} style={{ flex: 1, gap: 6 }}>
          <View style={{ height: 4, borderRadius: 2, backgroundColor: i < at ? BRAND : colors.border }} />
          <Meta style={i + 1 === at ? { color: colors.text } : undefined}>{name}</Meta>
        </View>
      ))}
    </View>
  );
}

