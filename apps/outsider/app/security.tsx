import { useState } from "react";
import { View } from "react-native";
import { router } from "expo-router";
import { KeyRound, MonitorSmartphone, ShieldCheck, Smartphone, Mail } from "lucide-react-native";
import { TourTarget } from "@/design/Tour";
import { ActionSheet, ErrorNote, Meta, Row, Rows, Screen, SectionHead, Skeleton, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { formatRelative } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { PhoneLockSetting } from "@/design/PhoneLockSetting";

type Device = { id: string; device_label: string; status: string; last_seen_at?: string | null };
type SessionRow = { id: string; is_current: boolean; device_id?: string | null; device_label: string | null; last_activity_at: string; new_sign_in?: boolean };
type Mfa = { totp_enabled: boolean; recovery_codes_remaining?: number };

const STATUS: Record<string, { label: string; tone: "success" | "warning" | "neutral" }> = {
  authorised: { label: "Approved", tone: "success" },
  pending: { label: "Waiting for approval", tone: "warning" },
  revoked: { label: "Removed", tone: "neutral" },
};

/** Security: two-step sign-in, password, your phones and where you're signed in. */
export default function SecurityScreen() {
  const { call, signOut } = useSession();
  const toast = useToast();
  const devices = useApi<Device[]>("/auth/outside/devices/");
  const sessions = useApi<SessionRow[]>("/auth/sessions/");
  const mfa = useApi<Mfa>("/auth/mfa/");
  type Choice = { label: string; done: string; run: () => Promise<unknown>; mine?: boolean };
  const [confirm, setConfirm] = useState<({ title: string } & Choice & { alt?: Choice }) | null>(null);
  const [error, setError] = useState<string | null>(null);

  const live = (devices.data || []).filter((d) => d.status !== "revoked");
  const others = (sessions.data || []).filter((s) => !s.is_current);
  const current = (sessions.data || []).find((s) => s.is_current);

  async function run(useAlt = false) {
    const c = useAlt ? confirm?.alt : confirm;
    setConfirm(null);
    if (!c) return;
    setError(null);
    try {
      await c.run();
      toast(c.done);
      if (c.mine) {
        await signOut();
        return;
      }
      await Promise.all([devices.refresh(), sessions.refresh()]);
    } catch (err) {
      setError(errorText(err));
    }
  }

  return (
    <Screen back title="Security" onRefresh={() => { void devices.refresh(); void sessions.refresh(); void mfa.refresh(); }} refreshing={devices.refreshing}>
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}

      <SectionHead title="Sign-in protection" />
      <Rows>
        <Row
          icon={ShieldCheck}
          title={mfa.data?.totp_enabled ? "Two-step sign-in is on" : "Two-step sign-in is off"}
          meta={mfa.data?.totp_enabled ? `${mfa.data.recovery_codes_remaining ?? 0} recovery codes left` : "A code from an authenticator app as well as your password. Tap to turn it on."}
          status={mfa.data ? { label: mfa.data.totp_enabled ? "On" : "Off", tone: mfa.data.totp_enabled ? "success" : "warning" } : null}
          onPress={() => router.push("/two-step")}
        />
        <Row icon={KeyRound} title="Change password" onPress={() => router.push("/password")} />
        <Row icon={Mail} title="Email for password resets" onPress={() => router.push("/email")} />
      </Rows>
      <PhoneLockSetting />

      <SectionHead title="Your phones" aside={live.length || undefined} />
      {devices.loading ? <Skeleton rows={2} /> : devices.error ? <ErrorNote message={devices.error} onRetry={devices.refresh} /> : live.length ? (
        <TourTarget id="security.phones"><Rows>
          {live.map((d) => {
            // By device id, not label, so it's found among several phones.
            const mine = Boolean(current?.device_id && current.device_id === d.id);
            return (
              <Row
                key={d.id}
                icon={Smartphone}
                title={d.device_label || "A phone"}
                meta={d.last_seen_at ? `Last used ${formatRelative(d.last_seen_at)}` : "Not used yet"}
                status={STATUS[d.status] || { label: d.status, tone: "neutral" }}
                onPress={() => setConfirm({
                  title: d.device_label || "This phone",
                  label: "Remove this phone",
                  done: "Phone removed and signed out",
                  mine,
                  run: () => call(`/auth/devices/${d.id}/revoke/`, { method: "POST", body: JSON.stringify({ reason: "Removed in Family Circle" }) }),
                })}
              />
            );
          })}
        </Rows></TourTarget>
      ) : <Meta>No phones.</Meta>}
      <Meta style={{ marginTop: 8 }}>Remove a phone you no longer use.</Meta>

      <SectionHead title="Signed in elsewhere" aside={others.length || undefined} />
      {sessions.loading ? <Skeleton rows={1} /> : others.length ? (
        <Rows>
          {others.map((s) => (
            <Row
              key={s.id}
              icon={MonitorSmartphone}
              title={s.device_label || "Another sign-in"}
              meta={s.new_sign_in ? `New sign-in · active ${formatRelative(s.last_activity_at)}` : `Active ${formatRelative(s.last_activity_at)}`}
              onPress={() => setConfirm(s.new_sign_in ? {
                title: `${s.device_label || "A new sign-in"}: was this you?`,
                label: "This wasn't me",
                done: "Signed out there. Change your password now.",
                run: () => call(`/auth/sessions/${s.id}/not-me/`, { method: "POST" }),
                // It was them after all: sign it out quietly.
                alt: { label: "Sign it out", done: "Signed out", run: () => call(`/auth/sessions/${s.id}/revoke/`, { method: "POST" }) },
              } : {
                title: s.device_label || "This sign-in",
                label: "Sign it out",
                done: "Signed out",
                run: () => call(`/auth/sessions/${s.id}/revoke/`, { method: "POST" }),
              })}
            />
          ))}
        </Rows>
      ) : sessions.error ? <ErrorNote message={sessions.error} onRetry={sessions.refresh} /> : <Meta>Only this phone is signed in.</Meta>}

      <ActionSheet
        open={Boolean(confirm)}
        title={confirm?.title || ""}
        onClose={() => setConfirm(null)}
        actions={confirm ? [
          { label: confirm.label, destructive: true, onPress: () => void run() },
          ...(confirm.alt ? [{ label: confirm.alt.label, onPress: () => void run(true) }] : []),
        ] : []}
      />
    </Screen>
  );
}
