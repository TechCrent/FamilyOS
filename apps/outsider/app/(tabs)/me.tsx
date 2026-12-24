import { useState } from "react";
import { View } from "react-native";
import { router } from "expo-router";
import { AtSign, BellOff, CircleHelp, Compass, Contact, KeyRound, ShieldCheck, UserRound, CircleArrowUp } from "lucide-react-native";
import { Body, Card, ErrorNote, Meta, Row, Rows, Screen, SecondaryButton, SectionHead, Segmented, Skeleton } from "@/design/ui";
import { FONT } from "@/design/fonts";
import { useTheme, type Preference } from "@/design/theme";
import { ProfilePhoto } from "@/design/ProfilePhoto";
import { TourTarget } from "@/design/Tour";
import type { MyProfile } from "@/lib/circle";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { installedVersion, updatesAvailable } from "@/lib/updates";

const APPEARANCES: { id: Preference; label: string }[] = [
  { id: "system", label: "System" },
  { id: "light", label: "Light" },
  { id: "dark", label: "Dark" },
];

/** Me: your profile at the top, then settings, as in the family app. */
export default function MeScreen() {
  const { session, signOut } = useSession();
  const { preference, setPreference } = useTheme();
  const me = useApi<MyProfile>("/circle/me/");
  const mfa = useApi<{ totp_enabled: boolean }>("/auth/mfa/");
  const [busy, setBusy] = useState(false);

  return (
    <Screen title="Me" onRefresh={() => { void me.refresh(); void mfa.refresh(); }} refreshing={me.refreshing}>
      {me.loading ? <View style={{ marginTop: 12 }}><Skeleton rows={1} /></View> : me.error ? <ErrorNote message={me.error} onRetry={me.refresh} /> : me.data ? (
        <Card style={{ marginTop: 12 }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: 14, padding: 16 }}>
            <ProfilePhoto profile={me.data} size={64} />
            <View style={{ flexShrink: 1, gap: 2 }}>
              <Body style={{ fontFamily: FONT.bold, fontSize: 19 }}>{me.data.name}</Body>
              <Meta>{`@${me.data.username}`}</Meta>
            </View>
          </View>
        </Card>
      ) : null}

      <SectionHead title="You" />
      <Rows>
        <Row icon={Contact} title="Profile" meta="Your photo, phone and email" onPress={() => router.push("/profile")} />
        <Row icon={UserRound} title="Your details" meta="Username, password, phone and email" onPress={() => router.push("/my-details")} />
      </Rows>

      <SectionHead title="Appearance" />
      <Segmented label="Appearance" value={preference} onChange={setPreference} options={APPEARANCES} />

      <SectionHead title="Settings" />
      <Rows>
        <Row icon={BellOff} title="Notifications" meta="Quiet hours, muted and the lock screen" onPress={() => router.push("/quiet-hours")} />
        <Row
          icon={ShieldCheck}
          title="Security"
          meta="Two-step sign-in, your password, phones and sign-ins"
          status={mfa.data ? { label: mfa.data.totp_enabled ? "Two-step on" : "Two-step off", tone: mfa.data.totp_enabled ? "success" : "warning" } : null}
          onPress={() => router.push("/security")}
        />
        <Row icon={AtSign} title="Change username" onPress={() => router.push("/username")} />
        <Row icon={KeyRound} title="Change password" onPress={() => router.push("/password")} />
        <TourTarget id="me.tutorial"><Row icon={Compass} title="Tutorial" onPress={() => router.push("/tutorial")} /></TourTarget>
        {updatesAvailable() ? <Row icon={CircleArrowUp} title="App update" meta={`Version ${installedVersion()?.name || ""}`} onPress={() => router.push("/update")} /> : null}
        <Row icon={CircleHelp} title="Help" onPress={() => router.push("/help")} />
      </Rows>

      <SectionHead title="Signing out" />
      <Body tone="secondary" style={{ marginBottom: 12 }}>{`Signed in as ${session?.username || ""} on this phone.`}</Body>
      <View style={{ alignItems: "flex-start" }}>
        <SecondaryButton danger label={busy ? "Signing out…" : "Sign out"} disabled={busy} onPress={() => { setBusy(true); void signOut(); }} />
      </View>
    </Screen>
  );
}
