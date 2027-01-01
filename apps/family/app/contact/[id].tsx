import { useCallback, useEffect, useState } from "react";
import { RecordDocuments } from "@/design/RecordDocuments";
import { Linking, Pressable, Text, View } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { Mail, MapPin, MessageCircle, MessageSquareText, MoreHorizontal, Phone } from "lucide-react-native";
import { ActionSheet, Body, Card, Empty, ErrorNote, Facts, Meta, Row, Rows, Screen, SectionHead, Skeleton, StatusDot, Title, useToast } from "@/design/ui";
import { ChoiceSheet, type ChoiceField } from "@/design/ChoiceSheet";
import { ReasonSheet } from "@/design/forms";
import { Avatar } from "@/design/Avatar";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { TourTarget } from "@/design/Tour";
import { errorText, loadError } from "@/lib/api";

/** A form step that was put on hold to ask something first. */
const HELD = Symbol("held");
import { actionsForChannel, type Contact } from "@/lib/contacts";
import { labelFor } from "@/lib/format";
import { useMemberNames } from "@/lib/members";
import { initials } from "@/lib/people";
import { useSession } from "@/lib/session";
import { useRecordNav } from "@/lib/navigation";

const ICON = { Call: Phone, Text: MessageSquareText, WhatsApp: MessageCircle, Email: Mail, Open: MapPin } as const;

