import { useState } from "react";
import { View } from "react-native";
import { Check, CircleAlert, LoaderCircle, Undo2 } from "lucide-react-native";
import { errorText } from "@/lib/api";
import { setRings } from "@/lib/rings";
import type { ActionCard } from "@/lib/assistant";
import { openInFamilyApp } from "@/lib/navigation";
import { askedOf, doOnPhone } from "@/lib/cards";
import { phoneLockUsable, useSession } from "@/lib/session";
import { useTheme } from "./theme";
import { EditCard } from "./EditCard";
import { Body, Card, LinkButton, Meta, PrimaryButton, SecondaryButton, Tag, TextField, useToast } from "./ui";

/**
 * A card FamilyAI prepared (stage 2), as in the family app. Nothing happens until Confirm; the fingerprint of the
 * card shown goes back with it. A Sensitive card asks for the phone's lock (fingerprint, face or PIN; ADR 0005, C7),
 * or the password, which is the only way on a phone whose lock can't be used.
 */
export function ActionCardView({ card, onChange }: { card: ActionCard; onChange: (next: ActionCard) => void }) {
  const { call, fingerprintSignature } = useSession();
  const toast = useToast();
  const { colors } = useTheme();
  const [busy, setBusy] = useState<"confirm" | "cancel" | null>(null);
  const [lockUsable] = useState(phoneLockUsable);
  const [usePassword, setUsePassword] = useState(!lockUsable);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [editing, setEditing] = useState(false);
  const waiting = card.status === "waiting" && new Date(card.expires_at).getTime() > Date.now();

  async function decide(what: "confirm" | "cancel") {
    setBusy(what);
    try {
      let body: Record<string, string> = {};
      if (what === "confirm") {
        body = { fingerprint: card.fingerprint };
        if (card.sensitive && usePassword) body = { ...body, password, code };
        else if (card.sensitive) body = { ...body, signature: await fingerprintSignature(...askedOf(card)) };
      }
      const next = await call<ActionCard>(`/assistant/actions/${card.id}/${what}/`, { method: "POST", body: JSON.stringify(body) });
      onChange(next);
      if (next.status === "done" && next.result.type === "AssistantReminder") void setRings(call);
      if (what === "confirm" && next.status === "done" && next.result.phone) await onPhone(next);
      else if (what === "confirm" && next.status === "done" && next.result.open) void open(next);
    } catch (err) {
      const cancelled = (err as { code?: string }).code === "ERR_CANCELLED";
      if (!cancelled) toast(errorText(err, "That didn't work. Try again."));
    } finally {
      setBusy(null);
    }
  }

  async function onPhone(c: ActionCard) {
    const out = await doOnPhone(call, c);
    if (!out.ok && !out.answered) toast(out.note);
    onChange(out.card);
  }

  async function undo() {
    setBusy("cancel");
    try {
      onChange(await call<ActionCard>(`/assistant/actions/${card.id}/undo/`, { method: "POST" }));
      if (card.result.type === "AssistantReminder") void setRings(call);
    } catch (err) {
      toast(errorText(err, "That couldn't be undone."));
    } finally {
      setBusy(null);
    }
  }

  async function open(c: ActionCard) {
    const o = c.result.open;
    const ok = c.result.area ? await openInFamilyApp({ area: c.result.area }) : o
      ? await openInFamilyApp({ record: { type: o.type, id: o.id }, draft: o.draft })
      : c.result.type && c.result.id ? await openInFamilyApp({ record: { type: c.result.type, id: c.result.id } }) : false;
    if (!ok) toast("Open the family app to see it.");
  }

  // Easy mode: one line instead of a card, with Undo where it can be taken back.
  if (card.easy && (card.now || !waiting) && card.status !== "expired") {
    const failed = card.status === "failed";
    const I = card.status === "waiting" ? LoaderCircle : failed ? CircleAlert : card.status_label === "Undone" ? Undo2 : Check;
    const shown = card.status === "waiting" ? card.title.replace(/\?$/, "…") : failed ? card.result.reason || card.status_label : card.status_label;
    const linked = card.status === "done" && (card.result.id || card.result.area);
    return (
      <View style={{ flexDirection: "row", alignItems: "center", flexWrap: "wrap", gap: 10, minHeight: 48 }}>
        <I size={20} color={failed ? colors["text-muted"] : colors.accent} />
        <Body style={{ flexShrink: 1 }}>{shown}</Body>
        {card.can_undo ? <LinkButton label="Undo" onPress={() => { if (!busy) void undo(); }} /> : null}
        {linked ? <LinkButton label="Open" onPress={() => void open(card)} /> : null}
      </View>
    );
  }

  const status = waiting ? null : card.status === "waiting" ? "Expired" : card.status_label;
  return (
    <Card style={{ padding: 18, borderWidth: 1, borderColor: waiting ? colors.accent : colors.border }}>
      <View accessible accessibilityLabel={`${card.title} ${card.rows.map(([k, v]) => `${k}: ${v}`).join(". ")}`}>
        <Body style={{ fontWeight: "600" }}>{card.title}</Body>
        {card.rows.map(([label, value]) => (
          <View key={label} style={/^\d+$/.test(label) ? { marginTop: 6, flexDirection: "row", alignItems: "flex-start", gap: 10 } : { marginTop: 6 }}>
            <Meta>{label}</Meta>
            <Body style={{ flexShrink: 1 }}>{value}</Body>
          </View>
        ))}
      </View>
      {waiting ? (
        <>
          {card.sensitive && usePassword ? (
            <View style={{ marginTop: 12, gap: 8 }}>
              <TextField label="Your password" value={password} onChangeText={setPassword} secureTextEntry autoComplete="password" />
              <TextField label="Authenticator code, if you use one" value={code} onChangeText={setCode} keyboardType="number-pad" maxLength={8} />
            </View>
          ) : null}
          <View style={{ marginTop: 12, flexDirection: "row", gap: 10 }}>
            <View style={{ flex: 1 }}>
              {card.missing?.length ? <PrimaryButton label="Fill in the rest" disabled={busy !== null} onPress={() => setEditing(true)} /> : (
                <PrimaryButton label="Confirm" busy={busy === "confirm"}
                  disabled={busy !== null || (card.sensitive && usePassword && !password)} onPress={() => void decide("confirm")} />
              )}
            </View>
            <View style={{ flex: 1 }}>
              <SecondaryButton label="Cancel" disabled={busy !== null} onPress={() => void decide("cancel")} />
            </View>
          </View>
          {card.can_edit && !card.missing?.length ? <LinkButton label="Edit" onPress={() => { if (!busy) setEditing(true); }} /> : null}
          {editing ? <EditCard card={card} onChange={onChange} onClose={() => setEditing(false)} /> : null}
          {card.sensitive && lockUsable ? (
            <View style={{ marginTop: 8 }}>
              <LinkButton label={usePassword ? "Use the phone's lock instead" : "Use my password instead"} onPress={() => setUsePassword((v) => !v)} />
            </View>
          ) : null}
        </>
      ) : (
        <View style={{ marginTop: 10, gap: 6 }}>
          <View style={{ flexDirection: "row" }}><Tag label={status || ""} /></View>
          {card.status === "failed" && card.result.reason ? <Meta>{card.result.reason}</Meta> : null}
          {card.status === "done" && card.result.phone ? (
            <LinkButton label="Do it on this phone" onPress={() => void onPhone(card)} />
          ) : null}
          {(card.status === "done" || card.status === "sent_for_approval") && (card.result.open || card.result.id || card.result.area) ? (
            <LinkButton label={card.result.open ? "Open the conversation" : card.result.area ? `See ${card.result.label || "them"}` : `Open ${card.result.label || "it"}`}
              onPress={() => void open(card)} />
          ) : null}
        </View>
      )}
    </Card>
  );
}
