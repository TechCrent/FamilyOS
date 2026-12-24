import { useState } from "react";
import { Text, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import QRCode from "react-native-qrcode-svg";
import { Body, Card, Chips, ErrorNote, FooterButton, LinkButton, Meta, PrimaryButton, Screen, SecondaryButton, TextField, Title, useToast } from "@/design/ui";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { errorText } from "@/lib/api";
import type { MyCircle } from "@/lib/circle";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

const QR_SIZE = 240;

/** The QR to show the person being invited. The code inside it can't be shown again, only replaced. */
function InviteQr({ name, link, onNew, onWithdraw }: { name: string; link: string; onNew: () => void; onWithdraw: () => void }) {
  return (
    <>
      <Title size={22}>Show this to {name}</Title>
      <Body tone="secondary">They scan it, install the app and wait. The console approves.</Body>
      <Card style={{ alignItems: "center", paddingVertical: 24 }}>
        <View accessible accessibilityRole="image" accessibilityLabel={`Invite code for ${name}`}
          style={{ padding: 12, backgroundColor: "#FFFFFF", borderRadius: 12 }}>
          <QRCode value={link} size={QR_SIZE} />
        </View>
      </Card>
      <Meta>Works on one phone, for 7 days.</Meta>
      <SecondaryButton label="Make a new code" onPress={onNew} />
      <LinkButton label="Withdraw the invite" danger onPress={onWithdraw} />
    </>
  );
}

/** Invite someone into the Circle: fill in who they are, then show the QR. Opened with an id, it makes a new QR for
 * an invite no phone has scanned yet. */
export default function CircleInviteScreen() {
  const params = useLocalSearchParams<{ id?: string; name?: string }>();
  const { call } = useSession();
  const { colors } = useTheme();
  const toast = useToast();
  const mine = useApi<MyCircle>("/circle/mine/");
  const [inviteId, setInviteId] = useState<string | null>(params.id || null);
  const [link, setLink] = useState<string | null>(null);
  const [name, setName] = useState(params.name || "");
  const [phone, setPhone] = useState("");
  const [type, setType] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const types = mine.data?.types || [];

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const create = () => run(async () => {
    const made = await call<{ id: string; link: string }>("/circle/mine/invites/", {
      method: "POST",
      body: JSON.stringify({ legal_name: name.trim(), phone: phone.trim(), types: type ? [type] : [], note: note.trim() }),
    });
    setInviteId(made.id);
    setLink(made.link);
  });

  const newCode = () => run(async () => {
    const made = await call<{ link: string }>(`/circle/mine/invites/${inviteId}/code/`, { method: "POST" });
    setLink(made.link);
  });

  const withdraw = () => run(async () => {
    await call(`/circle/mine/requests/${inviteId}/withdraw/`, { method: "POST" });
    toast("Invite withdrawn");
    router.back();
  });

  if (inviteId) {
    return (
      <Screen title="Invite" back>
        {error ? <ErrorNote message={error} /> : null}
        {link ? (
          <InviteQr name={name || "them"} link={link} onNew={() => void newCode()} onWithdraw={() => void withdraw()} />
        ) : (
          <>
            <Body tone="secondary">The old code can't be shown again. Make a new one to show {name || "them"}.</Body>
            <PrimaryButton label="Make a new code" busy={busy} onPress={() => void newCode()} />
            <LinkButton label="Withdraw the invite" danger onPress={() => void withdraw()} />
          </>
        )}
      </Screen>
    );
  }

  return (
    <Screen title="Invite someone" back
      footer={<FooterButton label="Show the QR code" busy={busy} disabled={!name.trim() || !type} onPress={() => void create()} />}>
      {error ? <ErrorNote message={error} /> : null}
      <TextField label="Their full name" value={name} onChangeText={setName} autoCapitalize="words" />
      <TextField label="Phone (optional)" value={phone} onChangeText={setPhone} keyboardType="phone-pad" />
      {types.length ? (
        <View style={{ gap: 6, marginBottom: 18 }}>
          <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 14 }}>Who they are</Text>
          <Chips label="Who they are" value={type} options={types.map((t) => ({ id: t.id, label: t.name }))} onChange={setType} />
        </View>
      ) : null}
      <TextField label="Note for the console (optional)" value={note} onChangeText={setNote} multiline />
    </Screen>
  );
}
