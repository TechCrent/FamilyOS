import { useEffect, useState } from "react";
import { View } from "react-native";
import { Fingerprint } from "lucide-react-native";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { turnOn } from "@/lib/phoneLock";
import type { LockEntry } from "@/lib/phoneLockLogic";
import { useTheme } from "@/design/theme";
import { Appear } from "@/design/Motion";
import { Body, LinkButton, PrimaryButton, SecondaryButton, Sheet, TextField } from "@/design/ui";

/**
 * Turning the phone's lock on: the password (and the authenticator code when two-step is on), then the phone's own
 * prompt once. `offer` adds the first question, shown once after a password sign-in.
 */
export function PhoneLockTurnOn({ open, offer = false, onClose, onDone }: { open: boolean; offer?: boolean; onClose: () => void; onDone: (entry: LockEntry) => void }) {
  const { colors } = useTheme();
  const { session, call } = useSession();
  const [asking, setAsking] = useState(offer);
  const [password, setPassword] = useState("");
  const [otp, setOtp] = useState("");
  const [needsCode, setNeedsCode] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setAsking(offer);
    setPassword("");
    setOtp("");
    setError(null);
    call<{ totp_enabled?: boolean }>("/auth/mfa/").then((m) => setNeedsCode(Boolean(m?.totp_enabled))).catch(() => setNeedsCode(false));
  }, [open, offer, call]);

  async function go() {
    if (!session || !password || busy) return;
    setBusy(true);
    setError(null);
    try {
      const entry = await turnOn(call, { username: session.username, password, otp: needsCode ? otp : undefined });
      setPassword("");
      onDone(entry);
    } catch (err) {
      const code = (err as { code?: string }).code;
      if (code === "ERR_CANCELLED") setError("The phone's lock wasn't used, so nothing was turned on.");
      else if (code === "ERR_SOFTWARE_KEY" || code === "ERR_NO_LOCK") setError("This phone can't keep it safe, so it isn't available here.");
      else setError(errorText(err, "That didn't work. Try again."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet open={open} title={asking ? "Sign in with your phone's lock next time?" : "Turn on phone lock"} onClose={onClose}>
      {asking ? (
        <Appear>
          <View style={{ alignItems: "center", marginVertical: 14 }}>
            <View style={{ width: 72, height: 72, borderRadius: 36, backgroundColor: colors["surface-2"], alignItems: "center", justifyContent: "center" }}>
              <Fingerprint size={36} color={colors.accent} />
            </View>
          </View>
          <Body tone="secondary" style={{ fontSize: 15, lineHeight: 22, marginBottom: 20, textAlign: "center" }}>
            Use your fingerprint, face or the phone's PIN instead of typing your password.
          </Body>
          <PrimaryButton label="Turn on" onPress={() => setAsking(false)} />
          <View style={{ marginTop: 10 }}>
            <SecondaryButton label="Not now" onPress={onClose} />
          </View>
        </Appear>
      ) : (
        <Appear>
          <Body tone="secondary" style={{ fontSize: 15, lineHeight: 22, marginBottom: 16 }}>
            Enter your password to turn it on.
          </Body>
          <TextField label="Password" value={password} onChangeText={setPassword} secureTextEntry autoComplete="password" returnKeyType={needsCode ? "next" : "go"} onSubmitEditing={needsCode ? undefined : go} error={error} />
          {needsCode ? <TextField label="Authenticator or recovery code" value={otp} onChangeText={setOtp} keyboardType="number-pad" autoComplete="one-time-code" returnKeyType="go" onSubmitEditing={go} /> : null}
          <PrimaryButton label="Turn on" onPress={go} busy={busy} disabled={!password || (needsCode && !otp.trim())} />
          <View style={{ marginTop: 10, alignItems: "flex-start" }}>
            <LinkButton label="Cancel" onPress={onClose} />
          </View>
        </Appear>
      )}
    </Sheet>
  );
}
