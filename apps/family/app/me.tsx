import { useEffect, useState } from "react";
import { Pressable, Text, View } from "react-native";
import { router } from "expo-router";
import { AtSign, Compass, Download, History, KeyRound, MonitorSmartphone, ShieldCheck, Smartphone, UserRound, CircleArrowUp } from "lucide-react-native";
import { appendFile } from "@/lib/formFile";
import { ON_WEB } from "@/lib/onWeb";
import { WebPasskeys } from "@/design/WebPasskeys";
import { TourTarget } from "@/design/Tour";
import { ActionSheet, Body, Card, ErrorNote, BRAND, INK, LinkButton, Meta, Row, Rows, Screen, SectionHead, SecondaryButton, Segmented, Skeleton, useToast } from "@/design/ui";
import { FONT } from "@/design/fonts";
import { useTheme, type Preference } from "@/design/theme";
import { errorText } from "@/lib/api";
import { formatDate, formatRelative, labelFor, statusTone } from "@/lib/format";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { installedVersion, updatesAvailable } from "@/lib/updates";
import { getQuietKey } from "@/lib/vault/quiet";
import * as vc from "@/lib/vault/sodium";
import { LockScreenToggle } from "@/design/LockScreenToggle";
import { PhoneLockSetting } from "@/design/PhoneLockSetting";
import { PushToggle } from "@/design/PushToggle";
import { HomeScreenRow } from "@/design/HomeScreenAsk";
import { ExportSheet } from "@/design/ExportSheet";
import { MutedList } from "@/design/MutedList";
import { PhoneAccess } from "@/design/PhoneAccess";
import { AlarmSettings } from "@/design/AlarmSettings";
import { BirthdayToggle } from "@/design/BirthdayToggle";
import { QuietHours } from "@/design/QuietHours";
import { FormSheet } from "@/design/forms";
import { RecoveryEmail } from "@/design/RecoveryEmail";
import { Avatar } from "@/design/Avatar";
import * as ImagePicker from "expo-image-picker";
import { apiUpload } from "@/lib/api";
import { useRefocus } from "@/lib/useRefocus";

const EXPORTS = {
  approvals: { title: "Export my approvals", path: "/approvals/export/?scope=mine" },
  activity: { title: "Export my activity", path: "/activity/export/" },
  dashboard: { title: "Export my dashboard", path: "/dashboards/family-overview/export/" },
} as const;

const APPEARANCES: { id: Preference; label: string }[] = [
  { id: "system", label: "System" },
  { id: "light", label: "Light" },
  { id: "dark", label: "Dark" },
  { id: "gray", label: "Gray" },
];

type Device = { id: string; device_label: string; status: "pending" | "authorised" | "revoked" | "suspended"; verification_method: string; last_seen_at: string | null };
type SessionRow = { id: string; is_current: boolean; device_id?: string | null; device_label: string | null; auth_strength: string; last_activity_at: string; new_sign_in?: boolean };
type Mfa = { required?: boolean; totp_enabled: boolean; recovery_codes_remaining: number };

