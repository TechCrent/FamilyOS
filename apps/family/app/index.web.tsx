import { useEffect, useState } from "react";
import { ActivityIndicator, Text, View } from "react-native";
import * as Clipboard from "expo-clipboard";
import { apiFetch, errorText } from "@/lib/api";
import { deviceLabel, getDeviceId } from "@/lib/device";
import { bindSessionKey, newSessionKey } from "@/lib/deviceKey";
import { askPasskey, createPasskey, passkeysWork, type Challenge } from "@/lib/passkey";
import { useSession } from "@/lib/session";
import { useTheme } from "@/design/theme";
import { FONT } from "@/design/fonts";
import { WebEntry } from "@/design/WebEntry";
import { Body, CheckRow, LinkButton, PrimaryButton, SecondaryButton, TextField, Title } from "@/design/ui";

const CHECK_EVERY_MS = 4000;
const WAITING_KEY = "fos.waiting";

type SignedIn = { session_id: string; username: string; family_group_id: string | null; recovery_codes?: string[] };
/** A browser waiting for approval. Kept for this tab only, so a reload while on the phone to the console loses nothing. */
type Waiting = { token: string; number: string; purpose: "start" | "recover" | "browser" };
type Step = "sign-in" | "start" | "recover" | "waiting" | "make-passkey" | "codes";

const post = <T,>(path: string, body: unknown = {}) => apiFetch<T>(`/family-web/${path}`, { method: "POST", body: JSON.stringify(body) });

function keptWaiting(): Waiting | null {
  try {
    return JSON.parse(sessionStorage.getItem(WAITING_KEY) || "null") as Waiting | null;
  } catch {
    return null;
  }
}

async function aboutThisBrowser(shared: boolean) {
  return { device_fingerprint: await getDeviceId(), device_label: deviceLabel(), proof_key: await newSessionKey(), shared_computer: shared };
}

