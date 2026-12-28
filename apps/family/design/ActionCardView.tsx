import { useState } from "react";
import { Linking, View } from "react-native";
import { router } from "expo-router";
import { ON_WEB } from "@/lib/onWeb";
import { errorText } from "@/lib/api";
import { setRings } from "@/lib/rings";
import { AREA_ROUTES, type ActionCard } from "@/lib/assistant";
import { routeFor } from "@/lib/navigation";
import { useSession } from "@/lib/session";
import { EditCard } from "./EditCard";
import { Body, Card, LinkButton, Meta, PrimaryButton, SecondaryButton, Tag, TextField, useToast } from "./ui";

/**
 * A card FamilyAI prepared (stage 2). It shows exactly what will happen; nothing happens until Confirm. The app
 * sends back the fingerprint of the card it showed, so a card changed after it was shown is refused.
 */
export function ActionCardView({ card, onChange }: { card: ActionCard; onChange: (next: ActionCard) => void }) {
  const { call } = useSession();
  const toast = useToast();
  const [busy, setBusy] = useState<"confirm" | "cancel" | null>(null);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [editing, setEditing] = useState(false);
  const waiting = card.status === "waiting" && new Date(card.expires_at).getTime() > Date.now();

  async function decide(what: "confirm" | "cancel") {
    setBusy(what);
    try {
      const body = what === "confirm" ? { fingerprint: card.fingerprint, password, code } : {};
      const next = await call<ActionCard>(`/assistant/actions/${card.id}/${what}/`, { method: "POST", body: JSON.stringify(body) });
      onChange(next);
      if (next.status === "done" && next.result.type === "AssistantReminder") void setRings(call);
      if (what === "confirm" && next.status === "done" && next.result.open) open(next);
    } catch (err) {
      toast(errorText(err, "That didn't work. Try again."));
    } finally {
      setBusy(null);
    }
  }

  function open(c: ActionCard) {
    const o = c.result.open;
    if (c.result.area && AREA_ROUTES[c.result.area]) {
      router.push(AREA_ROUTES[c.result.area]);
      return;
    }
    if (o?.type === "Conversation") {
      router.push({ pathname: "/conversation/[id]", params: { id: o.id, draft: o.draft } });
      return;
    }
    const place = c.result.id && c.result.type ? routeFor({ kind: "record", type: c.result.type, id: c.result.id }) : null;
    if (place) router.push(place);
  }

  const status = waiting ? null : card.status === "waiting" ? "Expired" : card.status_label;
  return (
    <Card style={{ padding: 14 }}>
      <View accessible accessibilityLabel={`${card.title} ${card.rows.map(([k, v]) => `${k}: ${v}`).join(". ")}`}>
        <Body style={{ fontWeight: "600" }}>{card.title}</Body>
        {card.rows.map(([label, value]) => (
          <View key={label} style={/^\d+$/.test(label) ? { marginTop: 6, flexDirection: "row", alignItems: "flex-start", gap: 10 } : { marginTop: 6 }}>
            <Meta>{label}</Meta>
            <Body style={{ flexShrink: 1 }}>{value}</Body>
          </View>
        ))}
      </View>
      {waiting && card.phone ? (
        <View style={{ marginTop: 10 }}>
          <Meta>Confirm this in FamilyAI, on the phone that does it.</Meta>
          <LinkButton label="Open FamilyAI" onPress={() => void Linking.openURL(card.conversation ? `familyai:///?chat=${encodeURIComponent(card.conversation)}` : "familyai://")
            .catch(() => toast("FamilyAI isn't on this phone."))} />
        </View>
      ) : waiting ? (
        <>
          {card.sensitive && !ON_WEB ? (
            <View style={{ marginTop: 12, gap: 8 }}>
              <TextField label="Your password" value={password} onChangeText={setPassword} secureTextEntry autoComplete="password" />
              <TextField label="Authenticator code, if you use one" value={code} onChangeText={setCode} keyboardType="number-pad" maxLength={8} />
            </View>
          ) : null}
          <View style={{ marginTop: 12, flexDirection: "row", gap: 10 }}>
            <View style={{ flex: 1 }}>
              {card.missing?.length ? <PrimaryButton label="Fill in the rest" disabled={busy !== null} onPress={() => setEditing(true)} /> : (
                <PrimaryButton label="Confirm" busy={busy === "confirm"} disabled={busy !== null || (card.sensitive && !password)}
                  onPress={() => void decide("confirm")} />
              )}
            </View>
            <View style={{ flex: 1 }}>
              <SecondaryButton label="Cancel" disabled={busy !== null} onPress={() => void decide("cancel")} />
            </View>
          </View>
          {card.can_edit && !card.missing?.length ? <LinkButton label="Edit" onPress={() => { if (!busy) setEditing(true); }} /> : null}
          {editing ? <EditCard card={card} onChange={onChange} onClose={() => setEditing(false)} /> : null}
        </>
      ) : (
        <View style={{ marginTop: 10, gap: 6 }}>
          <View style={{ flexDirection: "row" }}><Tag label={status || ""} /></View>
          {card.status === "failed" && card.result.reason ? <Meta>{card.result.reason}</Meta> : null}
          {(card.status === "done" || card.status === "sent_for_approval") && (card.result.open || card.result.id || card.result.area) ? (
            <LinkButton label={card.result.open ? "Open the conversation" : card.result.area ? `See ${card.result.label || "them"}` : `Open ${card.result.label || "it"}`}
              onPress={() => open(card)} />
          ) : null}
        </View>
      )}
    </Card>
  );
}
