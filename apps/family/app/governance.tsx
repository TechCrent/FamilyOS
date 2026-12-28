import { useState } from "react";
import { useLocalSearchParams } from "expo-router";
import { Text, View } from "react-native";
import { BookMarked, Calendar, Crown, Plus, Vote } from "lucide-react-native";
import { Appear, Tap } from "@/design/Motion";
import { DateTile } from "@/design/DateTile";
import { useOpenDetail, withSplit } from "@/design/Split";
import MeetingDetail from "@/app/meeting/[id]";
import { useTheme } from "@/design/theme";
import { FONT } from "@/design/fonts";
import { Chips, Empty, ErrorNote, greenText, PrimaryButton, Row, Rows, Screen, SectionHead, Segmented, Sheet, Skeleton, TextField, Title, Meta, useToast } from "@/design/ui";
import { DateField } from "@/design/DateField";
import { TimeField } from "@/design/TimeField";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { formatDate, formatDateTime, labelFor, statusTone } from "@/lib/format";
import { answerWords, holdersLine, meetingTargets, sortElections, splitMeetings, stageWords, versionLine, readable, whenIso, winnersOf, type Election, type Instrument, type Meeting, type MeetingRights, type Office } from "@/lib/governance";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

type Part = "meetings" | "elections" | "offices" | "rules";
const PARTS: { id: Part; label: string }[] = [{ id: "meetings", label: "Meetings" }, { id: "elections", label: "Elections" }, { id: "offices", label: "Offices" }, { id: "rules", label: "Rules" }];

/** The family's meetings, elections, offices and rules. Running them stays on the console. */
function GovernanceScreen() {
  const { part: asked } = useLocalSearchParams<{ part?: string }>(); // a notice about an office opens the offices
  const [part, setPart] = useState<Part>(PARTS.find((p) => p.id === asked)?.id || "meetings");
  const meetings = useApi<Meeting[]>("/governance/meetings/");
  const rights = useApi<MeetingRights>("/governance/meetings/rights/");
  const [calling, setCalling] = useState(false);
  const elections = useApi<Election[]>(part === "elections" ? "/governance/elections/" : null);
  const offices = useApi<Office[]>(part === "offices" ? "/governance/offices/" : null);
  const rules = useApi<Instrument[]>(part === "rules" ? "/governance/instruments/" : null);
  const current = { meetings, elections, offices, rules }[part];
  useRefocus(() => void current.reload());
  return (
    <Screen back title="Meetings and votes" lead="How the family decides things." action={part === "meetings" && rights.data?.can_call_meeting ? { label: "Call a meeting", icon: Plus, onPress: () => setCalling(true) } : undefined} onRefresh={current.refresh} refreshing={current.refreshing}>
      <Segmented label="Show" value={part} onChange={setPart} options={PARTS} />
      <View style={{ marginTop: 14 }}>
        {current.loading && !current.data ? <Skeleton rows={4} /> : current.error ? <ErrorNote message={current.error} onRetry={current.refresh} /> : (
          <>
            {part === "meetings" ? <Meetings rows={meetings.data || []} /> : null}
            {part === "elections" ? <Elections rows={elections.data || []} /> : null}
            {part === "offices" ? <Offices rows={offices.data || []} /> : null}
            {part === "rules" ? <Rules rows={rules.data || []} /> : null}
          </>
        )}
      </View>
      {rights.data ? <CallMeeting open={calling} rights={rights.data} onClose={() => setCalling(false)} onDone={() => { setCalling(false); void meetings.reload(); }} /> : null}
    </Screen>
  );
}