/** A contact card: reach them in one tap, then the details the server lets this person see. */
export default function ContactScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const nav = useRecordNav("ContactRecord", id);
  const { call } = useSession();
  const { colors } = useTheme();
  const { nameOf } = useMemberNames();
  const [c, setC] = useState<Contact | null>(null);
  const [error, setError] = useState<string | null>(null);
  const toast = useToast();
  const [menu, setMenu] = useState(false);
  const [dupChannel, setDupChannel] = useState<{ values: Record<string, string>; message: string } | null>(null);
  const [form, setForm] = useState<{ title: string; submitLabel: string; fields: ChoiceField[]; run: (v: Record<string, string>) => Promise<unknown>; done: string } | null>(null);
  const [retiring, setRetiring] = useState(false);

  const load = useCallback(async () => {
    try {
      setC(await call<Contact>(`/contacts/${id}/`));
      setError(null);
    } catch (err) {
      setError(loadError(err, "Could not load the contact"));
    }
  }, [call, id]);
  useEffect(() => {
    void load();
  }, [load]);

  if (!c) return <Screen back pin={nav} title=" ">{error ? <ErrorNote message={error} onRetry={() => void load()} /> : <Skeleton rows={3} />}</Screen>;

  // The quick actions come from the first channel that offers each one.
  const quick: { label: keyof typeof ICON; url: string }[] = [];
  for (const ch of c.channels.filter((x) => x.status !== "archived")) {
    for (const a of actionsForChannel(ch)) {
      if (!quick.find((q) => q.label === a.label)) quick.push({ label: a.label as keyof typeof ICON, url: a.url });
    }
  }

  const ORDER = ["Call", "Text", "WhatsApp", "Email", "Open"];
  quick.sort((a, b) => ORDER.indexOf(a.label) - ORDER.indexOf(b.label));

  // Managing one's own (or an editable) contact on the phone. Contacts are never deleted:
  // "Stop using it" marks it inactive with a reason, and history is kept.
  const act = (action: string, body: object) => call(`/contacts/actions/${action}/`, { method: "POST", body: JSON.stringify({ id: c.id, ...body }) });
  const pick = (list: string[]) => list.map((x) => ({ id: x, label: labelFor(x) }));
  const actions = c.can_edit ? [
    { label: "Edit details", onPress: () => setForm({ title: "Edit details", submitLabel: "Save", done: "Saved", fields: [
      { name: "organisation_name", label: "Organisation", initial: c.organisation_name || "" },
      { name: "title", label: "Title or role", initial: c.title || "" },
      { name: "occupation", label: "Work", initial: c.occupation || "" },
      { name: "shared_notes", label: "Notes", initial: c.shared_notes || "", multiline: true },
      ...(c.is_owner ? [{ name: "private_notes", label: "Private notes (only you)", initial: c.private_notes || "", multiline: true }] : []),
    ], run: (v) => act("update", { changes: v }) }) },
    { label: "Add a number or email", onPress: () => setForm({ title: "Add a number or email", submitLabel: "Add", done: "Added", fields: [
      { name: "channel_type", label: "Kind", kind: "choice", required: true, initial: "mobile", options: pick(["mobile", "whatsapp", "landline", "email", "work_email", "website"]) },
      { name: "value", label: "Number or address", required: true },
    ], run: async (v) => {
      try {
        return await act("channel", v);
      } catch (err) {
        // Another contact has this number or email: ask before adding it.
        if ((err as { code?: string }).code !== "possible_duplicate") throw err;
        setDupChannel({ values: v, message: errorText(err) });
        return HELD;
      }
    } }) },
    { label: "Add an address", onPress: () => setForm({ title: "Add an address", submitLabel: "Add", done: "Address added", fields: [
      { name: "category", label: "Kind", kind: "choice", required: true, initial: "residential", options: pick(["residential", "office", "business", "postal", "other"]) },
      { name: "line1", label: "Address", required: true },
      { name: "city", label: "Town" },
    ], run: (v) => act("address", v) }) },
    ...(c.is_owner ? [{ label: "Add to my emergency contacts", onPress: () => void act("make-emergency-contact", { purpose: "primary" })
      .then(() => toast("Added to your emergency contacts")).catch((err) => setError(errorText(err))) }] : []),
    c.status === "active"
      ? { label: "Stop using this contact", destructive: true, onPress: () => setRetiring(true) }
      : { label: "Use this contact again", onPress: () => void act("reactivate", {}).then(() => { toast("Back in use"); return load(); }).catch((err) => setError(errorText(err))) },
  ] : [];

  async function open(url: string) {
    try {
      await Linking.openURL(url);
    } catch {
      setError("This phone has no app for that.");
    }
  }

  return (
    <Screen name={c.display_name} back pin={nav} action={actions.length ? { icon: MoreHorizontal, label: "Contact actions", onPress: () => setMenu(true) } : undefined}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 16, marginTop: 4 }}>
        <Avatar letters={initials(c.display_name)} size={64} />
        <View style={{ flexShrink: 1 }}>
          <Title size={23}>{c.display_name}</Title>
          <Meta style={{ marginTop: 2 }}>{[c.title, c.organisation_name && c.organisation_name !== c.display_name ? c.organisation_name : null].filter(Boolean).join(", ") || labelFor(c.identity_type)}</Meta>
        </View>
      </View>
      {c.is_emergency ? <View style={{ marginTop: 10 }}><StatusDot label={`Emergency contact${c.emergency_kind ? `: ${labelFor(c.emergency_kind).toLowerCase()}` : ""}`} tone="danger" /></View> : null}
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}

      {quick.length ? (
        <TourTarget id="contact.reach" style={{ flexDirection: "row", gap: 10, marginTop: 18 }}>
          {quick.map((q, i) => {
            const I = ICON[q.label] || Phone;
            return (
              <Pressable
                key={`${q.url}-${i}`}
                accessibilityRole="button"
                accessibilityLabel={`${q.label} ${c.display_name}`}
                onPress={() => void open(q.url)}
                style={({ pressed }) => ({ flex: 1, minHeight: 72, borderRadius: 14, alignItems: "center", justifyContent: "center", gap: 6, backgroundColor: pressed ? `${colors.accent}55` : `${colors.accent}30`, borderWidth: 1, borderColor: `${colors.accent}66` })}
              >
                <I size={22} color={colors.text} strokeWidth={1.9} />
                <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 13 }}>{q.label}</Text>
              </Pressable>
            );
          })}
        </TourTarget>
      ) : null}

      <SectionHead title="Ways to reach them" />
      {c.channels.length ? (
        <Facts items={c.channels.map((ch) => [ch.label || labelFor(ch.channel_type), ch.value] as [string, string])} />
      ) : (
        <Empty>No phone numbers or emails you can see.</Empty>
      )}
      {c.hidden_sensitive ? <Meta style={{ marginTop: 8 }}>Some details are sensitive and not shown to you.</Meta> : null}

      {c.addresses.length ? (
        <>
          <SectionHead title="Addresses" />
          {/* An address opens the phone's maps app. */}
          <Rows>
            {c.addresses.map((a, i) => {
              const where = [a.line1, a.area, a.city, a.region, a.country].filter(Boolean).join(", ");
              return (
                <Row key={`${where}-${i}`} icon={MapPin} title={where || "No address written"} meta={`${labelFor(a.category)} · Open in maps`}
                  onPress={where ? () => void open(`geo:0,0?q=${encodeURIComponent(where)}`).catch(() => undefined) : undefined} />
              );
            })}
          </Rows>
        </>
      ) : null}

      <SectionHead title="About" />
      <Facts
        items={[
          ["Whose", c.ownership_type === "personal" ? (c.is_owner ? "Yours (private)" : "Someone's own") : labelFor(c.ownership_type)],
          ["Added by", c.ownership_type === "personal" && c.owner && !c.is_owner ? nameOf(c.owner) : null],
          ["Work", c.occupation || null],
          ["Groups", c.categories.length ? c.categories.map(labelFor).join(", ") : null],
          ["Best times", c.availability || null],
        ]}
      />
      {c.instructions || c.shared_notes || c.private_notes ? (
        <>
          <SectionHead title="Notes" />
          <Card>
            <View style={{ padding: 16, gap: 10 }}>
              {c.instructions ? <Body>{c.instructions}</Body> : null}
              {c.shared_notes ? <Body>{c.shared_notes}</Body> : null}
              {c.private_notes ? <Body tone="secondary">{`Private: ${c.private_notes}`}</Body> : null}
            </View>
          </Card>
        </>
      ) : null}
      {/* Documents on this record; hidden when not allowed. */}
      <RecordDocuments recordType="ContactRecord" recordId={id} />
      <ActionSheet open={menu} title={c.display_name} onClose={() => setMenu(false)} actions={actions} />
      <ChoiceSheet open={Boolean(form)} title={form?.title || ""} fields={form?.fields || []} submitLabel={form?.submitLabel || ""} onClose={() => setForm(null)}
        onSubmit={async (v) => {
          if (!form) return;
          const result = await form.run(v);
          setForm(null);
          if (result === HELD) return;
          toast(form.done);
          await load();
        }} />
      <ActionSheet open={Boolean(dupChannel)} title={dupChannel?.message || ""} onClose={() => setDupChannel(null)}
        actions={[{ label: "Add it anyway", onPress: () => {
          const v = dupChannel?.values;
          setDupChannel(null);
          if (v) void act("channel", { ...v, confirm_duplicate: true }).then(() => { toast("Added"); return load(); }).catch((err) => toast(errorText(err)));
        } }]} />
      <ReasonSheet open={retiring} title="Stop using this contact" intro={c.display_name} prompt="Why? (kept in its history)" required submitLabel="Stop using it" destructive
        onClose={() => setRetiring(false)} onSubmit={async (reason) => { await act("deactivate", { reason }); setRetiring(false); toast("No longer in use"); await load(); }} />
    </Screen>
  );
}