/** Signing in on the web: a passkey, or for the first time a one-time code and the console's approval. */
export default function WebSignInScreen() {
  const { colors } = useTheme();
  const { start, notice, status } = useSession();
  const [waiting, setWaiting] = useState<Waiting | null>(keptWaiting);
  const [step, setStep] = useState<Step>(waiting ? "waiting" : "sign-in");
  const [username, setUsername] = useState("");
  const [code, setCode] = useState("");
  const [shared, setShared] = useState(false);
  const [signedIn, setSignedIn] = useState<SignedIn | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  function go(next: Step) {
    setError(null);
    setMessage(null);
    setStep(next);
  }

  function wait(next: Waiting | null) {
    if (next) sessionStorage.setItem(WAITING_KEY, JSON.stringify(next));
    else sessionStorage.removeItem(WAITING_KEY);
    setWaiting(next);
  }

  async function attempt(work: () => Promise<void>) {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await work();
    } catch (err) {
      setError(errorText(err, "That didn't work. Try again."));
    } finally {
      setBusy(false);
    }
  }

  async function enter(who: SignedIn) {
    // Whether they still have their own details to check comes from the server, as on a phone.
    const info = await apiFetch<{ first_time?: boolean }>("/auth/session/", { token: "cookie" });
    await start({ token: "cookie", familyGroupId: who.family_group_id, username: who.username }, { username: who.username, first_time: info.first_time });
  }

  const signIn = () => attempt(async () => {
    const challenge = await post<Challenge>("sign-in/options/");
    const credential = await askPasskey(challenge);
    try {
      const who = await post<SignedIn>("sign-in/", { ...(await aboutThisBrowser(shared)), challenge_id: challenge.challenge_id, credential });
      await bindSessionKey(who.session_id);
      await enter(who);
    } catch (err) {
      const failure = err as { code?: string; details?: { link_token: string; number: string } };
      if (failure.code !== "device_pending" || !failure.details) throw err;
      wait({ token: failure.details.link_token, number: failure.details.number, purpose: "browser" });
      go("waiting");
    }
  });

  const ask = (purpose: "start" | "recover") => attempt(async () => {
    const answer = await post<{ link_token: string; number: string }>(`${purpose}/`, { ...(await aboutThisBrowser(shared)), username: username.trim(), code: code.trim() });
    setCode("");
    wait({ token: answer.link_token, number: answer.number, purpose });
    go("waiting");
  });

  const makePasskey = () => attempt(async () => {
    if (!waiting) return;
    const challenge = await post<Challenge>("first-passkey/options/", { link_token: waiting.token });
    const credential = await createPasskey(challenge);
    const who = await post<SignedIn>("first-passkey/", { link_token: waiting.token, challenge_id: challenge.challenge_id, credential, label: deviceLabel() });
    await bindSessionKey(who.session_id);
    wait(null);
    setSignedIn(who);
    go("codes");
  });

  useEffect(() => {
    if (step !== "waiting" || !waiting) return;
    let live = true;
    const check = async () => {
      const answer = await post<{ status: string }>("waiting/", { link_token: waiting.token }).catch(() => null);
      if (!live || !answer || answer.status === "waiting") return;
      if (answer.status === "approved" && waiting.purpose !== "browser") return go("make-passkey");
      wait(null);
      go("sign-in");
      if (answer.status === "approved") setMessage("This browser is approved. Sign in with your passkey.");
      else setError(answer.status === "refused" ? "This browser wasn't approved." : "That request has expired. Start again.");
    };
    void check();
    const timer = setInterval(() => void check(), CHECK_EVERY_MS);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [step, waiting]);

  const problem = error ? <View accessibilityLiveRegion="assertive"><Body tone="danger">{error}</Body></View> : null;
  const sharedChoice = <CheckRow label="This is a shared computer" meta="Signs out after an hour" checked={shared} onToggle={() => setShared((v) => !v)} />;
  const back = (
    <View style={{ alignItems: "flex-start" }}>
      <LinkButton label="Back to sign in" onPress={() => { wait(null); go("sign-in"); }} />
    </View>
  );

  if (status === "loading") return <WebEntry><ActivityIndicator color={colors.accent} /></WebEntry>;

  if (!passkeysWork()) {
    return (
      <WebEntry>
        <Title size={26}>Update this browser</Title>
        <Body tone="secondary">It can't use passkeys, which are how you sign in here. Update your device, then open this page again.</Body>
      </WebEntry>
    );
  }

  if (step === "start" || step === "recover") {
    const recover = step === "recover";
    return (
      <WebEntry>
        <Title size={26}>{recover ? "Use a recovery code" : "First time here"}</Title>
        <Body tone="secondary">{recover ? "One of the ten codes you saved. Your old passkeys will stop working." : "Enter your username and the one-time code you were given."}</Body>
        <TextField label="Username" value={username} onChangeText={setUsername} autoCapitalize="none" autoCorrect={false} autoComplete="username" />
        <TextField label={recover ? "Recovery code" : "One-time code"} value={code} onChangeText={setCode} autoCapitalize="none" autoCorrect={false} autoComplete="off" onSubmitEditing={() => void ask(step)} />
        {sharedChoice}
        {problem}
        <PrimaryButton label="Continue" onPress={() => void ask(step)} busy={busy} disabled={!username.trim() || !code.trim()} />
        {back}
      </WebEntry>
    );
  }

  if (step === "waiting" && waiting) {
    return (
      <WebEntry>
        <Title size={26}>Waiting for approval</Title>
        <Body tone="secondary">Call the family administrator and read out this number.</Body>
        <Text selectable accessibilityLabel={waiting.number.split("").join(" ")} style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 44, letterSpacing: 8, textAlign: "center", paddingVertical: 12 }}>
          {`${waiting.number.slice(0, 3)} ${waiting.number.slice(3)}`}
        </Text>
        <Body tone="secondary">Keep this page open. It carries on by itself.</Body>
        {back}
      </WebEntry>
    );
  }

  if (step === "make-passkey") {
    return (
      <WebEntry>
        <Title size={26}>Approved</Title>
        <Body tone="secondary">Now make your passkey. You'll sign in with your face, fingerprint or device PIN from here on.</Body>
        {problem}
        <PrimaryButton label="Make my passkey" onPress={() => void makePasskey()} busy={busy} />
      </WebEntry>
    );
  }

  if (step === "codes" && signedIn?.recovery_codes) {
    const codes = signedIn.recovery_codes;
    return (
      <WebEntry>
        <Title size={26}>Save your recovery codes</Title>
        <Body tone="secondary">If you lose your passkey, one of these gets you back in. They're shown once. Keep them somewhere safe, not on this device.</Body>
        <Text selectable style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 16, lineHeight: 28 }}>{codes.join("\n")}</Text>
        {message ? <Body tone="secondary">{message}</Body> : null}
        {problem}
        <SecondaryButton label="Copy them" onPress={() => void Clipboard.setStringAsync(codes.join("\n")).then(() => setMessage("Copied."))} />
        <PrimaryButton label="I've saved them" onPress={() => void attempt(() => enter(signedIn))} busy={busy} />
      </WebEntry>
    );
  }

  return (
    <WebEntry>
      <Title size={26}>Sign in</Title>
      {notice || message ? <Body tone="secondary">{message || notice}</Body> : null}
      {sharedChoice}
      {problem}
      <PrimaryButton label="Sign in with your passkey" onPress={() => void signIn()} busy={busy} />
      <View style={{ alignItems: "flex-start", gap: 4 }}>
        <LinkButton label="First time here? Use your one-time code" onPress={() => go("start")} />
        <LinkButton label="I lost my passkey" onPress={() => go("recover")} />
      </View>
    </WebEntry>
  );
}
