import { useState } from "react";
import { Text, View } from "react-native";
import * as Clipboard from "expo-clipboard";
import { router } from "expo-router";
import { KeyRound, RotateCcwKey, UserRound } from "lucide-react-native";
import { errorText } from "@/lib/api";
import { deviceLabel } from "@/lib/device";
import { formatRelative } from "@/lib/format";
import { createPasskey, type Challenge } from "@/lib/passkey";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { ActionSheet, Body, ErrorNote, Meta, Row, Rows, SecondaryButton, SectionHead, Skeleton, useToast } from "@/design/ui";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";

type Passkey = { id: string; label: string; synced: boolean; created_at: string; last_used_at: string | null };

/** Web version only, on Me: your passkeys and recovery codes, in place of the phone's devices and password. */
export function WebPasskeys() {
  const { colors } = useTheme();
  const { call } = useSession();
  const toast = useToast();
  const passkeys = useApi<Passkey[]>("/family-web/passkeys/");
  const [removing, setRemoving] = useState<Passkey | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function attempt(work: () => Promise<void>) {
    setError(null);
    try {
      await work();
    } catch (err) {
      setError(errorText(err));
    }
  }

  const add = () => attempt(async () => {
    const challenge = await call<Challenge>("/family-web/passkeys/options/", { method: "POST" });
    const credential = await createPasskey(challenge);
    await call("/family-web/passkeys/", { method: "POST", body: JSON.stringify({ challenge_id: challenge.challenge_id, credential, label: deviceLabel() }) });
    toast("Passkey added");
    void passkeys.reload();
  });

  const remove = (passkey: Passkey) => attempt(async () => {
    await call(`/family-web/passkeys/?id=${passkey.id}`, { method: "DELETE" });
    toast("Passkey removed");
    void passkeys.reload();
  });

  const newCodes = () => attempt(async () => {
    const out = await call<{ recovery_codes: string[] }>("/family-web/recovery-codes/", { method: "POST" });
    setCodes(out.recovery_codes);
  });

  return (
    <>
      <SectionHead title="Passkeys" aside={passkeys.data?.length || undefined} />
      {passkeys.loading ? <Skeleton rows={1} /> : passkeys.error ? <ErrorNote message={passkeys.error} onRetry={passkeys.reload} /> : (
        <Rows>
          {(passkeys.data || []).map((p) => (
            <Row key={p.id} icon={KeyRound} title={p.label || "A passkey"} meta={p.last_used_at ? `Last used ${formatRelative(p.last_used_at)}` : "Not used yet"} onPress={() => setRemoving(p)} />
          ))}
        </Rows>
      )}
      <View style={{ alignItems: "flex-start", marginTop: 12, gap: 12 }}>
        <SecondaryButton label="Add a passkey" onPress={() => void add()} />
        {error ? <ErrorNote message={error} /> : null}
      </View>

      <SectionHead title="Your account" />
      <Rows>
        <Row icon={UserRound} title="Your details" meta="Name, date of birth, work and more" onPress={() => router.push("/my-details")} />
        <Row icon={RotateCcwKey} title="New recovery codes" meta="Your old codes stop working" onPress={() => void newCodes()} />
      </Rows>
      {codes ? (
        <View style={{ marginTop: 12, gap: 10, alignItems: "flex-start" }}>
          <Body tone="secondary">Shown once. Keep them somewhere safe, not on this device.</Body>
          <Text selectable style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 16, lineHeight: 28 }}>{codes.join("\n")}</Text>
          <SecondaryButton label="Copy them" onPress={() => void Clipboard.setStringAsync(codes.join("\n")).then(() => toast("Copied"))} />
        </View>
      ) : null}
      <Meta style={{ marginTop: 8 }}>A recovery code gets you back in if you lose your passkey.</Meta>

      <ActionSheet open={Boolean(removing)} title={removing?.label || "This passkey"} onClose={() => setRemoving(null)}
        actions={removing ? [{ label: "Remove this passkey", destructive: true, onPress: () => void remove(removing) }] : []} />
    </>
  );
}
