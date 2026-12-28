import { useState } from "react";
import { Text, View } from "react-native";
import { Building2, CalendarClock, Handshake } from "lucide-react-native";
import { Avatar } from "@/design/Avatar";
import { useOpenDetail, withSplit } from "@/design/Split";
import RelationshipDetail from "@/app/relationship/[id]";
import { useTheme } from "@/design/theme";
import { Empty, ErrorNote, Row, Rows, Screen, SectionHead, Segmented, Skeleton, TextField, useToast } from "@/design/ui";
import { formatDue, labelFor } from "@/lib/format";
import { dueFirst, isOrganisation, keptBy, rowsFor, scopeOf, TABS, type Overview, type Rel, type Tab } from "@/lib/outside";
import { initials } from "@/lib/people";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

/** The people and organisations the family knows, and what is coming up with them. */
function RelationshipsScreen() {
  const open = useOpenDetail("/relationship/[id]");
  const { call } = useSession();
  const toast = useToast();
  const [tab, setTab] = useState<Tab>("family");
  const [q, setQ] = useState("");
  const overview = useApi<Overview>("/social/overview/");
  const params = new URLSearchParams();
  if (scopeOf(tab)) params.set("scope", scopeOf(tab));
  if (q.trim()) params.set("q", q.trim());
  const list = useApi<Rel[]>(`/social/relationships/?${params}`);
  useRefocus(() => { void list.reload(); void overview.reload(); });
  const [done, setDone] = useState<string[]>([]);
  const due = dueFirst(overview.data?.reminders || []).filter((r) => !done.includes(r.id));
  const rows = rowsFor(tab, list.data || []);

  async function finish(id: string) {
    setDone((cur) => [...cur, id]);
    try {
      await call("/social/actions/reminder-done/", { method: "POST", body: JSON.stringify({ id }) });
      toast("Done");
      void overview.reload();
    } catch {
      setDone((cur) => cur.filter((x) => x !== id));
      toast("Couldn't mark it done");
    }
  }

  return (
    <Screen back title="Relationships" lead="People and organisations the family knows." onRefresh={list.refresh} refreshing={list.refreshing}>
      {due.length ? (
        <>
          <SectionHead title="Coming up" aside={due.length} />
          <Rows>
            {due.slice(0, 5).map((r) => (
              <Row key={r.id} arrow={false} icon={CalendarClock} title={r.title} meta={[formatDue(r.due_on), r.with].filter(Boolean).join(" · ")} metaDanger={r.overdue} aside="Mark done"
                onPress={() => void finish(r.id)} accessibilityLabel={`${r.title}, ${formatDue(r.due_on)}. Tap to mark done`} />
            ))}
          </Rows>
        </>
      ) : null}
      <View style={{ marginTop: 16 }}><Segmented label="Show" value={tab} onChange={(t) => { setTab(t); setQ(""); }} options={TABS} /></View>
      <View style={{ marginTop: 12 }}><TextField label="Search" value={q} onChangeText={setQ} placeholder="A name or place" returnKeyType="search" /></View>
      {list.loading && !list.data ? <Skeleton rows={4} /> : list.error ? <ErrorNote message={list.error} onRetry={list.refresh} /> : rows.length ? (
        <Rows>
          {rows.map((r) => (
            <Row key={r.id} tour="relationship.first" title={r.counterpart_name}
              leading={isOrganisation(r) ? <OrgBadge /> : <Avatar letters={initials(r.counterpart_name)} size={40} />}
              meta={[labelFor(r.relationship_category), keptBy(r), r.location || null].filter(Boolean).join(" · ")}
              status={r.status !== "active" ? { label: labelFor(r.status), tone: "neutral" } : r.importance === "high" ? { label: "Important", tone: "info" } : null}
              onPress={() => open({ id: r.id })} />
          ))}
        </Rows>
      ) : <Empty icon={Handshake}>{q.trim() ? "Nobody matches that." : "Nobody here yet. The family's relationship managers keep these."}</Empty>}
    </Screen>
  );
}

/** A square badge for an organisation, so it reads differently from a person's round face. */
function OrgBadge() {
  const { colors } = useTheme();
  return (
    <View accessibilityElementsHidden importantForAccessibility="no" style={{ width: 40, height: 40, borderRadius: 12, backgroundColor: colors["surface-2"], alignItems: "center", justifyContent: "center", borderWidth: 1, borderColor: colors.border }}>
      <Building2 size={20} color={colors.text} strokeWidth={1.6} />
    </View>
  );
}

export default withSplit(RelationshipsScreen, RelationshipDetail, "/relationship/[id]", "Choose someone to see them here.");
