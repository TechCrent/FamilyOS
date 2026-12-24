import { useState } from "react";
import { View } from "react-native";
import { Mail } from "lucide-react-native";
import { ActionSheet, ErrorNote, LinkButton, Meta, PrimaryButton, Row, Rows, Screen, SectionHead, Skeleton, TextField, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type Contact = { id: string; kind: string; address: string; verified: boolean };

/** Your email for password resets (R4). A reset link only goes to an address you've confirmed with its code. */
export default function EmailScreen() {
  const { call } = useSession();
  const toast = useToast();
  const list = useApi<{ contacts: Contact[] }>("/notifications/contacts/");
  const [address, setAddress] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [chosen, setChosen] = useState<Contact | null>(null);

  const emails = (list.data?.contacts || []).filter((c) => c.kind === "email");
  const waiting = emails.find((c) => !c.verified) || null;

  /** True when it worked: what was typed is kept when it didn't, so it can be fixed and sent again. */
  async function act(fn: () => Promise<unknown>, done: string): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      await fn();
      toast(done);
      list.refresh();
      return true;
    } catch (err) {
      setError(errorText(err));
      return false;
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen back title="Email for password resets" bell={false}>
      <Meta style={{ marginTop: 12, marginBottom: 12 }}>
        Password reset links go here. We send a code first.
      </Meta>
      {list.loading && !list.data ? <Skeleton rows={1} /> : null}
      {list.error ? <ErrorNote message={list.error} onRetry={list.refresh} /> : null}
      {emails.length ? (
        <>
          <SectionHead title="Your emails" />
          <Rows>
            {emails.map((c) => (
              <Row
                key={c.id}
                icon={Mail}
                title={c.address}
                meta={c.verified ? "Reset links come here" : "Waiting for the code"}
                status={{ label: c.verified ? "Confirmed" : "Not confirmed", tone: c.verified ? "success" : "warning" }}
                onPress={() => setChosen(c)}
              />
            ))}
          </Rows>
        </>
      ) : null}

      <View style={{ marginTop: 16 }}>
        {waiting ? (
          <>
            <TextField label={`Code sent to ${waiting.address}`} value={code} onChangeText={setCode} keyboardType="number-pad" />
            {error ? <View style={{ marginBottom: 12 }}><ErrorNote message={error} /></View> : null}
            <PrimaryButton
              label="Confirm"
              busy={busy}
              disabled={code.trim().length < 6}
              onPress={() => void act(() => call(`/notifications/contacts/${waiting.id}/`, { method: "POST", body: JSON.stringify({ action: "verify", code: code.trim() }) }), "Email confirmed").then((ok) => { if (ok) setCode(""); })}
            />
            <View style={{ marginTop: 12, alignItems: "flex-start" }}>
              <LinkButton label="Send the code again" onPress={() => void act(() => call(`/notifications/contacts/${waiting.id}/`, { method: "POST", body: JSON.stringify({ action: "resend" }) }), "Code sent again")} />
            </View>
          </>
        ) : (
          <>
            <TextField label="Email address" value={address} onChangeText={setAddress} keyboardType="email-address" autoCapitalize="none" autoComplete="email" />
            {error ? <View style={{ marginBottom: 12 }}><ErrorNote message={error} /></View> : null}
            <PrimaryButton
              label="Send code"
              busy={busy}
              disabled={!address.includes("@")}
              onPress={() => void act(() => call("/notifications/contacts/", { method: "POST", body: JSON.stringify({ address: address.trim() }) }), "Code sent").then((ok) => { if (ok) setAddress(""); })}
            />
          </>
        )}
      </View>

      <ActionSheet
        open={Boolean(chosen)}
        title={chosen?.address || ""}
        onClose={() => setChosen(null)}
        actions={chosen ? [{
          label: "Remove this email",
          destructive: true,
          onPress: () => void act(() => call(`/notifications/contacts/${chosen.id}/`, { method: "DELETE" }), "Email removed"),
        }] : []}
      />
    </Screen>
  );
}