/** You: appearance, your devices and sessions, and signing out. Same endpoints as the console's Security page. */
export default function MeScreen() {
  const { preference, setPreference } = useTheme();
  const { session, signOut, call, renamed } = useSession();
  const toast = useToast();
  const [exporting, setExporting] = useState<keyof typeof EXPORTS | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [changingPassword, setChangingPassword] = useState(false);
  const [changingUsername, setChangingUsername] = useState(false);
  const me = useApi<{ username_change_from: string | null }>("/auth/session/");
  const usernameFrom = me.data?.username_change_from || null;
  type Choice = { label: string; run: () => Promise<unknown>; done: string; signsOutHere?: boolean };
  const [confirm, setConfirm] = useState<({ title: string } & Choice & { alt?: Choice }) | null>(null);
  const { nameOf, members } = useMemberNames();
  const mine = (members.data || []).find((m) => m.username && m.username === session?.username);
  const [photoVersion, setPhotoVersion] = useState(0);
  const [photoSheet, setPhotoSheet] = useState(false);

  async function choosePhoto() {
    setPhotoSheet(false);
    const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], quality: 0.85, exif: false, allowsEditing: true, aspect: [1, 1] });
    if (r.canceled || !r.assets?.[0]) return;
    const a = r.assets[0];
    const ext = (a.mimeType || "image/jpeg").includes("png") ? "png" : "jpg";
    const form = new FormData();
    await appendFile(form, "photo", { uri: a.uri, name: `photo.${ext}`, type: a.mimeType || "image/jpeg" });
    try {
      await apiUpload("/families/me/photo/", form, session?.token, session?.familyGroupId);
      setPhotoVersion(Date.now());
      void members.reload();
      toast("Photo updated");
    } catch (err) {
      toast(errorText(err));
    }
  }

  async function removePhoto() {
    setPhotoSheet(false);
    try {
      await call("/families/me/photo/", { method: "DELETE" });
      void members.reload();
      toast("Photo removed");
    } catch (err) {
      toast(errorText(err));
    }
  }
  const devices = useApi<Device[]>(ON_WEB ? null : "/auth/devices/");
  const sessions = useApi<SessionRow[]>(ON_WEB ? null : "/auth/sessions/");
  const mfa = useApi<Mfa>(ON_WEB ? null : "/auth/mfa/");
  useRefocus(() => void Promise.all([me.reload(), members.reload(), devices.reload(), sessions.reload(), mfa.reload()]));
  const name = nameOf(session?.username) || session?.username || "";
  const initials = name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]?.toUpperCase()).join("");

  // Most recently used first; the rest behind "Show all" so a long history doesn't bury the page.
  const live = (devices.data || []).filter((d) => d.status !== "revoked").sort((a, b) => (b.last_seen_at || "").localeCompare(a.last_seen_at || ""));
  const [allDevices, setAllDevices] = useState(false);
  const shownDevices = allDevices ? live : live.slice(0, 5);
  const others = (sessions.data || []).filter((s) => !s.is_current).sort((a, b) => b.last_activity_at.localeCompare(a.last_activity_at));
  const [allSessions, setAllSessions] = useState(false);
  const shownSessions = allSessions ? others : others.slice(0, 5);
  const current = (sessions.data || []).find((s) => s.is_current);

  async function clearSearchHistory() {
    try {
      await call("/search/history/", { method: "DELETE" });
      toast("Search history cleared");
    } catch (err) {
      toast(errorText(err));
    }
  }

  async function run(action: () => Promise<unknown>, done: string, signsOutHere = false) {
    setError(null);
    try {
      await action();
      toast(done);
      if (signsOutHere) {
        // Revoking this phone signs it out now, not at the next request.
        void signOut();
        return;
      }
      void devices.reload();
      void sessions.reload();
    } catch (err) {
      setError(errorText(err));
    }
  }

  return (
    <Screen
      back
      title="Me"
      onRefresh={() => {
        void devices.refresh();
        void sessions.reload();
        void mfa.reload();
      }}
      refreshing={devices.refreshing}
    >
      <Card style={{ marginTop: 16 }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 14, padding: 16 }}>
          <TourTarget id="me.photo"><Pressable accessibilityRole="button" accessibilityLabel={mine?.has_photo ? "Change or remove your photo" : "Add a photo"} onPress={() => setPhotoSheet(true)} hitSlop={6}>
            <Avatar letters={initials} size={56} photoOf={mine?.has_photo ? mine.person_id : null} photoVersion={photoVersion || undefined} />
          </Pressable></TourTarget>
          <View style={{ flexShrink: 1 }}>
            <Body style={{ fontFamily: FONT.bold, fontSize: 17 }}>{name}</Body>
            <Meta>{`Signed in as ${session?.username || ""} ${ON_WEB ? "in this browser" : "on this phone"}`}</Meta>
          </View>
        </View>
      </Card>
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}

      <SectionHead title="Appearance" />
      <Segmented label="Appearance" value={preference} onChange={setPreference} options={APPEARANCES} />

      <SectionHead title="Notifications" />
      <PushToggle />
      <HomeScreenRow />
      <View style={{ height: 12 }} />
      {ON_WEB ? null : <LockScreenToggle />}

      <SectionHead title="Quiet hours" />
      <QuietHours />
      <AlarmSettings />

      <BirthdayToggle />
      <PhoneAccess />

      <SectionHead title="Muted" />
      <MutedList />

      <SectionHead title="The app" />
      <Rows>
        <TourTarget id="me.tutorial"><Row icon={Compass} title="Tutorial" meta="A quick look around the app" onPress={() => router.push("/tutorial")} /></TourTarget>
        {updatesAvailable() ? <Row icon={CircleArrowUp} title="App update" meta={`Version ${installedVersion()?.name || ""}`} onPress={() => router.push("/update")} /> : null}
      </Rows>

      <SectionHead title="Your data" />
      <Rows>
        <Row icon={Download} title="Export my approvals" meta="Requests you made and decisions you took" onPress={() => setExporting("approvals")} />
        <Row icon={Download} title="Export my activity" meta="The activity you can see" onPress={() => setExporting("activity")} />
        <Row icon={Download} title="Export my dashboard" meta="The figures on your Home" onPress={() => setExporting("dashboard")} />
        <Row icon={History} title="Clear search history" meta="Searches and recently opened. Also cleared when you sign out" onPress={() => void clearSearchHistory()} />
      </Rows>
      <ExportSheet open={Boolean(exporting)} title={exporting ? EXPORTS[exporting].title : ""} path={exporting ? EXPORTS[exporting].path : ""}
        onClose={() => setExporting(null)} />

      {ON_WEB ? <WebPasskeys /> : <>
      <SectionHead title="Your devices" aside={live.length || undefined} />
      {devices.loading ? <Skeleton rows={2} /> : devices.error ? <ErrorNote message={devices.error} onRetry={devices.refresh} /> : live.length ? (
        <Rows>
          {shownDevices.map((d) => (
            <Row
              key={d.id}
              icon={Smartphone}
              tour="me.devices" title={d.device_label || "A device"}
              meta={d.last_seen_at ? `Last used ${formatRelative(d.last_seen_at)}` : "Not used yet"}
              status={{ label: d.status === "authorised" ? "Approved" : labelFor(d.status), tone: d.status === "authorised" ? "success" : statusTone(d.status) }}
              onPress={() =>
                setConfirm({
                  title: d.device_label || "This device",
                  label: "Revoke this device",
                  done: "Device revoked and its sessions ended",
                  signsOutHere: !!current?.device_id && current.device_id === d.id,
                  run: () => call(`/auth/devices/${d.id}/revoke/`, { method: "POST", body: JSON.stringify({ reason: "Revoked from the family app" }) }),
                })
              }
            />
          ))}
        </Rows>
      ) : (
        <Meta>No devices.</Meta>
      )}
      {live.length > 5 ? (
        <View style={{ alignItems: "flex-start" }}>
          <LinkButton label={allDevices ? "Show fewer" : `Show all ${live.length}`} onPress={() => setAllDevices((v) => !v)} />
        </View>
      ) : null}
      <Meta style={{ marginTop: 8 }}>Revoking a device signs it out. It then needs approving again.</Meta>

      <SectionHead title="Signed in elsewhere" aside={others.length || undefined} />
      {sessions.loading ? <Skeleton rows={1} /> : others.length ? (
        <Rows>
          {shownSessions.map((s) => (
            <Row
              key={s.id}
              icon={MonitorSmartphone}
              title={s.device_label || "Another session"}
              meta={s.new_sign_in ? `New sign-in · active ${formatRelative(s.last_activity_at)}` : `Active ${formatRelative(s.last_activity_at)}`}
              onPress={() =>
                setConfirm(s.new_sign_in ? {
                  title: `${s.device_label || "A new session"}: was this you?`,
                  label: "This wasn't me",
                  done: "Signed out there. Change your password now, under Sign-in protection.",
                  run: () => call(`/auth/sessions/${s.id}/not-me/`, { method: "POST" }),
                  // It was them after all: end it quietly.
                  alt: { label: "End this session", done: "Session ended", run: () => call(`/auth/sessions/${s.id}/revoke/`, { method: "POST" }) },
                } : {
                  title: s.device_label || "This session",
                  label: "End this session",
                  done: "Session ended",
                  run: () => call(`/auth/sessions/${s.id}/revoke/`, { method: "POST" }),
                })
              }
            />
          ))}
        </Rows>
      ) : sessions.error ? (
        <ErrorNote message={sessions.error} onRetry={sessions.reload} />
      ) : (
        <Meta>{current ? "Only this phone is signed in." : "No other sessions."}</Meta>
      )}
      {others.length > 5 ? (
        <View style={{ alignItems: "flex-start" }}>
          <LinkButton label={allSessions ? "Show fewer" : `Show all ${others.length}`} onPress={() => setAllSessions((v) => !v)} />
        </View>
      ) : null}

      {mfa.data ? (
        <>
          <SectionHead title="Sign-in protection" />
          <Rows>
            <Row
              icon={ShieldCheck}
              title={mfa.data.totp_enabled ? "Authenticator app is on" : "Authenticator app is off"}
              meta={mfa.data.totp_enabled ? `${mfa.data.recovery_codes_remaining} recovery codes left` : mfa.data.required === false ? "Optional for you. Tap to turn it on." : "Required for every adult in the family. Tap to turn it on."}
              status={{ label: mfa.data.totp_enabled ? "On" : "Off", tone: mfa.data.totp_enabled ? "success" : mfa.data.required === false ? "neutral" : "warning" }}
              onPress={() => router.push("/two-step")}
            />
            <Row icon={UserRound} title="Your details" meta="Name, date of birth, work and more" onPress={() => router.push("/my-details")} />
            <Row icon={AtSign} title="Change username" meta={usernameFrom ? `${session?.username || ""} · You can change it again on ${formatDate(usernameFrom)}` : session?.username || ""}
              onPress={usernameFrom ? undefined : () => setChangingUsername(true)} />
            <Row icon={KeyRound} title="Change password" meta="Signs you out everywhere else" onPress={() => setChangingPassword(true)} />
          </Rows>
          <PhoneLockSetting />
        </>
      ) : null}

      </>}

      <SectionHead title={ON_WEB ? "Email" : "Email for password resets"} />
      <RecoveryEmail />

      {ON_WEB ? null : <KeyCodes username={session?.username || ""} />}

      <SectionHead title="Signing out" />
      <Body tone="secondary" style={{ marginBottom: 12 }}>{ON_WEB ? "Signs you out in this browser." : "Ends this session on this phone. Your vault stays encrypted here."}</Body>
      <View style={{ alignItems: "flex-start" }}>
        <SecondaryButton
          danger
          label={busy ? "Signing out…" : "Sign out"}
          disabled={busy}
          onPress={() => {
            setBusy(true);
            void signOut();
          }}
        />
      </View>

      <ActionSheet
        open={photoSheet}
        title="Your photo"
        onClose={() => setPhotoSheet(false)}
        actions={[
          { label: mine?.has_photo ? "Choose a new photo" : "Choose a photo", onPress: () => void choosePhoto() },
          ...(mine?.has_photo ? [{ label: "Remove photo", destructive: true, onPress: () => void removePhoto() }] : []),
        ]}
      />

      <FormSheet
        open={changingUsername}
        title="Change username"
        intro="You sign in with the new one from now on. You can change it once a month."
        fields={[
          { name: "username", label: "New username", required: true, asTyped: true, hint: "3 to 30 letters, numbers, dots, dashes or underscores." },
          { name: "password", label: "Your password", required: true, secure: true },
        ]}
        submitLabel="Change username"
        onSubmit={async (v) => {
          const out = await call<{ username: string; former_usernames: string[] }>("/auth/username/change/", {
            method: "POST", body: JSON.stringify({ username: v.username, password: v.password }),
          });
          await renamed(out);
          void me.reload();
          toast(`Your username is now ${out.username}.`);
        }}
        onClose={() => setChangingUsername(false)}
      />

      <FormSheet
        open={changingPassword}
        title="Change password"
        intro="Your other sessions are signed out, so anyone else using your account is shut out."
        fields={[
          { name: "current_password", label: "Current password", required: true, secure: true },
          { name: "new_password", label: "New password", required: true, secure: true, hint: "At least 12 characters." },
          { name: "again", label: "New password again", required: true, secure: true },
        ]}
        submitLabel="Change password"
        onSubmit={async (v) => {
          if (v.new_password !== v.again) throw new Error("The new passwords don't match.");
          const out = await call<{ other_sessions_ended: number }>("/auth/password/change/", {
            method: "POST", body: JSON.stringify({ current_password: v.current_password, new_password: v.new_password }),
          });
          toast(out.other_sessions_ended ? `Password changed. ${out.other_sessions_ended} other session${out.other_sessions_ended === 1 ? "" : "s"} signed out.` : "Password changed.");
          void sessions.reload();
        }}
        onClose={() => setChangingPassword(false)}
      />

      <ActionSheet
        open={Boolean(confirm)}
        title={confirm?.title || ""}
        onClose={() => setConfirm(null)}
        actions={confirm ? [
          { label: confirm.label, destructive: true, onPress: () => void run(confirm.run, confirm.done, confirm.signsOutHere) },
          ...(confirm.alt ? [{ label: confirm.alt.label, onPress: () => void run(confirm.alt!.run, confirm.alt!.done) }] : []),
        ] : []}
      />
    </Screen>
  );
}


