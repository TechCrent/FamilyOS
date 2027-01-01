import { useMemo, useState } from "react";
import { Text, View } from "react-native";
import { Check, Vote } from "lucide-react-native";
import { Appear, Pop, Tap } from "@/design/Motion";
import { Avatar } from "@/design/Avatar";
import { ChoiceSheet } from "@/design/ChoiceSheet";
import { useDetailParams } from "@/design/Split";
import { useTheme } from "@/design/theme";
import { FONT } from "@/design/fonts";
import { Body, Empty, ErrorNote, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, SectionHead, Sheet, Skeleton, StatusDot, Title, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { formatDateTime, statusTone } from "@/lib/format";
import { ballotCandidates, myNomination, stageWords, winnersOf, type Candidate, type Election } from "@/lib/governance";
import { useMemberNames } from "@/lib/members";
import { initials } from "@/lib/people";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

/** One election: its stage and who stands, putting someone forward, answering a nomination, and voting. */
export default function ElectionScreen() {
  const { id } = useDetailParams<{ id: string }>();
  const { call } = useSession();
  const toast = useToast();
  const list = useApi<Election[]>("/governance/elections/");
  const { members } = useMemberNames();
  const [nominating, setNominating] = useState(false);
  const [voting, setVoting] = useState(false);
  const [receipt, setReceipt] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const e = (list.data || []).find((x) => x.id === id);
  const people = useMemo(() => (members.data || []).filter((m) => m.person_id && !m.is_deceased).map((m) => ({ id: m.person_id as string, label: m.display_name })), [members.data]);
  if (!e) return <Screen back title="Election">{list.error ? <ErrorNote message={list.error} onRetry={list.refresh} /> : list.loading ? <Skeleton rows={4} /> : <Empty>This election can't be found.</Empty>}</Screen>;
  const post = (body: object) => call<{ receipt?: string }>(`/governance/elections/${id}/`, { method: "POST", body: JSON.stringify(body) });
  const mine = myNomination(e);
  const won = winnersOf(e);

  async function answer(accept: boolean) {
    setError(null);
    try {
      await post({ action: "respond", accept });
      toast(accept ? "You're standing" : "You've stepped back");
      await list.reload();
    } catch (err) {
      setError(errorText(err));
    }
  }

  return (
    <Screen name={e.office.title} back onRefresh={list.refresh} refreshing={list.refreshing}>
      <Appear>
        <Meta>{e.electorate_body}</Meta>
        <Title size={26}>{e.office.title}</Title>
        <View style={{ marginTop: 8, flexDirection: "row", gap: 8, alignItems: "center" }}>
          <StatusDot label={stageWords(e.status)} tone={statusTone(e.status)} />
          {e.status === "voting" && e.closes_at ? <Meta>Closes {formatDateTime(e.closes_at)}</Meta> : null}
        </View>
      </Appear>
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}
      {won.length ? <Winners names={won} /> : null}
      {mine && mine.accepted === null ? (
        <View style={{ marginTop: 16, gap: 10 }}>
          <Body>Someone put you forward. Will you stand?</Body>
          <PrimaryButton label="Yes, I'll stand" onPress={() => void answer(true)} />
          <SecondaryButton label="No, thank you" onPress={() => void answer(false)} />
        </View>
      ) : null}
      {e.can_vote ? <View style={{ marginTop: 16 }}><PrimaryButton label="Vote" onPress={() => setVoting(true)} /></View> : null}
      {e.i_voted ? <Meta style={{ marginTop: 12 }}>You have voted.</Meta> : null}
      <SectionHead title="Standing" aside={e.candidates.length || undefined} action={e.can_nominate ? { label: "Put someone forward", onPress: () => setNominating(true) } : undefined} />
      {e.candidates.length ? (
        <Rows>
          {e.candidates.map((c) => (
            <Row key={c.id} arrow={false} leading={<Avatar letters={initials(c.person)} size={40} />} title={c.is_me ? `${c.person} (you)` : c.person}
              meta={c.statement || null} status={c.accepted === null ? { label: "Asked", tone: "warning" } : c.accepted ? { label: "Standing", tone: "success" } : { label: "Stepped back", tone: "neutral" }} />
          ))}
        </Rows>
      ) : <Empty icon={Vote}>Nobody yet.{e.can_nominate ? " Put someone forward." : ""}</Empty>}
      {e.status === "certified" && e.result.counts?.length ? (
        <>
          <SectionHead title="Result" />
          <Rows>{e.result.counts.map((c) => <Row key={c.candidate} arrow={false} title={c.candidate} aside={`${c.votes}`} />)}</Rows>
        </>
      ) : null}
      <ChoiceSheet open={nominating} title="Put someone forward" intro="They are asked first and can say no." submitLabel="Put forward" onClose={() => setNominating(false)}
        fields={[{ name: "person_id", label: "Who", kind: "choice", required: true, options: people }, { name: "statement", label: "Why them (optional)", multiline: true }]}
        onSubmit={async (v) => { await post({ action: "nominate", person_id: v.person_id, statement: v.statement }); toast("Put forward"); await list.reload(); }} />
      <Ballot open={voting} election={e} onClose={() => setVoting(false)}
        onVote={async (body) => { const out = await post({ action: "vote", ...body }); setVoting(false); if (out?.receipt) setReceipt(out.receipt); else toast("Vote recorded. Votes are final."); await list.reload(); }} />
      <Sheet open={Boolean(receipt)} title="Your vote is in" onClose={() => setReceipt(null)}>
        <Body tone="secondary">Your vote is secret and final. Keep this code to check it was counted.</Body>
        <Text selectable style={{ fontFamily: FONT.bold, fontSize: 20, marginTop: 12 }}>{receipt}</Text>
      </Sheet>
    </Screen>
  );
}

function Winners({ names }: { names: string[] }) {
  const { colors } = useTheme();
  return (
    <Appear>
      <View style={{ marginTop: 16, padding: 18, borderRadius: 22, backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border }}>
        <Meta>Elected</Meta>
        <Title size={22}>{names.join(", ")}</Title>
      </View>
    </Appear>
  );
}

/** Pick one (or rank several) and vote. Votes are final, so it asks once more. */
function Ballot({ open, election, onClose, onVote }: { open: boolean; election: Election; onClose: () => void; onVote: (body: object) => Promise<void> }) {
  const { colors } = useTheme();
  const ranked = election.method === "ranked";
  const [picked, setPicked] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const toggle = (c: Candidate) => setPicked((cur) => (ranked ? (cur.includes(c.id) ? cur.filter((x) => x !== c.id) : [...cur, c.id]) : [c.id]));
  async function cast() {
    setBusy(true);
    setError(null);
    try {
      await onVote(ranked ? { ranking: picked } : { candidate_id: picked[0] });
      setPicked([]);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Sheet open={open} title="Vote" onClose={onClose}>
      <Body tone="secondary" style={{ marginBottom: 10 }}>{ranked ? "Tap in order, your first choice first." : "Choose one."} Votes are final.</Body>
      <View style={{ gap: 8 }}>
        {ballotCandidates(election).map((c) => {
          const place = picked.indexOf(c.id);
          const on = place >= 0;
          return (
            <Tap key={c.id} accessibilityRole="radio" accessibilityState={{ checked: on }} accessibilityLabel={on && ranked ? `${c.person}, choice ${place + 1}` : c.person} onPress={() => toggle(c)}
              style={{ minHeight: 56, borderRadius: 18, flexDirection: "row", alignItems: "center", gap: 12, paddingHorizontal: 14, backgroundColor: on ? colors.text : colors.surface, borderWidth: 1, borderColor: on ? colors.text : colors.border }}>
              <Avatar letters={initials(c.person)} size={36} />
              <Text style={{ flex: 1, color: on ? colors.bg : colors.text, fontFamily: FONT.bold, fontSize: 16 }}>{c.person}</Text>
              <Pop on={on}>{on ? (ranked ? <Text style={{ color: colors.bg, fontFamily: FONT.bold, fontSize: 16 }}>{place + 1}</Text> : <Check size={20} color={colors.bg} />) : <View />}</Pop>
            </Tap>
          );
        })}
      </View>
      {error ? <View style={{ marginTop: 10 }}><ErrorNote message={error} /></View> : null}
      <View style={{ marginTop: 16 }}><PrimaryButton label="Cast my vote" onPress={() => void cast()} busy={busy} disabled={!picked.length} /></View>
    </Sheet>
  );
}
