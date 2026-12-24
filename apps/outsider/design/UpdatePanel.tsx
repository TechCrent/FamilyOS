import { useEffect, useRef, type ReactNode } from "react";
import { ActivityIndicator, Animated, Easing, Image, Text, View } from "react-native";
import { CircleCheck } from "lucide-react-native";
import { installedVersion, updatesAvailable, useUpdates } from "@/lib/updates";
import { failedText, megabytes, mustCheckAgain, percentOf } from "@/lib/updateLogic";
import { FONT } from "./fonts";
import { useReducedMotion } from "./motionSetting";
import { useTheme } from "./theme";
import { Body, ErrorNote, BRAND, Meta, PrimaryButton, SecondaryButton } from "./ui";

/**
 * Check for updates, then Update if there is one, then Android's own installer. The three apps
 * have the same file. `checkNow`: opened from a notice about an update, so it checks straight away.
 * `goNow`: they already said Update, so the download starts too.
 */
export function UpdatePanel({ checkNow, goNow }: { checkNow?: boolean; goNow?: boolean }) {
  const u = useUpdates();
  const { check, found, state, update } = u;
  const mine = installedVersion();
  const begun = useRef(false);
  useEffect(() => {
    if (!checkNow || begun.current || !updatesAvailable()) return;
    begun.current = true;
    void check();
  }, [check, checkNow]);
  const went = useRef(false);
  useEffect(() => {
    if (!goNow || went.current || !found) return;
    went.current = true;
    if (state?.phase !== "downloading" && !(state?.phase === "ready" && state.sha256 === found.sha256)) void update();
  }, [found, goNow, state, update]);

  return (
    <View style={{ alignItems: "center", gap: 14, paddingTop: 24 }}>
      <Image source={require("../assets/brand/icon.png")} style={{ width: 84, height: 84, borderRadius: 22 }} accessibilityIgnoresInvertColors />
      {mine ? <Meta>{`Version ${mine.name} (${mine.code})`}</Meta> : null}
      <View style={{ alignSelf: "stretch", gap: 14, marginTop: 6 }}>
        {updatesAvailable() ? <Now u={u} /> : <Middle><Body>Updates come from the App Store on this phone.</Body></Middle>}
        {u.error ? <ErrorNote message={u.error} /> : null}
      </View>
    </View>
  );
}

/** One thing at a time, so there is only ever one next step to press. */
function Now({ u }: { u: ReturnType<typeof useUpdates> }) {
  const { found, state } = u;
  if (state?.phase === "downloading") {
    return (
      <Step key="downloading">
        <Middle><Big>Downloading</Big></Middle>
        <Bar percent={percentOf(state.done, state.total)} />
        <Middle><Meta>{`${percentOf(state.done, state.total)}% of ${megabytes(state.total)}`}</Meta></Middle>
        <Middle><SecondaryButton label="Cancel" onPress={u.cancel} /></Middle>
      </Step>
    );
  }
  if (u.checking) {
    return <Step key="checking"><Middle><ActivityIndicator color={BRAND} /><Meta>Checking…</Meta></Middle></Step>;
  }
  // A newer version found since the last download comes before what was downloaded.
  const same = !found || found.sha256 === state?.sha256;
  if (state?.phase === "ready" && same) {
    return u.allowed ? (
      <Step key="ready">
        <Middle><Big>Ready to install</Big><Body tone="secondary">You stay signed in.</Body></Middle>
        <PrimaryButton label="Install" onPress={u.install} />
      </Step>
    ) : (
      <Step key="allow">
        <Middle><Big>One more step</Big><Body tone="secondary">Let this app install its updates. Then come back here.</Body></Middle>
        <PrimaryButton label="Open settings" onPress={u.allow} />
      </Step>
    );
  }
  // After one of those, what a check finds comes before the old failure.
  if (state?.phase === "failed" && same && found !== null && !(found && mustCheckAgain(state.why))) {
    const again = !found;
    return (
      <Step key="failed">
        <Middle><Body>{failedText(state.why)}</Body></Middle>
        <PrimaryButton label={again ? "Check for updates" : "Carry on"} onPress={() => void (again ? u.check() : u.update())} />
      </Step>
    );
  }
  if (found) {
    return (
      <Step key="found">
        <Middle><Big>{`Version ${found.version} is available`}</Big><Meta>{`${megabytes(found.size)}. Wi-Fi is best.`}</Meta></Middle>
        {found.notes ? <Middle><Body tone="secondary">{found.notes}</Body></Middle> : null}
        <PrimaryButton label="Update" onPress={() => void u.update()} />
      </Step>
    );
  }
  if (found === null) {
    return (
      <Step key="newest">
        <Middle><CircleCheck size={30} color={BRAND} /><Big>You have the newest version</Big></Middle>
        <Middle><SecondaryButton label="Check again" onPress={() => void u.check()} /></Middle>
      </Step>
    );
  }
  return <Step key="start"><PrimaryButton label="Check for updates" onPress={() => void u.check()} /></Step>;
}

const Middle = ({ children }: { children: ReactNode }) => <View style={{ alignItems: "center", gap: 6, paddingHorizontal: 12 }}>{children}</View>;

function Big({ children }: { children: ReactNode }) {
  const { colors } = useTheme();
  return <Text accessibilityRole="header" style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 20, textAlign: "center" }}>{children}</Text>;
}

/** Each step comes in with a short rise; in place at once when the phone's reduce motion is on. */
function Step({ children }: { children: ReactNode }) {
  const still = useReducedMotion();
  const a = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    const run = Animated.timing(a, { toValue: 1, duration: still ? 0 : 260, easing: Easing.out(Easing.cubic), useNativeDriver: true });
    run.start();
    return () => run.stop();
  }, [a, still]);
  return (
    <Animated.View accessibilityLiveRegion="polite" style={{ gap: 14, opacity: a, transform: [{ translateY: a.interpolate({ inputRange: [0, 1], outputRange: [10, 0] }) }] }}>
      {children}
    </Animated.View>
  );
}

function Bar({ percent }: { percent: number }) {
  const { colors } = useTheme();
  const still = useReducedMotion();
  const a = useRef(new Animated.Value(percent)).current;
  useEffect(() => {
    const run = Animated.timing(a, { toValue: percent, duration: still ? 0 : 240, easing: Easing.out(Easing.quad), useNativeDriver: false });
    run.start();
    return () => run.stop();
  }, [a, percent, still]);
  return (
    <View accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: 100, now: percent }}
      style={{ height: 8, borderRadius: 4, overflow: "hidden", backgroundColor: colors.border }}>
      <Animated.View style={{ height: 8, borderRadius: 4, backgroundColor: BRAND, width: a.interpolate({ inputRange: [0, 100], outputRange: ["0%", "100%"] }) }} />
    </View>
  );
}