/**
 * Your key codes (vault security review H1). Someone who may pass a vault to you can compare
 * these with what their phone shows, so they know it's sealed to you and nobody else.
 * Everyone has them, so being asked doesn't mean anything in particular.
 */
function KeyCodes({ username }: { username: string }) {
  const [codes, setCodes] = useState<{ label: string; code: string }[] | null>(null);
  const keyset = useApi<{ exists?: boolean; public_key?: string }>("/vault/keyset/");
  useEffect(() => {
    if (!username || keyset.loading) return;
    void (async () => {
      try {
        const s = await vc.loadSodium();
        const out: { label: string; code: string }[] = [];
        const quiet = await getQuietKey(username);
        if (quiet) out.push({ label: "This phone", code: vc.keyCode(s, vc.b64(s, quiet.publicKey)) });
        if (keyset.data?.public_key) out.push({ label: "Your vault", code: vc.keyCode(s, keyset.data.public_key) });
        setCodes(out);
      } catch {
        setCodes([]); // no vault support on this build
      }
    })();
  }, [username, keyset.loading, keyset.data]);
  if (!codes?.length) return null;
  return (
    <>
      <SectionHead title="Your key codes" />
      <Body tone="secondary" style={{ marginBottom: 8 }}>
        If a family member asks, read them these. It lets them check their phone is talking to yours.
      </Body>
      <Rows>
        {codes.map((c) => (
          <Row key={c.label} icon={ShieldCheck} title={c.code} meta={c.label} />
        ))}
      </Rows>
    </>
  );
}
