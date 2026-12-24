import { useState } from "react";
import { View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { errorText } from "@/lib/api";
import { phoneLockUsable, useSession, type Status } from "@/lib/session";
import { LiveMark } from "./anim";
import { useTheme } from "./theme";
import { Body, GUTTER, LinkButton, Meta, PrimaryButton, Screen, TextField, Title, useToast } from "./ui";

/** What FamilyAI shows until it is linked and unlocked. Plain words, no internals (Circle app rule). */
export function Gate({ status }: { status: Exclude<Status, "ready"> }) {
  if (status === "checking") {
    return <View style={{ flex: 1, alignItems: "center", justifyContent: "center" }}><LiveMark size={44} /></View>;
  }
  if (status === "locked") return <Unlock />;
  return <NotReady status={status} />;
}

const WORDS: Record<string, { title: string; text: string }> = {
  // No clues about what FamilyAI needs; the family is told privately.
  "no-family-app": { title: "FamilyAI can't start", text: "Something went wrong. Try again later." },
  "family-signed-out": { title: "FamilyAI can't start", text: "Something went wrong. Try again later." },
  unlinked: { title: "FamilyAI can't start", text: "Something went wrong. Try again." },
  "two-step": { title: "Add two-step sign-in", text: "It's needed before you can carry on. Try again once it's on." },
  problem: { title: "Can't connect", text: "Check your connection, then try again." },
};

function NotReady({ status }: { status: string }) {
  const { recheck, linkAgain, problem } = useSession();
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const [busy, setBusy] = useState(false);
  const words = WORDS[status] || WORDS.problem;
  async function again() {
    setBusy(true);
    try {
      await (status === "unlinked" ? linkAgain() : recheck());
    } finally {
      setBusy(false);
    }
  }
  // A calm, centred page: the logo on two soft rings (opaque fills: see android-svg-glow-pitfalls), the plain
  // words, and one button at the bottom where the thumb is. The words stay as minimal as before.
  return (
    <View style={{ flex: 1, backgroundColor: colors.bg, paddingTop: insets.top, paddingBottom: insets.bottom + 24, paddingHorizontal: GUTTER }}>
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center" }}>
        <View style={{ width: 168, height: 168, borderRadius: 84, backgroundColor: colors["surface-2"], alignItems: "center", justifyContent: "center" }}>
          <View style={{ width: 120, height: 120, borderRadius: 60, backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, alignItems: "center", justifyContent: "center" }}>
            <LiveMark size={56} thinking={busy} />
          </View>
        </View>
        <View style={{ marginTop: 32, alignItems: "center", maxWidth: 320 }}>
          <Title size={26}>{words.title}</Title>
          <Body tone="secondary" style={{ marginTop: 10, textAlign: "center" }}>{words.text}</Body>
          {status === "problem" && problem ? <Meta style={{ marginTop: 8, textAlign: "center" }}>{problem}</Meta> : null}
        </View>
      </View>
      <PrimaryButton label={busy ? "Trying..." : "Try again"} busy={busy} onPress={() => void again()} />
    </View>
  );
}

function Unlock() {
  const { unlockWithFingerprint, unlockWithPassword } = useSession();
  const toast = useToast();
  const [password, setPassword] = useState("");
  const [lockUsable] = useState(phoneLockUsable);
  const [withPassword, setWithPassword] = useState(!lockUsable);
  const [busy, setBusy] = useState(false);
  async function run(fn: () => Promise<void>) {
    setBusy(true);
    try {
      await fn();
    } catch (err) {
      if ((err as { code?: string }).code !== "ERR_CANCELLED") toast(errorText(err, "That didn't work. Try again."));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Screen title="Unlock FamilyAI" lead="It locked after a while without use.">
      <View style={{ marginTop: 20, gap: 12 }}>
        {withPassword ? (
          <>
            <TextField label="Your password" value={password} onChangeText={setPassword} secureTextEntry autoComplete="password" autoFocus />
            <PrimaryButton label="Unlock" busy={busy} disabled={!password} onPress={() => void run(() => unlockWithPassword(password))} />
            {lockUsable ? <LinkButton label="Use the phone's lock instead" onPress={() => setWithPassword(false)} /> : null}
          </>
        ) : (
          <>
            <PrimaryButton label="Unlock" busy={busy} onPress={() => void run(unlockWithFingerprint)} />
            <LinkButton label="Use my password instead" onPress={() => setWithPassword(true)} />
          </>
        )}
      </View>
    </Screen>
  );
}