/** Call a meeting of a body you run, or of the whole family. The server decides who may. */
function CallMeeting({ open, rights, onClose, onDone }: { open: boolean; rights: MeetingRights; onClose: () => void; onDone: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const targets = meetingTargets(rights);
  const [of, setOf] = useState("");
  const [title, setTitle] = useState("");
  const [day, setDay] = useState("");
  const [time, setTime] = useState("");
  const [place, setPlace] = useState("");
  const [agenda, setAgenda] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const chosen = of || targets[0]?.id || "";
  const startsAt = whenIso(day, time);

  async function send() {
    setError(null);
    if (!title.trim()) return setError("Give the meeting a title.");
    if (!startsAt) return setError("Choose the date and the time.");
    setBusy(true);
    try {
      await call("/governance/meetings/", { method: "POST", body: JSON.stringify({
        body_id: chosen, title: title.trim(), starts_at: startsAt, location: place.trim(),
        agenda: agenda.split("\n").map((a) => a.trim()).filter(Boolean),
      }) });
      toast("Meeting called");
      setTitle(""); setDay(""); setTime(""); setPlace(""); setAgenda("");
      onDone();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet open={open} title="Call a meeting" onClose={onClose}>
      <Meta style={{ marginBottom: 2 }}>Of</Meta>
      <Chips label="Of" value={chosen} onChange={setOf} options={targets} />
      <View style={{ height: 12 }} />
      <TextField label="Title" value={title} onChangeText={setTitle} error={error} />
      <DateField label="Date" value={day} onChange={setDay} min={new Date().toISOString().slice(0, 10)} />
      <View style={{ height: 12 }} />
      <TimeField label="Time" value={time} onChange={setTime} />
      <View style={{ height: 12 }} />
      <TextField label="Place (optional)" value={place} onChangeText={setPlace} />
      <TextField label="Agenda (optional, one item per line)" value={agenda} onChangeText={setAgenda} multiline />
      <View style={{ height: 8 }} />
      <PrimaryButton label="Call the meeting" onPress={() => void send()} busy={busy} disabled={!chosen} />
    </Sheet>
  );
}

function Meetings({ rows }: { rows: Meeting[] }) {
  const open = useOpenDetail("/meeting/[id]");
  const openMeeting = (id: string) => open({ id });
  const { colors } = useTheme();
  const { coming, past } = splitMeetings(rows);
  if (!rows.length) return <Empty icon={Calendar}>No meetings yet. When one is called, it shows here.</Empty>;
  const [next, ...later] = coming;
  return (
    <>
      {next ? (
        <Appear>
          <Tap accessibilityRole="button" part="Next meeting" accessibilityLabel={`${next.title}, ${formatDateTime(next.starts_at)}`} to={0.98} onPress={() => openMeeting(next.id)}
            style={{ padding: 18, borderRadius: 22, backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, gap: 10 }}>
            <Text style={{ color: greenText(colors), fontFamily: FONT.bold, fontSize: 11, letterSpacing: 1.2 }}>NEXT MEETING</Text>
            <View style={{ flexDirection: "row", gap: 14, alignItems: "center" }}>
              <DateTile at={next.starts_at} />
              <View style={{ flex: 1 }}>
                <Title size={22}>{next.title}</Title>
                <Meta>{[next.body.name, formatDateTime(next.starts_at).split(", ").pop(), next.location].filter(Boolean).join(" · ")}</Meta>
              </View>
            </View>
            {answerWords(next.my_status) ? <Text style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 14 }}>{answerWords(next.my_status)}</Text>
              : next.can_rsvp ? <Text style={{ color: greenText(colors), fontFamily: FONT.bold, fontSize: 14 }}>Will you come?</Text> : null}
          </Tap>
        </Appear>
      ) : null}
      {later.length ? <><SectionHead title="Also coming" aside={later.length} /><MeetingRows rows={later} /></> : null}
      {past.length ? <><SectionHead title="Earlier" aside={past.length} /><MeetingRows rows={past} /></> : null}
    </>
  );
}

function MeetingRows({ rows }: { rows: Meeting[] }) {
  const open = useOpenDetail("/meeting/[id]");
  return (
    <Rows>
      {rows.map((m) => (
        <Row key={m.id} leading={<DateTile at={m.starts_at} />} title={m.title} meta={[formatDate(m.starts_at), m.body.name, m.my_status === "coming" && !m.can_rsvp ? null : answerWords(m.my_status)].filter(Boolean).join(" · ")}
          status={m.status === "cancelled" ? { label: "Cancelled", tone: "danger" } : m.minutes_status === "approved" ? { label: "Minutes", tone: "success" } : null}
          onPress={() => open({ id: m.id })} />
      ))}
    </Rows>
  );
}

function Elections({ rows }: { rows: Election[] }) {
  const open = useOpenDetail("/election/[id]");
  if (!rows.length) return <Empty icon={Vote}>No elections. When one opens, you can put someone forward or vote here.</Empty>;
  return (
    <Rows>
      {sortElections(rows).map((e) => {
        const won = winnersOf(e);
        return (
          <Row key={e.id} icon={Vote} tour="election.first" title={e.office.title}
            meta={won.length ? `Elected: ${won.join(", ")}` : [e.electorate_body, `${e.candidates.length} standing`].join(" · ")}
            status={e.can_vote ? { label: "Your vote", tone: "warning" } : { label: stageWords(e.status), tone: statusTone(e.status) }}
            onPress={() => open({ id: e.id })} />
        );
      })}
    </Rows>
  );
}

function Offices({ rows }: { rows: Office[] }) {
  if (!rows.length) return <Empty icon={Crown}>No offices are set up yet.</Empty>;
  return (
    <Rows>
      {rows.map((o) => <Row key={o.id} icon={Crown} title={o.title} meta={holdersLine(o)} arrow={false} />)}
    </Rows>
  );
}

function Rules({ rows }: { rows: Instrument[] }) {
  const open = useOpenDetail("/rule/[id]");
  const shown = readable(rows);
  if (!shown.length) return <Empty icon={BookMarked}>No family rules to read yet.</Empty>;
  return (
    <Rows>
      {shown.map((i) => (
        <Row key={i.id} icon={BookMarked} title={i.title} meta={`${labelFor(i.kind)} · ${versionLine(i)}`}
          onPress={() => open({ id: i.id })} />
      ))}
    </Rows>
  );
}

export default withSplit(GovernanceScreen, MeetingDetail, "/meeting/[id]", "Choose a meeting to see it here.");
