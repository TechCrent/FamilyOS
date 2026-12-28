import { useState } from "react";
import { Text, View } from "react-native";
import { signInWithLock, forgetLock, type LockLogin } from "@/lib/phoneLock";
import { outcome, type LockEntry } from "@/lib/phoneLockLogic";
import { useTheme } from "@/design/theme";
import { FONT } from "@/design/fonts";
import { Appear, Pop, Tap } from "@/design/Motion";
import { Body, LinkButton, PrimaryButton, TextField, Title } from "@/design/ui";
import { Avatar } from "@/design/Avatar";

function initials(name: string) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]?.toUpperCase()).join("");
}

/**
 * The way in on a phone with the lock turned on: whose account it is, then one big button that opens the phone's own
 * prompt. The password is the quiet second way, and takes over after a few failed prompts.
 */
export function LockSignIn({ entries, onSignedIn, onUsePassword }: {
  entries: LockEntry[];
  onSignedIn: (login: LockLogin) => Promise<void>;
  onUsePassword: (message: string | null, username: string | null) => void;
}) {
  const { colors } = useTheme();
  const [chosen, setChosen] = useState(entries[0]?.username || "");
  const entry = entries.find((e) => e.username === chosen) || entries[0];
  const [failures, setFailures] = useState(0);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [needsCode, setNeedsCode] = useState(false);
  const [otp, setOtp] = useState("");
  const [message, setMessage] = useState<string | null>(null);

  async function go() {
    if (!entry || busy) return;
    setBusy(true);
    setMessage(null);
    try {
      const login = await signInWithLock(entry, needsCode ? otp : undefined);
      setDone(true);
      await onSignedIn(login);
    } catch (err) {
      const next = outcome(err as { code?: string; details?: unknown }, failures);
      setFailures(next.failures);
      if (next.action === "code") { setNeedsCode(true); setMessage(next.message); }
      else if (next.action === "forget") { await forgetLock(entry.username); onUsePassword(next.message, entry.username); }
      else if (next.action === "password") onUsePassword(next.message, entry.username);
      else setMessage(next.message);
    } finally {
      setBusy(false);
    }
  }

  if (!entry) return null;
  return (
    <View>
      <Appear style={{ alignItems: "center", marginBottom: 8 }}>
        <Pop on={done}>
          <Avatar letters={initials(entry.name)} size={88} />
        </Pop>
        <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 14, marginTop: 18 }}>Welcome back</Text>
        <Title size={28}>{entry.name}</Title>
      </Appear>
      {entries.length > 1 ? (
        <Appear index={1} style={{ flexDirection: "row", justifyContent: "center", gap: 14, marginBottom: 8, flexWrap: "wrap" }}>
          {entries.map((e) => (
            <Tap key={e.username} accessibilityRole="button" accessibilityLabel={`Sign in as ${e.name}`} accessibilityState={{ selected: e.username === chosen }}
              onPress={() => { setChosen(e.username); setFailures(0); setMessage(null); setNeedsCode(false); }}
              style={{ alignItems: "center", opacity: e.username === chosen ? 1 : 0.55, minWidth: 64, padding: 4 }}>
              <Avatar letters={initials(e.name)} size={44} />
              <Text numberOfLines={1} style={{ color: colors.text, fontFamily: FONT.body, fontSize: 12, marginTop: 4, maxWidth: 80 }}>{e.name.split(" ")[0]}</Text>
            </Tap>
          ))}
        </Appear>
      ) : null}
      <Appear index={2} style={{ marginTop: 22 }}>
        {needsCode ? (
          <TextField label="Authenticator or recovery code" value={otp} onChangeText={setOtp} keyboardType="number-pad" autoComplete="one-time-code" returnKeyType="go" onSubmitEditing={go} />
        ) : null}
        {message ? (
          <View accessibilityLiveRegion="polite" style={{ marginBottom: 14 }}>
            <Body tone={failures >= 1 && !needsCode ? "danger" : "secondary"} style={{ fontSize: 14, textAlign: "center" }}>{message}</Body>
          </View>
        ) : null}
        <PrimaryButton label={done ? "Signing in…" : "Sign in with your phone's lock"} onPress={go} busy={busy} disabled={needsCode && !otp.trim()} />
        <View style={{ marginTop: 10, alignItems: "center", gap: 2 }}>
          <LinkButton label="Use your password instead" onPress={() => onUsePassword(null, entry.username)} />
        </View>
      </Appear>
    </View>
  );
}
