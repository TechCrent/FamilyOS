import { useCallback, useEffect, useState } from "react";
import { RecordDocuments } from "@/design/RecordDocuments";
import { View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { CalendarDays, MessageSquare, MoreHorizontal } from "lucide-react-native";
import { ChoiceSheet, type ChoiceField } from "@/design/ChoiceSheet";
import { useMessageSomeone } from "@/design/NewChat";
import { useMemberNames } from "@/lib/members";
import { ActionSheet, Body, Card, Empty, ErrorNote, Facts, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, SectionHead, Skeleton, StatusDot, Title, useToast } from "@/design/ui";
import { FONT } from "@/design/fonts";
import { Avatar } from "@/design/Avatar";
import { WaitingDot } from "@/design/WaitingDot";
import { LifeStatusPanel } from "@/design/LifeStatusPanel";
import { ChildMoneyRow } from "@/design/ChildMoney";
import { RelationshipSheet } from "@/design/RelationshipSheet";
import { errorText, loadError } from "@/lib/api";
import { formatDate, labelFor, statusTone } from "@/lib/format";
import { initials, otherSide, type FamilyOverview, type Profile, type Rel } from "@/lib/people";
import { describeChoice } from "@/lib/relationships";
import { GENDERS } from "@/lib/choices";
import { useSession } from "@/lib/session";
import { useRecordNav } from "@/lib/navigation";

function recordStatus(r: Rel) {
  if (r.is_disputed) return { label: "Disputed", tone: "danger" as const };
  return r.verification_status === "verified" ? null : { label: labelFor(r.verification_status), tone: statusTone(r.verification_status) };
}

/** One person: who they are, how they connect to the family, and the moments of their life. */
export default function PersonScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const nav = useRecordNav("Person", id);
  const { call } = useSession();
  const [p, setP] = useState<Profile | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const { members, me } = useMemberNames();
  const messageSomeone = useMessageSomeone();
  const toast = useToast();
  const [menu, setMenu] = useState(false);
  // The relationship sheet is open while this holds the types the server offers.
  const [relationTypes, setRelationTypes] = useState<string[] | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [form, setForm] = useState<{ title: string; intro?: string; submitLabel: string; fields: ChoiceField[]; run: (v: Record<string, string>) => Promise<string> } | null>(null);

  const load = useCallback(async () => {
    try {
      setP(await call<Profile>(`/families/people/${id}/`));
      setError(null);
    } catch (err) {
      setError(loadError(err, "Could not load this person"));
    }
  }, [call, id]);
  useEffect(() => {
    void load();
  }, [load]);

  if (!p) return <Screen back pin={nav} title=" ">{error ? <ErrorNote message={error} onRetry={() => void load()} /> : <Skeleton rows={4} />}</Screen>;

  const lived = p.date_of_birth || p.date_of_death
    ? [p.date_of_birth ? formatDate(p.date_of_birth) : "?", p.is_deceased ? (p.date_of_death ? formatDate(p.date_of_death) : "?") : null].filter(Boolean).join(" to ")
    : null;
  const close = p.close_family || [];
  // What isn't already said above: guardians, other relatives, and anything rejected or since corrected stays out.
  const otherLinks = p.relationships.filter((r) => !close.some((c) => c.relationship_id === r.id) && !(p.close_family && ["corrected", "rejected"].includes(r.verification_status)));
  const events = [...p.life_events].sort((a, b) => (a.occurred_on || "").localeCompare(b.occurred_on || ""));

  // Members propose details, relationships and life events here; the server applies its review rules.
  const send = <T,>(path: string, body: object) => call<T>(path, { method: "POST", body: JSON.stringify(body) });
  const pick = (list: string[]) => list.map((x) => ({ id: x, label: labelFor(x) }));
  const others = (members.data || []).filter((m) => m.person_id && m.person_id !== p.id).map((m) => ({ id: m.person_id as string, name: m.display_name }));
  const options = async () => call<FamilyOverview & { life_event_types?: string[] }>("/families/overview/");
  const reviewed = (status?: string) => (status === "verified" ? "Added." : "Sent; a family verifier checks it.");
  const dateCheck = (v: string) => (!v || /^\d{4}-\d{2}-\d{2}$/.test(v) ? null : "Use the form 2026-12-31.");
  async function approve() {
    setConfirming(true);
    try {
      await send("/families/actions/person-confirm/", { person_id: p!.id });
      toast(`${p!.display_name} confirmed.`);
      await load();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setConfirming(false);
    }
  }
  const correct = () => setForm({
    title: "Correct a detail", submitLabel: "Send", intro: "A family verifier checks it before it changes.",
    fields: [
      { name: "field", label: "Which detail", kind: "choice", required: true, initial: "legal_name",
        options: pick(["legal_name", "date_of_birth", "place_of_birth", "gender", "nationality", "occupation"]) },
      { name: "new_value", label: "What it should be", required: true, when: (v) => v.field !== "date_of_birth" && v.field !== "gender" },
      { name: "new_date", label: "What it should be", kind: "date", required: true, check: dateCheck, when: (v) => v.field === "date_of_birth" },
      { name: "new_gender", label: "What it should be", kind: "choice", required: true, options: GENDERS.map((g) => ({ id: g.value, label: g.label })), when: (v) => v.field === "gender" },
      { name: "reason", label: "Why", required: true, multiline: true },
    ],
    run: async (v) => { await send("/families/actions/correction-submit/", { field: v.field, reason: v.reason, new_value: v.new_value ?? v.new_date ?? v.new_gender, person_id: p.id }); return "Sent; a family verifier checks it."; },
  });
  // The server's rule: a link you added yourself and nobody has verified. A verifier removes the others in the console.
  const mineToRemove = p.relationships.filter((r) => me && r.recorded_by === me && !r.sensitive && !["verified", "corrected", "rejected"].includes(r.verification_status));
  const linkWords = (r: Profile["relationships"][number]) =>
    `${r.from_person_name} is ${r.to_person_name}'s ${describeChoice(`${r.relationship_type}:from`, r.custom_label)?.subjectIs || labelFor(r.relationship_type).toLowerCase()}`;
  const removeLink = () => setForm({
    title: "Remove a relationship", submitLabel: "Remove", intro: "Both people stay.",
    fields: [
      { name: "id", label: "Which one", kind: "choice", required: true, initial: mineToRemove[0]?.id, options: mineToRemove.map((r) => ({ id: r.id, label: linkWords(r) })) },
      { name: "reason", label: "Why", required: true, multiline: true, check: (v) => (v.trim().length < 5 ? "Write at least 5 characters." : null) },
    ],
    run: async (v) => { await send("/families/actions/relationship-remove/", { id: v.id, reason: v.reason }); return "Removed."; },
  });
  const removal = mineToRemove.length ? [{ label: "Remove a relationship you added", onPress: removeLink }] : [];
  const actions = p.is_deceased && !p.is_me ? removal : [
    ...(p.is_me ? [{ label: "Edit my details", onPress: () => setForm({
      title: "Edit my details", submitLabel: "Save", intro: "Your full name and date of birth are changed with a correction, which a verifier checks.",
      fields: [
        { name: "preferred_name", label: "Known as", initial: p.preferred_name || "" },
        { name: "residence_town", label: "Lives in", initial: p.residence_town || "" },
        { name: "occupation", label: "Work", initial: p.occupation || "" },
        { name: "place_of_birth", label: "Born in", initial: p.place_of_birth || "" },
        { name: "nationality", label: "Nationality", initial: p.nationality || "" },
        { name: "biography", label: "About me", initial: p.biography || "", multiline: true },
      ],
      run: async (v) => { await send("/families/actions/profile-update/", v); return "Saved."; },
    }) }] : []),
    { label: "Correct a detail", onPress: correct },
    { label: "Add a relationship", onPress: () => void options().then((o) => setRelationTypes(o.relationship_types || [])).catch((err) => setError(errorText(err))) },
    { label: "Add a life event", onPress: () => void options().then((o) => setForm({
      title: "Add a life event", submitLabel: "Add",
      fields: [
        { name: "event_type", label: "What happened", kind: "choice", required: true, options: pick((o.life_event_types || []).filter((t) => t !== "death" && t !== "birth")) },
        { name: "custom_label", label: "Name it (for a custom event)" },
        { name: "title", label: "Title", required: true },
        { name: "occurred_on", label: "When", kind: "date", check: dateCheck },
        { name: "location", label: "Where" },
      ],
      run: async (v) => {
        const r = await send<{ verification_status?: string }>("/families/life-events/", { ...v, person_id: p.id, occurred_on: v.occurred_on || null });
        return reviewed(r?.verification_status);
      },
    })).catch((err) => setError(errorText(err))) },
    ...removal,
  ];

  return (
    <Screen name={p.display_name}
      pin={nav}
      back
      action={actions.length ? { icon: MoreHorizontal, label: "Person actions", onPress: () => setMenu(true) } : undefined}
      onRefresh={async () => {
        setRefreshing(true);
        await load();
        setRefreshing(false);
      }}
      refreshing={refreshing}
    >
      <View style={{ alignItems: "center", gap: 10, marginTop: 4, marginBottom: 4 }}>
        <Avatar letters={initials(p.display_name)} size={88} muted={p.is_deceased} photoOf={p.has_photo ? p.id : null} />
        <View style={{ alignItems: "center" }}>
          <Title size={25}>{p.display_name}</Title>
          <Meta style={{ marginTop: 2, textAlign: "center" }}>{[p.is_me ? "You" : null, p.is_deceased ? "Remembered" : null, p.membership?.branch].filter(Boolean).join(" · ") || p.public_id}</Meta>
        </View>
      </View>
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}
      {p.membership?.needs_confirmation ? (
        <Card style={{ marginTop: 14, padding: 16 }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
            <WaitingDot corner={false} />
            <Body style={{ fontFamily: FONT.bold, flex: 1 }}>{p.membership.can_confirm ? "Is this right?" : "Waiting to be confirmed"}</Body>
          </View>
          <Meta style={{ marginTop: 4 }}>{`Added by ${p.membership.added_by}.${p.membership.can_confirm ? "" : " Someone else has to confirm it."}`}</Meta>
          {p.membership.can_confirm ? (
            <View style={{ flexDirection: "row", gap: 10, marginTop: 14 }}>
              <View style={{ flex: 1 }}><PrimaryButton label="Approve" onPress={() => void approve()} busy={confirming} /></View>
              <View style={{ flex: 1 }}><SecondaryButton label="Correct" onPress={correct} disabled={confirming} /></View>
            </View>
          ) : null}
        </Card>
      ) : null}
      {(() => {
        // Message them: anyone in the family with the app, whatever their age.
        const who = (members.data || []).find((m) => m.person_id === p.id && m.username);
        return who && !p.is_me && !p.is_deceased ? (
          <View style={{ marginTop: 14 }}>
            <Rows>
              <Row icon={MessageSquare} title={`Message ${p.display_name.split(" ")[0]}`} meta={`@${who.username}`} onPress={() => void messageSomeone(who.username as string).catch((err) => setError(errorText(err)))} />
            </Rows>
          </View>
        ) : null;
      })()}

      {/* A child's money access, for their parent, guardian or the family manager (finance plan, Part A). */}
      {!p.is_me && !p.is_deceased ? <ChildMoneyRow personId={p.id} /> : null}

      {p.biography ? (
        <Card style={{ marginTop: 16 }}>
          <View style={{ padding: 16 }}>
            <Body>{p.biography}</Body>
          </View>
        </Card>
      ) : null}

      <SectionHead title="About" />
      <Facts
        items={[
          ["Full name", p.legal_name !== p.display_name ? p.legal_name : null],
          ["Known as", p.preferred_name && p.preferred_name !== p.display_name ? p.preferred_name : null],
          ["Lived", p.is_deceased ? lived : null],
          ["Born", !p.is_deceased && p.date_of_birth ? formatDate(p.date_of_birth) : null],
          ["Born in", p.place_of_birth],
          ["Lives in", p.is_deceased ? null : p.residence_town],
          ["Work", p.occupation],
          ["Family role", p.membership?.family_role ? labelFor(p.membership.family_role) : null],
          ["Other names", p.name_variations.length ? p.name_variations.map((n) => n.name).join(", ") : null],
        ]}
      />
      {p.hidden.length ? <Meta style={{ marginTop: 8 }}>{`Some details are private: ${p.hidden.map((h) => labelFor(h).toLowerCase()).join(", ")}.`}</Meta> : null}

      <SectionHead title="Family" aside={close.length + otherLinks.length || undefined} />
      {close.length + otherLinks.length ? (
        <Rows>
          {close.map((c) => {
            const r = p.relationships.find((x) => x.id === c.relationship_id);
            return (
              <Row
                key={`${c.group}-${c.person_id}`}
                leading={<Avatar letters={initials(c.name)} size={36} />}
                title={c.name}
                meta={[c.is.charAt(0).toUpperCase() + c.is.slice(1), c.detail].filter(Boolean).join(" · ")}
                status={r ? recordStatus(r) : null}
                onPress={() => router.push({ pathname: "/person/[id]", params: { id: c.person_id } })}
              />
            );
          })}
          {otherLinks.map((r) => {
            const other = otherSide(r, p.id);
            const kind = describeChoice(`${r.relationship_type}:from`, r.custom_label)?.subjectIs || labelFor(r.relationship_type).toLowerCase();
            return (
              <Row
                key={r.id}
                leading={<Avatar letters={initials(other.name)} size={36} />}
                title={other.name}
                // Worded as the console does: "A is B's mother".
                meta={`${r.from_person_name} is ${r.to_person_name}'s ${kind}`}
                status={recordStatus(r)}
                onPress={() => router.push({ pathname: "/person/[id]", params: { id: other.id } })}
              />
            );
          })}
        </Rows>
      ) : (
        <Empty>No relationships recorded yet.</Empty>
      )}

      <SectionHead title="Life events" aside={events.length || undefined} />
      {events.length ? (
        <Rows>
          {events.map((e) => (
            <Row
              key={e.id}
              icon={CalendarDays}
              title={e.title || e.custom_label || labelFor(e.event_type)}
              strong={false}
              meta={[e.occurred_on ? formatDate(e.occurred_on) : null, e.location || null].filter(Boolean).join(" · ") || null}
              status={e.verification_status && e.verification_status !== "verified" ? { label: labelFor(e.verification_status), tone: statusTone(e.verification_status) } : null}
            />
          ))}
        </Rows>
      ) : (
        <Empty icon={CalendarDays}>No life events recorded yet.</Empty>
      )}
      {p.membership ? (
        <LifeStatusPanel personId={String(id)} name={p.display_name} isMe={Boolean(p.is_me)} isDeceased={p.is_deceased} onChanged={() => void load()} />
      ) : null}
      {p.membership && !p.membership.needs_confirmation && p.membership.status !== "active" && p.membership.status !== "deceased" ? (
        <View style={{ marginTop: 12 }}><StatusDot label={`Membership ${labelFor(p.membership.status).toLowerCase()}`} tone={statusTone(p.membership.status)} /></View>
      ) : null}
      {/* Documents on this record; hidden when not allowed. */}
      <RecordDocuments recordType="Person" recordId={id} />
      <ActionSheet open={menu} title={p.display_name} onClose={() => setMenu(false)} actions={actions} />
      {relationTypes ? (
        <RelationshipSheet
          person={{ id: p.id, name: p.display_name, photoOf: p.has_photo ? p.id : null, remembered: p.is_deceased }}
          others={others} types={relationTypes} onClose={() => setRelationTypes(null)}
          onSave={async (r) => {
            const made = await send<{ verification_status?: string }>("/families/relationships/", r);
            toast(reviewed(made?.verification_status));
            await load();
          }} />
      ) : null}
      <ChoiceSheet open={Boolean(form)} title={form?.title || ""} intro={form?.intro} fields={form?.fields || []} submitLabel={form?.submitLabel || ""}
        onClose={() => setForm(null)}
        onSubmit={async (v) => {
          if (!form) return;
          const done = await form.run(v);
          toast(done);
          setForm(null);
          await load();
        }} />
    </Screen>
  );
}
