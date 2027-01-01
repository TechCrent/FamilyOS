import { useState } from "react";
import { Text, View } from "react-native";
import { Building2, CalendarClock, MessageSquare } from "lucide-react-native";
import { Appear } from "@/design/Motion";
import { Avatar } from "@/design/Avatar";
import { ChoiceSheet } from "@/design/ChoiceSheet";
import { useDetailParams } from "@/design/Split";
import { useTheme } from "@/design/theme";
import { FONT } from "@/design/fonts";
import { Empty, ErrorNote, Facts, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, SectionHead, Skeleton, Title, useToast } from "@/design/ui";
import { formatDate, formatDue, labelFor } from "@/lib/format";
import { dueFirst, isOrganisation, keptBy, newestFirst, summaryProblem, type Overview, type RelDetail } from "@/lib/outside";
import { initials } from "@/lib/people";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

/** One person or organisation the family knows: what they are to us, what happened, and what is next. */
export default function RelationshipScreen() {
  const { id } = useDetailParams<{ id: string }>();
  const { call } = useSession();
  const toast = useToast();
  const { colors } = useTheme();
  const rel = useApi<RelDetail>(`/social/relationships/${id}/`);
  const overview = useApi<Overview>("/social/overview/");
  useRefocus(() => void rel.reload());
  const [logging, setLogging] = useState(false);
  const [reminding, setReminding] = useState(false);
  const r = rel.data;
  if (!r) return <Screen back title="Relationship">{rel.error ? <ErrorNote message={rel.error} onRetry={rel.refresh} /> : <Skeleton rows={4} />}</Screen>;
  const send = (path: string, body: object) => call(path, { method: "POST", body: JSON.stringify(body) });
  const kinds = (overview.data?.interaction_kinds || ["call", "visit", "message", "other"]).map((k) => ({ id: k, label: labelFor(k) }));
  const upcoming = dueFirst(r.reminders);
  return (
    <Screen name={r.counterpart_name} back onRefresh={rel.refresh} refreshing={rel.refreshing}>
      <Appear>
        <View style={{ flexDirection: "row", gap: 14, alignItems: "center" }}>
          {isOrganisation(r) ? (
            <View style={{ width: 60, height: 60, borderRadius: 18, backgroundColor: colors["surface-2"], alignItems: "center", justifyContent: "center" }}><Building2 size={28} color={colors.text} strokeWidth={1.5} /></View>
          ) : <Avatar letters={initials(r.counterpart_name)} size={60} />}
          <View style={{ flex: 1 }}>
            <Title size={25}>{r.counterpart_name}</Title>
            <Meta>{[labelFor(r.relationship_category), keptBy(r)].filter(Boolean).join(" · ")}</Meta>
          </View>
        </View>
      </Appear>
      {r.description ? <Text style={{ color: colors["text-secondary"], fontFamily: FONT.body, fontSize: 16, lineHeight: 25, marginTop: 14 }}>{r.description}</Text> : null}
      {r.can_edit ? (
        <View style={{ marginTop: 16, gap: 10 }}>
          <PrimaryButton label="Log an interaction" onPress={() => setLogging(true)} />
          <SecondaryButton label="Set a reminder" onPress={() => setReminding(true)} />
        </View>
      ) : null}
      <View style={{ marginTop: 16 }}>
        <Facts items={[["Since", r.start_date ? formatDate(r.start_date) : null], ["Where", r.location || null], ["How it began", r.origin || null], ["Now", r.status === "active" ? null : labelFor(r.status)]]} />
      </View>
      {upcoming.length ? (
        <>
          <SectionHead title="Coming up" aside={upcoming.length} />
          <Rows>{upcoming.map((x) => <Row key={x.id} arrow={false} icon={CalendarClock} title={x.title} meta={formatDue(x.due_on)} metaDanger={x.overdue} />)}</Rows>
        </>
      ) : null}
      <SectionHead title="What has happened" aside={r.interactions.length || undefined} />
      {r.interactions.length ? (
        <Rows>
          {newestFirst(r.interactions).map((x) => (
            <Row key={x.id} arrow={false} icon={MessageSquare} title={[labelFor(x.kind), x.title].filter(Boolean).join(": ")}
              meta={[x.occurred_on ? formatDate(x.occurred_on) : null, x.summary, x.follow_up ? `Next: ${x.follow_up}` : null].filter(Boolean).join(" · ")} />
          ))}
        </Rows>
      ) : <Empty icon={MessageSquare}>Nothing logged yet.{r.can_edit ? " Log the next call or visit." : ""}</Empty>}
      <ChoiceSheet open={logging} title={`Log an interaction`} submitLabel="Log it" onClose={() => setLogging(false)}
        fields={[
          { name: "kind", label: "What", kind: "choice", initial: kinds[0]?.id, options: kinds },
          { name: "summary", label: "What happened", required: true, multiline: true, check: summaryProblem },
          { name: "follow_up", label: "What happens next (optional)" },
        ]}
        onSubmit={async (v) => { await send(`/social/relationships/${id}/interactions/`, { kind: v.kind, summary: v.summary, follow_up: v.follow_up, title: "", outcome: "" }); toast("Logged"); await rel.reload(); }} />
      <ChoiceSheet open={reminding} title="Set a reminder" submitLabel="Set it" onClose={() => setReminding(false)}
        fields={[{ name: "title", label: "Remind me to", required: true }, { name: "due_on", label: "On", kind: "date", required: true }]}
        onSubmit={async (v) => { await send("/social/actions/reminder/", { id, title: v.title, due_on: v.due_on, repeat: "none" }); toast("Reminder set"); await rel.reload(); await overview.reload(); }} />
    </Screen>
  );
}
