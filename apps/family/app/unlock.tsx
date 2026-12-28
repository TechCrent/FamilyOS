import { useEffect, useRef, useState } from "react";
import { ScrollView, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useTheme } from "@/design/theme";
import { Body, LinkButton, Mark, PrimaryButton, SecondaryButton, TextField, Title } from "@/design/ui";
import { Appear } from "@/design/Motion";
import { savedLocks, unlockWithLock } from "@/lib/phoneLock";
import { MAX_PROMPT_FAILURES, entryFor, outcome, type LockEntry } from "@/lib/phoneLockLogic";

/** The server locked the session after inactivity. Protected screens stay hidden until the password is given again. */
export default function UnlockScreen() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const { session, call, unlocked, signOut } = useSession();
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // With the phone's lock on for this person, it opens first and the password stays the other way in.
  const [lock, setLock] = useState<LockEntry | null>(null);
  const [failures, setFailures] = useState(0);
  const [lockBusy, setLockBusy] = useState(false);
  const [lockNote, setLockNote] = useState<string | null>(null);
  const [passwordShown, setPasswordShown] = useState(false);
  const asked = useRef(false);

  async function unlockWithPhone(entry: LockEntry, tries: number) {
    setLockBusy(true);
    setLockNote(null);
    try {
      await unlockWithLock(call, entry);
      unlocked();
    } catch (err) {
      const next = outcome(err as { code?: string; details?: unknown }, tries);
      setFailures(next.failures);
      setLockNote(next.message);
      if (next.action === "forget") { setLock(null); setPasswordShown(true); }
      if (next.action === "password") setPasswordShown(true);
    } finally {
      setLockBusy(false);
    }
  }

  useEffect(() => {
    let live = true;
    void savedLocks().then((all) => {
      const entry = entryFor(all, session?.username);
      if (!live || !entry) return;
      setLock(entry);
      if (asked.current) return;
      asked.current = true; // the phone's prompt opens by itself once; after that it is the button
      setTimeout(() => { if (live) void unlockWithPhone(entry, 0); }, 350);
    });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session?.username]);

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
        {lock ? `Locked after a while without use. Unlock to carry on as ${lock.name}.` : `Your session locked after a while without use. Enter the password for ${session?.username || "your account"} to carry on.`}
      </Body>
      {lock ? (
        <Appear index={1} style={{ marginBottom: 18 }}>
          {lockNote ? <Body tone="danger" style={{ fontSize: 14, marginBottom: 12 }}>{lockNote}</Body> : null}
          <PrimaryButton label="Unlock with your phone's lock" onPress={() => void unlockWithPhone(lock, failures)} busy={lockBusy} />
          {!passwordShown && failures < MAX_PROMPT_FAILURES ? (
            <View style={{ marginTop: 10, alignItems: "flex-start" }}>
              <LinkButton label="Use your password instead" onPress={() => setPasswordShown(true)} />
            </View>
          ) : null}
        </Appear>
      ) : null}
      {!lock || passwordShown || failures >= MAX_PROMPT_FAILURES ? (
        <Appear>
          <TextField label="Password" value={password} onChangeText={setPassword} secureTextEntry autoComplete="password" returnKeyType="go" onSubmitEditing={unlock} error={error} />
          {lock ? <SecondaryButton label={busy ? "Working…" : "Unlock with password"} onPress={unlock} disabled={!password || busy} /> : <PrimaryButton label="Unlock" onPress={unlock} busy={busy} disabled={!password} />}
        </Appear>
      ) : null}
      <View style={{ marginTop: 12, alignItems: "flex-start" }}>
        <LinkButton label="Sign out" onPress={() => void signOut()} />
      </View>
    </ScrollView>
  );
}
