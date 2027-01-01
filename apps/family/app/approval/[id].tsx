import { useCallback, useEffect, useState } from "react";
import { Text, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { Body, Card, Empty, ErrorNote, Meta, PrimaryButton, Screen, SecondaryButton, SectionHead, Skeleton, StatusDot, Title, useToast } from "@/design/ui";
import { PersonSheet, ReasonSheet } from "@/design/forms";
import { PeopleSheet } from "@/design/PeopleSheet";
import { addEach } from "@/lib/addMany";
import { ChoiceSheet } from "@/design/ChoiceSheet";
import { ActionSheet, LinkButton } from "@/design/ui";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { errorText, loadError } from "@/lib/api";
import { formatDateTime, formatMoney, labelFor, statusTone } from "@/lib/format";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";
import { useUnread } from "@/lib/unread";
import { owner, SETTLED } from "@/lib/approvals";
import { useRecordNav } from "@/lib/navigation";
import { offersConditional, offeredDecisions } from "@/lib/place";
import { routeFor } from "@/lib/recordRoutes";
import { ChangeSummary, type FinanceChange } from "@/design/FinanceChanges";

type Condition = { id: string; text: string; met: boolean; met_at?: string | null; met_by?: string | null; proof_note?: string };
type Detail = {
  id: string;
  title: string;
  summary: string;
  amount?: string | null;
  terms?: string | null;
  department: string;
  status: string;
  status_label: string;
  requester: string;
  is_emergency?: boolean;
  emergency_justification?: string;
  deadline_at?: string | null;
  version: number;
  review?: { due_at?: string | null; done: boolean; outcome?: string | null; note?: string | null; by?: string | null; at?: string | null } | null;
  revisions: { at: string; changed: string[]; before: Record<string, string>; after: Record<string, string>; approvals_cancelled: number }[];
  decisions: { id?: string; decision: string; actor: string; for?: string | null; reason: string; created_at?: string }[];
  conditions: Condition[];
  finance_change?: FinanceChange | null;
  watchers: { username: string; name: string }[];
  discussions: { visibility: string; body: string; author: string }[];
  you: { asked: boolean; decide: boolean; deciding_for: { username: string; name: string }[]; watching: boolean; can_change: boolean; can_review: boolean;
    /** What this person may answer now (approve, return, reject). Older servers don't send it: then all three are offered. */
    decisions?: string[] };
  /** The record this is about, when the viewer may open it. */
  record?: { type: string; id: string; label?: string; name?: string } | null;
};

type Decision = "approve" | "return" | "reject";
const DECISION: Record<Decision, { label: string; title: string; prompt: string; required: boolean; destructive?: boolean; done: string }> = {
  approve: { label: "Approve", title: "Approve this request", prompt: "Note for the record (optional)", required: false, done: "Approved" },
  return: { label: "Return for changes", title: "Return for changes", prompt: "What needs to change?", required: true, done: "Returned to the requester" },
  reject: { label: "Reject", title: "Reject this request", prompt: "Why is it rejected?", required: true, destructive: true, done: "Rejected" },
};

/** One request: read it, see what others decided, then decide. The server refuses self-approval regardless. */
export default function ApprovalScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const nav = useRecordNav("ApprovalRequest", id);
  const { call, session } = useSession();
  const { colors } = useTheme();
  const toast = useToast();
  const unread = useUnread();
  const { nameOf } = useMemberNames();
  const [d, setD] = useState<Detail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [deciding, setDeciding] = useState<Decision | null>(null);
  const [conditional, setConditional] = useState(false);
  const [forWhom, setForWhom] = useState<string | null>(null);
  const [meeting, setMeeting] = useState<Condition | null>(null);
  const [changing, setChanging] = useState(false);
  const [withdrawing, setWithdrawing] = useState(false);
  const [addingWatcher, setAddingWatcher] = useState(false);
  const [reviewing, setReviewing] = useState<"menu" | "concern" | null>(null);
  const { members } = useMemberNames();

  const load = useCallback(async () => {
    try {
      setD(await call<Detail>(`/approvals/requests/${id}/`));
      setError(null);
    } catch (err) {
      setError(loadError(err, "Could not load the request"));
    }
  }, [call, id]);
  useEffect(() => {
    void load();
  }, [load]);

  if (!d) {
    return <Screen back pin={nav} title=" ">{error ? <ErrorNote message={error} onRetry={() => void load()} /> : <Skeleton rows={3} />}</Screen>;
  }

  const ownRequest = d.you.asked;
  const open = !SETTLED.includes(d.status);
  const spec = deciding ? DECISION[deciding] : null;
  const standIn = d.you.deciding_for;
  const canDecide = d.you.decide || standIn.length > 0;
  const offered = offeredDecisions(["approve", "return", "reject"] as const, d.you);
  const recordPath = d.record ? routeFor({ type: d.record.type, id: d.record.id }) : null;
  const forName = standIn.find((p) => p.username === forWhom)?.name;

  async function post(path: string, body: object, done?: string) {
    try {
      setD(await call<Detail>(`/approvals/requests/${d!.id}/${path}`, { method: "POST", body: JSON.stringify(body) }));
      if (done) toast(done);
    } catch (err) {
      toast(errorText(err));
    }
  }
  function startDecision(kind: Decision | "conditional") {
    if (!d!.you.decide && standIn.length === 1) setForWhom(standIn[0].username);
    if (kind === "conditional") setConditional(true);
    else setDeciding(kind);
  }

  return (
    <Screen name={d.title} back pin={nav}>
      <Title size={25}>{d.title}</Title>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 12, marginTop: 8, flexWrap: "wrap" }}>
        <StatusDot label={d.status_label} tone={statusTone(d.status)} />
        {d.is_emergency ? <StatusDot label="Emergency" tone="danger" /> : null}
      </View>
      <Meta style={{ marginTop: 6 }}>{`Requested by ${nameOf(d.requester)} · ${owner(d.department)}${d.deadline_at ? ` · decide by ${formatDateTime(d.deadline_at)}` : ""}`}</Meta>
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}

      <Card style={{ marginTop: 16 }}>
        <View style={{ padding: 16 }}>
          <Body>{d.summary || "No summary was given."}</Body>
          {d.amount ? <Meta style={{ marginTop: 8 }}>{`Amount: ${formatMoney(d.amount)}`}</Meta> : null}
          {d.terms ? <Meta style={{ marginTop: 4 }}>{`Terms: ${d.terms}`}</Meta> : null}
          {d.is_emergency && d.emergency_justification ? <Meta style={{ marginTop: 4 }}>{`Why it's an emergency: ${d.emergency_justification}`}</Meta> : null}
          {d.version > 1 ? <Meta style={{ marginTop: 4 }}>{`Changed ${d.version - 1} time${d.version > 2 ? "s" : ""} since it was asked.`}</Meta> : null}
        </View>
      </Card>
      {d.finance_change ? <ChangeSummary change={d.finance_change} /> : null}
      {recordPath && d.record ? <LinkButton label={`Open ${d.record.name || d.record.label || "the record"}`} onPress={() => router.push(recordPath as never)} /> : null}
      {d.review ? (
        <Meta style={{ marginTop: 10 }}>
          {d.review.done
            ? `Emergency approval reviewed by ${d.review.by}: ${d.review.outcome === "confirmed" ? "confirmed" : `concern raised (${d.review.note})`}.`
            : `Emergency approval: another approver reviews it by ${d.review.due_at ? formatDateTime(d.review.due_at) : "7 days after"}.`}
        </Meta>
      ) : null}

      <View style={{ marginTop: 18, gap: 10 }}>
        {ownRequest ? (
          <>
            <Meta>You asked for this, so someone else decides it.</Meta>
            {d.you.can_change ? <SecondaryButton label="Change the request" onPress={() => setChanging(true)} /> : null}
            {/* The requester can take it back until it is decided (server: withdraw_request). */}
            {!["approved", "rejected", "withdrawn", "closed", "expired", "emergency_approved"].includes(d.status)
              ? <SecondaryButton label="Withdraw the request" onPress={() => setWithdrawing(true)} /> : null}
          </>
        ) : open && canDecide ? (
          <>
            {!d.you.decide ? <Meta>{`You're standing in for ${standIn.map((p) => p.name).join(", ")}.`}</Meta> : null}
            {offered.includes("approve") ? <PrimaryButton label="Approve" onPress={() => startDecision("approve")} /> : null}
            {d.finance_change || !offered.includes("approve") || !offersConditional(d.you) ? null : <SecondaryButton label="Approve with conditions" onPress={() => startDecision("conditional")} />}
            {offered.includes("return") || offered.includes("reject") ? (
              <View style={{ flexDirection: "row", gap: 10 }}>
                {offered.includes("return") ? <View style={{ flex: 1 }}><SecondaryButton label="Return" onPress={() => startDecision("return")} /></View> : null}
                {offered.includes("reject") ? <View style={{ flex: 1 }}><SecondaryButton label="Reject" danger onPress={() => startDecision("reject")} /></View> : null}
              </View>
            ) : null}
            {!offered.length ? <Meta>There is nothing for you to answer here.</Meta> : null}
          </>
        ) : d.you.can_review ? (
          <PrimaryButton label="Review this emergency approval" onPress={() => setReviewing("menu")} />
        ) : d.you.watching ? (
          <Meta>You're watching this request.</Meta>
        ) : (
          <Meta>{open ? "Waiting for the approvers." : "This request is no longer waiting for a decision."}</Meta>
        )}
      </View>

      <SectionHead title="Decisions so far" aside={d.decisions.length || undefined} />
      {d.decisions.length ? (
        <Card>
          {d.decisions.map((x, i) => (
            <View key={x.id || i} style={{ padding: 16, gap: 4, borderBottomWidth: i < d.decisions.length - 1 ? 1 : 0, borderBottomColor: colors.border }}>
              <View style={{ flexDirection: "row", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <StatusDot label={labelFor(x.decision)} tone={statusTone(x.decision)} />
                <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 14 }}>{`by ${nameOf(x.actor)}${x.for ? ` for ${x.for}` : ""}`}</Text>
              </View>
              {x.reason ? <Body tone="secondary">{x.reason}</Body> : null}
              {x.created_at ? <Meta>{formatDateTime(x.created_at)}</Meta> : null}
            </View>
          ))}
        </Card>
      ) : (
        <Empty>No decisions recorded yet.</Empty>
      )}

      {d.conditions.length ? (
        <>
          <SectionHead title="Conditions" aside={d.conditions.filter((c) => !c.met).length ? `${d.conditions.filter((c) => !c.met).length} open` : "All met"} />
          <Card>
            {d.conditions.map((c, i) => (
              <View key={c.id} style={{ padding: 16, gap: 4, borderBottomWidth: i < d.conditions.length - 1 ? 1 : 0, borderBottomColor: colors.border }}>
                <StatusDot label={c.met ? "Met" : "Open"} tone={c.met ? "success" : "warning"} />
                <Body>{c.text}</Body>
                {c.met ? <Meta>{`${c.met_by || "Someone"}${c.met_at ? `, ${formatDateTime(c.met_at)}` : ""}${c.proof_note ? ` · ${c.proof_note}` : ""}`}</Meta>
                  : ownRequest && d.status === "conditionally_approved" ? <LinkButton label="Tick off, with proof" onPress={() => setMeeting(c)} /> : null}
              </View>
            ))}
          </Card>
        </>
      ) : null}

      {d.revisions.length ? (
        <>
          <SectionHead title="Changes" aside={d.revisions.length} />
          <Card>
            {d.revisions.map((r, i) => (
              <View key={i} style={{ padding: 16, gap: 4, borderBottomWidth: i < d.revisions.length - 1 ? 1 : 0, borderBottomColor: colors.border }}>
                <Body>{r.changed.map((k) => `${k}: ${r.before[k] || "none"} → ${r.after[k] || "none"}`).join("; ")}</Body>
                <Meta>{`${formatDateTime(r.at)}${r.approvals_cancelled ? ` · ${r.approvals_cancelled} approval${r.approvals_cancelled === 1 ? "" : "s"} cancelled` : ""}`}</Meta>
              </View>
            ))}
          </Card>
        </>
      ) : null}

      <SectionHead title="Watching" aside={d.watchers.length || undefined}
        action={ownRequest ? { label: "Add", onPress: () => setAddingWatcher(true) } : undefined} />
      {d.watchers.length ? <Meta>{d.watchers.map((w) => w.name).join(", ")}</Meta> : <Meta>Nobody else follows this request.</Meta>}
      {d.you.watching ? <LinkButton label="Stop watching" onPress={async () => {
        try {
          await call(`/approvals/requests/${d.id}/watchers/`, { method: "DELETE" });
          router.back();
        } catch (err) {
          toast(errorText(err));
        }
      }} /> : null}

      {d.discussions.length ? (
        <>
          <SectionHead title="Discussion you can see" />
          <Card>
            {d.discussions.map((x, i) => (
              <View key={i} style={{ padding: 16, gap: 4, borderBottomWidth: i < d.discussions.length - 1 ? 1 : 0, borderBottomColor: colors.border }}>
                <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
                  <Text style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 14 }}>{nameOf(x.author)}</Text>
                  <Meta>{labelFor(x.visibility)}</Meta>
                </View>
                <Body>{x.body}</Body>
              </View>
            ))}
          </Card>
        </>
      ) : null}

      <ReasonSheet
        open={Boolean(spec)}
        title={spec?.title || ""}
        intro={d.title}
        prompt={spec?.prompt || ""}
        submitLabel={spec?.label || ""}
        required={spec?.required}
        destructive={spec?.destructive}
        onClose={() => { setDeciding(null); setForWhom(null); }}
        onSubmit={async (reason) => {
          if (!deciding || !spec) return;
          // Same payload as the console. A stand-in names whose vote it is.
          await call(`/approvals/requests/${d.id}/decide/`, { method: "POST", body: JSON.stringify({ decision: deciding, reason, on_behalf_of: d.you.decide ? undefined : forWhom }) });
          toast(forName ? `${spec.done} for ${forName}` : spec.done);
          unread.refresh();
          router.back();
        }}
      />
      <PersonSheet open={!d.you.decide && standIn.length > 1 && (Boolean(deciding) || conditional) && !forWhom}
        title="Deciding for whom?" people={standIn} onPick={(u) => setForWhom(u)} onClose={() => { setDeciding(null); setConditional(false); }} />
      <ChoiceSheet open={conditional && (d.you.decide || Boolean(forWhom))} title="Approve with conditions" submitLabel="Approve with conditions"
        intro="The request reads “Approved, conditions open” until the person who asked ticks each one off with proof."
        fields={[{ name: "conditions", label: "Conditions, one per line", required: true }, { name: "reason", label: "Note for the record (optional)" }]}
        onClose={() => { setConditional(false); setForWhom(null); }}
        onSubmit={async (v) => {
          const conditions = v.conditions.split(/\n+/).map((x) => x.trim()).filter(Boolean);
          await call(`/approvals/requests/${d.id}/decide/`, { method: "POST", body: JSON.stringify({ decision: "conditional", conditions, reason: v.reason, on_behalf_of: d.you.decide ? undefined : forWhom }) });
          toast("Approved with conditions");
          unread.refresh();
          router.back();
        }} />
      <ReasonSheet open={Boolean(meeting)} title="Tick off a condition" intro={meeting?.text} prompt="Proof: what was done?"
        submitLabel="Tick it off" required onClose={() => setMeeting(null)}
        onSubmit={async (note) => {
          if (!meeting) return;
          await post(`conditions/${meeting.id}/met/`, { note }, "Ticked off");
          setMeeting(null);
        }} />
      <ReasonSheet open={withdrawing} title="Withdraw the request" intro={d.title} prompt="Why are you withdrawing it? (optional)"
        submitLabel="Withdraw" destructive onClose={() => setWithdrawing(false)}
        onSubmit={async (reason) => {
          await call(`/approvals/requests/${d.id}/withdraw/`, { method: "POST", body: JSON.stringify({ reason }) });
          setWithdrawing(false);
          toast("Withdrawn. The approvers see it as withdrawn.");
          await load();
        }} />
      <ChoiceSheet open={changing} title="Change the request" submitLabel="Save the change" destructive
        intro="Any change cancels the approvals given so far; the approvers decide again."
        fields={[
          { name: "summary", label: "Purpose", initial: d.summary },
          { name: "amount", label: "Amount (optional)", initial: d.amount || "", money: true },
          { name: "terms", label: "Terms (optional)", initial: d.terms || "" },
        ]}
        onClose={() => setChanging(false)}
        onSubmit={async (v) => {
          setD(await call<Detail>(`/approvals/requests/${d.id}/change/`, { method: "POST", body: JSON.stringify(v) }));
          toast("Changed. The approvers decide again.");
        }} />
      <PeopleSheet open={addingWatcher} title="Who can watch it?" submitLabel={(n) => (n > 1 ? `Add ${n} people` : "Add")} onClose={() => setAddingWatcher(false)}
        people={(members.data || []).filter((m) => m.username && m.username !== session?.username).map((m) => ({ username: m.username as string, name: m.display_name }))}
        taken={d.watchers.map((w) => w.username)}
        onSubmit={async (usernames) => {
          const names = new Map((members.data || []).map((m) => [m.username as string, m.display_name]));
          try {
            await addEach(usernames, (k) => names.get(k) || k, (username) => call(`/approvals/requests/${d.id}/watchers/`, { method: "POST", body: JSON.stringify({ username }) }), errorText);
          } finally {
            void load();
          }
        }} />
      <ActionSheet open={reviewing === "menu"} title="Review this emergency approval" onClose={() => setReviewing(null)} actions={[
        { label: "Confirm it was right", onPress: () => void post("emergency-review/", { outcome: "confirmed" }, "Confirmed") },
        { label: "Raise a concern", destructive: true, onPress: () => setReviewing("concern") },
      ]} />
      <ReasonSheet open={reviewing === "concern"} title="Raise a concern" prompt="What's the concern?" submitLabel="Raise it" required destructive
        onClose={() => setReviewing(null)} onSubmit={async (note) => {
          await post("emergency-review/", { outcome: "concern", note }, "Concern raised. The family manager is told.");
          setReviewing(null);
        }} />
    </Screen>
  );
}
