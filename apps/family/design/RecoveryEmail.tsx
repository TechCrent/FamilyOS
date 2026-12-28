/**
 * Your email for getting back in (R4), in Me. "Forgot your password?" can only send a link to an
 * address you've confirmed here with the code it was sent.
 */
import { useState } from "react";
import { Mail } from "lucide-react-native";
import { ON_WEB } from "@/lib/onWeb";
import { ActionSheet, ErrorNote, LinkButton, Row, Rows, Skeleton, useToast } from "./ui";
import { FormSheet } from "./forms";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type Contact = { id: string; kind: string; address: string; verified: boolean; code_waiting?: boolean };

export function RecoveryEmail() {
  const { call } = useSession();
  const toast = useToast();
  const list = useApi<{ contacts: Contact[] }>("/notifications/contacts/");
  const [adding, setAdding] = useState(false);
  const [confirming, setConfirming] = useState<Contact | null>(null);
  const [chosen, setChosen] = useState<Contact | null>(null);

  const emails = (list.data?.contacts || []).filter((c) => c.kind === "email");

  async function act(fn: () => Promise<unknown>, done: string) {
    try {
      await fn();
      toast(done);
      list.refresh();
    } catch (err) {
      toast(errorText(err));
    }
  }

  if (list.loading && !list.data) return <Skeleton rows={1} />;
  if (list.error) return <ErrorNote message={list.error} onRetry={list.refresh} />;

  return (
    <>
      {emails.length ? (
        <Rows>
          {emails.map((c) => (
            <Row
              key={c.id}
              icon={Mail}
              title={c.address}
              meta={c.verified ? (ON_WEB ? "Your notices can come here" : "Password reset links come here") : c.code_waiting === false ? "Send yourself a code to confirm it" : "Enter the code we emailed to confirm it"}
              status={{ label: c.verified ? "Confirmed" : "Not confirmed", tone: c.verified ? "success" : "warning" }}
              onPress={() => setChosen(c)}
            />
          ))}
        </Rows>
      ) : null}
      <LinkButton label={emails.length ? "Add another email" : ON_WEB ? "Add an email" : "Add an email for password resets"} onPress={() => setAdding(true)} />

      <FormSheet
        open={adding}
        title="Add an email"
        intro={ON_WEB ? "We'll send a code to confirm it's yours." : "We'll send a code to confirm it's yours. Password reset links only go to confirmed addresses."}
        fields={[{ name: "address", label: "Email address", required: true, hint: "For example you@example.com" }]}
        submitLabel="Send code"
        onSubmit={async (v) => {
          const c = await call<Contact>("/notifications/contacts/", { method: "POST", body: JSON.stringify({ address: v.address }) });
          toast(`Code sent to ${c.address}`);
          list.refresh();
          setConfirming(c);
        }}
        onClose={() => setAdding(false)}
      />

      <FormSheet
        open={Boolean(confirming)}
        title="Confirm your email"
        intro={confirming ? `Enter the 6-digit code sent to ${confirming.address}.` : undefined}
        fields={[{ name: "code", label: "Code", required: true, keyboard: "numbers-and-punctuation" }]}
        submitLabel="Confirm"
        onSubmit={async (v) => {
          if (!confirming) return;
          await call(`/notifications/contacts/${confirming.id}/`, { method: "POST", body: JSON.stringify({ action: "verify", code: v.code }) });
          toast("Email confirmed");
          list.refresh();
        }}
        onClose={() => setConfirming(null)}
      />

      <ActionSheet
        open={Boolean(chosen)}
        title={chosen?.address || ""}
        onClose={() => setChosen(null)}
        actions={chosen ? [
          // An address that was never confirmed can be confirmed, sent a new code, or taken away.
          ...(chosen.verified ? [] : [
            ...(chosen.code_waiting === false ? [] : [{ label: "Enter the code", onPress: () => setConfirming(chosen) }]),
            { label: chosen.code_waiting === false ? "Send a code" : "Send the code again", onPress: () => void act(() => call(`/notifications/contacts/${chosen.id}/`, { method: "POST", body: JSON.stringify({ action: "resend" }) }), `Code sent to ${chosen.address}`) },
          ]),
          {
            label: "Remove this email",
            destructive: true,
            onPress: () => void act(() => call(`/notifications/contacts/${chosen.id}/`, { method: "DELETE" }), "Email removed"),
          },
        ] : []}
      />
    </>
  );
}
