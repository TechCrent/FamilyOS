import { Linking, Text, View } from "react-native";
import { Check, X } from "lucide-react-native";
import { Appear, Pop, Tap } from "@/design/Motion";
import { DateTile } from "@/design/DateTile";
import { useDetailParams } from "@/design/Split";
import { useTheme } from "@/design/theme";
import { FONT } from "@/design/fonts";
import { Body, Empty, ErrorNote, Facts, Meta, Row, Rows, Screen, SecondaryButton, SectionHead, Skeleton, Title, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { formatDateTime, labelFor } from "@/lib/format";
import { answerWords, splitMeetings, type Meeting } from "@/lib/governance";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useState } from "react";

/** One meeting: when and where, what is on the agenda, whether you are coming, and what was minuted. */
export default function MeetingScreen() {
  const { id } = useDetailParams<{ id: string }>();
  const { call } = useSession();
  const toast = useToast();
  const { colors } = useTheme();
  const list = useApi<Meeting[]>("/governance/meetings/");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const m = (list.data || []).find((x) => x.id === id);
  if (!m) return <Screen back title="Meeting">{list.error ? <ErrorNote message={list.error} onRetry={list.refresh} /> : list.loading ? <Skeleton rows={4} /> : <Empty>This meeting can't be found.</Empty>}</Screen>;
  const coming = splitMeetings([m]).coming.length > 0;
  const going = m.my_status === "coming";
  const here = m.attendance.filter((a) => (coming ? a.status === "coming" : a.status === "present" || a.status === "remote")).map((a) => a.person);

  async function answer(yes: boolean) {
    setBusy(true);
    setError(null);
    try {
      await call(`/governance/meetings/${id}/`, { method: "POST", body: JSON.stringify({ action: "rsvp", coming: yes }) });
      toast(yes ? "See you there" : "They'll know you can't come");
      await list.reload();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen back onRefresh={list.refresh} refreshing={list.refreshing}>
      <Appear>
        <View style={{ flexDirection: "row", gap: 14, alignItems: "center" }}>
          <DateTile at={m.starts_at} />
          <View style={{ flex: 1 }}>
            <Title size={25}>{m.title}</Title>
            <Meta>{m.body.name}</Meta>
          </View>
        </View>
      </Appear>
      <View style={{ marginTop: 14 }}>
        <Facts items={[["When", formatDateTime(m.starts_at)], ["Where", m.location || null], ["Kind", labelFor(m.kind)], ["Status", m.status === "scheduled" ? null : labelFor(m.status)]]} />
      </View>
      {m.virtual_link ? <View style={{ marginTop: 10 }}><SecondaryButton label="Join online" onPress={() => void Linking.openURL(m.virtual_link as string)} /></View> : null}
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}
      {m.can_rsvp ? (
        <View style={{ marginTop: 16 }}>
          <SectionHead title="Will you come?" />
          <View style={{ flexDirection: "row", gap: 10 }}>
            <Choice label="I'll be there" icon={Check} on={going} disabled={busy} onPress={() => void answer(true)} />
            <Choice label="I can't come" icon={X} on={m.my_status === "apologies"} disabled={busy} onPress={() => void answer(false)} />
          </View>
        </View>
      ) : m.my_status !== "coming" && answerWords(m.my_status) ? <Meta style={{ marginTop: 12 }}>{answerWords(m.my_status)}</Meta> : null}
      {m.agenda.length ? (
        <>
          <SectionHead title="Agenda" aside={m.agenda.length} />
          <Rows>{m.agenda.map((a, n) => <Row key={n} title={a} arrow={false} leading={<Step n={n + 1} />} />)}</Rows>
        </>
      ) : null}
      {coming && here.length ? <><SectionHead title="Coming" aside={here.length} /><Body tone="secondary">{here.join(", ")}</Body></> : null}
      {m.minutes ? (
        <>
          <SectionHead title="Minutes" aside={m.minutes_status === "approved" ? "Approved" : "Draft"} />
          <Text selectable style={{ color: colors.text, fontFamily: FONT.body, fontSize: 16, lineHeight: 25 }}>{m.minutes}</Text>
        </>
      ) : null}
    </Screen>
  );
}

function Step({ n }: { n: number }) {
  const { colors } = useTheme();
  return (
    <View style={{ width: 28, height: 28, borderRadius: 14, backgroundColor: colors["surface-2"], alignItems: "center", justifyContent: "center" }}>
      <Text style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 13 }}>{n}</Text>
    </View>
  );
}

/** A big answer button that settles when chosen. */
function Choice({ label, icon: I, on, disabled, onPress }: { label: string; icon: typeof Check; on: boolean; disabled: boolean; onPress: () => void }) {
  const { colors } = useTheme();
  return (
    <Tap accessibilityRole="radio" accessibilityState={{ checked: on, disabled }} accessibilityLabel={label} disabled={disabled} onPress={onPress}
      style={{ flex: 1, minHeight: 52, borderRadius: 26, flexDirection: "row", gap: 8, alignItems: "center", justifyContent: "center", paddingHorizontal: 10,
        backgroundColor: on ? colors.text : colors.surface, borderWidth: 1, borderColor: on ? colors.text : colors.border, opacity: disabled ? 0.6 : 1 }}>
      <Pop on={on}><I size={18} color={on ? colors.bg : colors.text} strokeWidth={2.2} /></Pop>
      <Text style={{ color: on ? colors.bg : colors.text, fontFamily: FONT.bold, fontSize: 15 }}>{label}</Text>
    </Tap>
  );
}
