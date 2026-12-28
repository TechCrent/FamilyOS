import { useEffect, useRef, useState, type ReactNode } from "react";
import { ActivityIndicator, AppState, KeyboardAvoidingView, Platform, ScrollView, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { router, useLocalSearchParams } from "expo-router";
import * as SecureStore from "expo-secure-store";
import { apiFetch, errorText } from "@/lib/api";
import { deviceLabel, getDeviceId, hasSignedInOnThisInstall, markInstallSignedIn } from "@/lib/device";
import { bindSessionKey, newSessionKey } from "@/lib/deviceKey";
import { entryMode, includeAuthenticator } from "@/lib/signInFlow";
import { useSession } from "@/lib/session";
import { savedLocks, type LockLogin } from "@/lib/phoneLock";
import { askLockOffer } from "@/lib/lockOffer";
import { signInView, type LockEntry } from "@/lib/phoneLockLogic";
import { LockSignIn } from "@/design/LockSignIn";
import { ForgotPassword } from "@/design/ForgotPassword";
import { RecoveryCode } from "@/design/RecoveryCode";
import { useTheme } from "@/design/theme";
import { FONT } from "@/design/fonts";
import * as Clipboard from "expo-clipboard";
import { Body, Card, LinkButton, Mark, PrimaryButton, SecondaryButton, Sheet, TextField, Title } from "@/design/ui";
import { Appear } from "@/design/Motion";

type SyncResult = { state: "allowed" | "waiting" | "unknown"; name?: string; device_id?: string };
/** How often a waiting phone asks whether it's been approved. */
const CHECK_EVERY_MS = 5000;

export default function SignInScreen() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const { start, notice: endedNotice, status } = useSession();
  const [mode, setMode] = useState<"loading" | "sync" | "password" | "waiting">("loading");
  // A phone nobody has used yet gets a pop-up first; a waiting phone watches for its approval.
  const [newPhone, setNewPhone] = useState(false);
  const [waitingId, setWaitingId] = useState<string | null>(null);
  const [decision, setDecision] = useState<"approved" | "refused" | "unknown" | null>(null);
  const checking = useRef(false);
  const [syncResult, setSyncResult] = useState<SyncResult | null>(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [forgotOpen, setForgotOpen] = useState(false);
  const [recoveryOpen, setRecoveryOpen] = useState(false);
  const [handoff, setHandoff] = useState("");
  // The password a sign-in code gave: shown so it can be written down (it's shown only once).
  const [revealed, setRevealed] = useState<string | null>(null);
  // New accounts get a handoff code; most sign-ins don't need it, so it stays folded away.
  const [handoffOpen, setHandoffOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [authenticatorOpen, setAuthenticatorOpen] = useState(false);
  const [otpCode, setOtpCode] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  // People who turned on the phone's lock on this phone: it is the way in first, the password the quiet second.
  const [locks, setLocks] = useState<LockEntry[]>([]);
  const [passwordChosen, setPasswordChosen] = useState(false);
  useEffect(() => {
    void savedLocks().then(setLocks);
  }, []);

  // From an approved invite (app/join.tsx): the username and sign-in code arrive with the screen.
  const invited = useLocalSearchParams<{ username?: string; handoff?: string }>();
  useEffect(() => {
    if (typeof invited.username === "string" && invited.username) {
      setPasswordChosen(true);
      setUsername(invited.username);
      if (typeof invited.handoff === "string" && invited.handoff) {
        setHandoff(invited.handoff);
        setHandoffOpen(true);
      }
      setMode("password");
      return;
    }
    // An invite still waiting for approval: back to waiting.
    SecureStore.getItemAsync("fos.circle.invite")
      .then((waiting) => {
        if (waiting) router.replace("/join");
        else return hasSignedInOnThisInstall().then((signedIn) => setMode(entryMode(signedIn)));
      })
      .catch(() => setMode("sync"));
  }, [invited.username, invited.handoff]);

  async function syncInstall() {
    setLoading(true);
    setError(null);
    setNotice(null);
    try {
      const result = await apiFetch<SyncResult>("/auth/device-sync/", {
        method: "POST",
        body: JSON.stringify({ device_fingerprint: await getDeviceId() }),
      });
      setSyncResult(result);
      if (result.state === "waiting" && result.device_id) {
        setWaitingId(result.device_id);
        setMode("waiting");
      } else {
        setMode("password");
        if (result.state === "unknown") setNewPhone(true);
      }
    } catch (err) {
      setError(errorText(err, "Sync failed"));
    } finally {
      setLoading(false);
    }
  }

  async function revealPassword() {
    setLoading(true);
    setError(null);
    try {
      const result = await apiFetch<{ password: string }>("/auth/enrol/reveal/", {
        method: "POST",
        body: JSON.stringify({ username, handoff_code: handoff }),
      });
      if (!result.password) {
        setNotice("That sign-in code has already been used. Contact the family for a new one.");
        return;
      }
      setPassword(result.password);
      setRevealed(result.password);
      setNotice("This password is shown once. Write it down somewhere safe, then sign in.");
    } catch (err) {
      // Server wording can name internal things ("handoff"); keep it plain here.
      setError((err as { code?: string }).code === "network_error" ? errorText(err) : "That sign-in code didn't work. Check it and your username.");
    } finally {
      setLoading(false);
    }
  }

  /** A sign-in worked, by password or by the phone's lock: keep the session and open the app. */
  async function finishSignIn(login: LockLogin, password?: string) {
    await markInstallSignedIn();
    // The session gate moves to Home once the session is stored.
    await start({ token: login.token, familyGroupId: login.family_group_id, username: login.account.username }, login.account, password);
  }

  async function signIn() {
    if (!username.trim() || !password) return;
    setLoading(true);
    setError(null);
    setNotice(null);
    try {
      // A new key for this sign-in, made on the phone and never sent: only its public half goes (§3b).
      const proofKey = await newSessionKey();
      const login = await apiFetch<{ token: string; session_id: string; family_group_id: string | null; surface?: string; account: { username: string; former_usernames?: string[]; first_time?: boolean } }>("/auth/login/", {
        method: "POST",
        headers: { "X-Device-Platform": Platform.OS },
        body: JSON.stringify({
          username,
          password,
          device_label: deviceLabel(),
          device_fingerprint: await getDeviceId(),
          surface: "outsider",
          otp_code: includeAuthenticator(authenticatorOpen, otpCode),
          proof_key: proofKey,
        }),
      });
      await bindSessionKey(login.session_id);
      if (login.surface && login.surface !== "outsider") {
        await apiFetch("/auth/logout/", { method: "POST", token: login.token }).catch(() => undefined);
        throw new Error("This account can't sign in here.");
      }
      await finishSignIn(login, password);
      askLockOffer(login.account.username); // once, after a password sign-in, if the phone has a lock
    } catch (err) {
      const code = (err as { code?: string }).code;
      if (code === "mfa_required") {
        setAuthenticatorOpen(true);
        setNotice("Enter the code from your authenticator app, or a recovery code.");
      } else if (code === "device_pending") {
        const id = ((err as { details?: { device_id?: string } }).details || {}).device_id;
        if (id) {
          setWaitingId(id);
          setMode("waiting");
        } else {
          setNotice("This phone is waiting for approval.");
        }
      } else {
        setError(errorText(err, "Sign-in failed"));
      }
    } finally {
      setLoading(false);
    }
  }

  // While waiting: ask every few seconds, and whenever the app comes back to the front.
  useEffect(() => {
    if (mode !== "waiting" || !waitingId || decision !== null) return;
    let live = true;
    const check = async () => {
      if (checking.current) return;
      checking.current = true;
      try {
        const res = await apiFetch<{ status: "waiting" | "approved" | "refused" | "unknown" }>("/auth/device-status/", {
          method: "POST",
          body: JSON.stringify({ device_id: waitingId, device_fingerprint: await getDeviceId() }),
        });
        if (!live) return;
        // "unknown": the server no longer knows this phone (removed, or the app was reinstalled),
        // so waiting longer can't end well.
        if (res.status !== "waiting") setDecision(res.status);
      } catch {
        // A dropped connection just waits for the next check.
      } finally {
        checking.current = false;
      }
    };
    void check();
    const timer = setInterval(() => void check(), CHECK_EVERY_MS);
    const sub = AppState.addEventListener("change", (state) => {
      if (state === "active") void check();
    });
    return () => {
      live = false;
      clearInterval(timer);
      sub.remove();
    };
  }, [mode, waitingId, decision]);

  function afterDecision() {
    const was = decision;
    setDecision(null);
    setWaitingId(null);
    setMode("password");
    setNotice(was === "approved" ? "This phone is approved. Sign in to start." : null);
    if (was === "refused") setError("This phone wasn't approved. Contact the family for help.");
    if (was === "unknown") setError("This phone's request is no longer on record. Sign in again to ask once more.");
  }

  const decisionTitle = decision === "approved" ? "This phone has been approved" : decision === "refused" ? "This phone wasn't approved" : "Sign in again";
  const decisionBody =
    decision === "approved"
      ? "Sign in once more to start using Family Circle on this phone."
      : decision === "refused"
        ? "Contact the family for help."
        : "Sign in again to continue.";

  // The logo, then the form, on one calm page.
  const frame = (children: ReactNode) => (
    <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={{ flex: 1, backgroundColor: colors.bg }}>
      <ScrollView keyboardShouldPersistTaps="handled" bounces={false} contentContainerStyle={{ flexGrow: 1, paddingHorizontal: 20, paddingTop: insets.top + 56, paddingBottom: insets.bottom + 24 }}>
        <Appear style={{ flexDirection: "row", alignItems: "center", gap: 14, marginBottom: 32 }}>
          <Mark size={64} />
          <Text style={{ flexShrink: 1, color: colors.text, fontFamily: FONT.serif, fontSize: 20, letterSpacing: -0.3 }}>Family Circle</Text>
        </Appear>
        <Appear index={2}>{children}</Appear>
      </ScrollView>
    </KeyboardAvoidingView>
  );

  const message = (text: string | null, tone: "secondary" | "danger") =>
    text ? (
      <View accessibilityLiveRegion="polite" style={{ marginBottom: 16 }}>
        <Body tone={tone} style={{ fontSize: 14 }}>{text}</Body>
      </View>
    ) : null;

  if (mode === "loading" || status === "loading") {
    return frame(<ActivityIndicator color={colors.accent} />);
  }

  if (mode === "sync") {
    return frame(
      <>
        <Title size={26}>Welcome</Title>
        <Body tone="secondary" style={{ fontSize: 15, lineHeight: 22, marginTop: 8, marginBottom: 28 }}>
          Let's check this phone first.
        </Body>
        {message(error, "danger")}
        <PrimaryButton label="Check this phone" onPress={syncInstall} busy={loading} />
      </>,
    );
  }

  if (mode === "waiting") {
    return (
      <>
        {frame(
          <>
            <Title size={26}>Waiting for approval</Title>
            <Body tone="secondary" style={{ fontSize: 15, lineHeight: 22, marginTop: 8, marginBottom: 24 }}>
              This phone is waiting for approval. You can carry on once it's approved.
            </Body>
            <View style={{ flexDirection: "row", alignItems: "center", gap: 10, marginBottom: 24 }}>
              <ActivityIndicator color={colors.accent} />
              <Body tone="secondary">Checking every few seconds</Body>
            </View>
            <SecondaryButton label="Use another account" onPress={() => { setWaitingId(null); setSyncResult(null); setMode("password"); }} />
          </>,
        )}
        <Sheet open={decision !== null} title={decisionTitle} onClose={afterDecision}>
          <Body tone="secondary" style={{ fontSize: 15, lineHeight: 22, marginBottom: 20 }}>
            {decisionBody}
          </Body>
          <PrimaryButton label={decision === "approved" ? "Sign in" : "Back to sign in"} onPress={afterDecision} />
        </Sheet>
      </>
    );
  }

  const knownName = syncResult?.state === "allowed" || syncResult?.state === "waiting" ? syncResult.name : null;

  if (signInView(locks, { chosen: null, failures: 0, passwordChosen }).view === "lock") {
    return frame(
      <LockSignIn
        entries={locks}
        onSignedIn={(login) => finishSignIn(login)}
        onUsePassword={(why, who) => {
          void savedLocks().then(setLocks);
          if (who) setUsername(who);
          setNotice(why);
          setPasswordChosen(true);
        }}
      />,
    );
  }

  return frame(
    <>
      <Title size={26}>Sign in</Title>
      <Body tone="secondary" style={{ fontSize: 15, lineHeight: 22, marginTop: 8, marginBottom: 24 }}>
        {knownName ? `Welcome back, ${knownName}.` : "Enter your username and password."}
      </Body>
      {message(endedNotice, "secondary")}
      <TextField label="Username" value={username} onChangeText={setUsername} autoCapitalize="none" autoCorrect={false} autoComplete="username" textContentType="username" returnKeyType="next" />
      <TextField label="Password" value={password} onChangeText={setPassword} secureTextEntry autoComplete="password" textContentType="password" returnKeyType="go" onSubmitEditing={signIn} />
      {handoffOpen ? (
        <>
          <TextField label="Sign-in code" value={handoff} onChangeText={setHandoff} autoCapitalize="none" autoCorrect={false} hint="For example abcd-efgh." />
          <View style={{ marginTop: -8, marginBottom: 8, alignItems: "flex-start" }}>
            <LinkButton label="Show my password" onPress={revealPassword} />
          </View>
        </>
      ) : null}
      {revealed ? (
        <Card style={{ marginBottom: 16 }}>
          <View style={{ padding: 16, gap: 8 }}>
            <Body tone="secondary">Your password</Body>
            <Text selectable style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 20, letterSpacing: 0.5 }}>{revealed}</Text>
            <View style={{ alignItems: "flex-start" }}>
              <LinkButton label="Copy it" onPress={() => void Clipboard.setStringAsync(revealed).then(() => setNotice("Copied. Keep it somewhere safe, then sign in."))} />
            </View>
          </View>
        </Card>
      ) : null}
      {authenticatorOpen ? (
        <TextField label="Authenticator or recovery code" value={otpCode} onChangeText={setOtpCode} keyboardType="number-pad" autoComplete="one-time-code" />
      ) : null}
      {message(notice, "secondary")}
      {message(error, "danger")}
      <PrimaryButton label="Sign in" onPress={signIn} busy={loading} disabled={!username.trim() || !password} />
      <View style={{ marginTop: 12, alignItems: "flex-start", gap: 4 }}>
        {locks.length > 0 ? <LinkButton label="Use your phone's lock" onPress={() => { setPasswordChosen(false); setError(null); }} /> : null}
        <LinkButton label={authenticatorOpen ? "Hide the authenticator code" : "Use an authenticator code"} onPress={() => setAuthenticatorOpen((open) => !open)} />
        {!handoffOpen ? <LinkButton label="I have a sign-in code" onPress={() => setHandoffOpen(true)} /> : null}
        <LinkButton label="Forgot your password?" onPress={() => setForgotOpen(true)} />
        <LinkButton label="I have a recovery code" onPress={() => setRecoveryOpen(true)} />
      </View>
      <ForgotPassword open={forgotOpen} onClose={() => setForgotOpen(false)} onDone={(m) => { setPassword(""); setNotice(m); }} initialUsername={username} />
      <RecoveryCode open={recoveryOpen} title="Recovery code" onClose={() => setRecoveryOpen(false)} initialUsername={username}
        onDone={(name, m) => { setUsername(name); setPassword(""); setError(null); setNotice(m); }} />
      <Sheet open={newPhone} title="This phone is new" onClose={() => setNewPhone(false)}>
        <Body tone="secondary" style={{ fontSize: 15, lineHeight: 22, marginBottom: 20 }}>
          Sign in to continue. First time here? Use your sign-in code.
        </Body>
        <PrimaryButton label="Continue to sign in" onPress={() => setNewPhone(false)} />
      </Sheet>
    </>,
  );
}
