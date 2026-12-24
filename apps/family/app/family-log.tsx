import { useState } from "react";
import { View } from "react-native";
import { router } from "expo-router";
import { ScrollText } from "lucide-react-native";
import { Card, Empty, ErrorNote, Facts, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, SectionHead, Segmented, Sheet, Skeleton, StatusDot, Title, useToast } from "@/design/ui";
import { ReasonSheet } from "@/design/forms";
import { errorText } from "@/lib/api";
import { formatDateTime, type StatusTone } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { usePaged } from "@/lib/usePaged";
import { LocalPages, PagedList } from "@/design/PagedList";
import { useRefocus } from "@/lib/useRefocus";

/**
 * The family log, as you may read it.
 *
 * - Your own actions, and anything about records you can see. The administrator's
 *   changes are marked, and you can dispute them.
 * - Your disputes: once the administrator keeps a change, you can call a family vote.
 * - The full log: ask to read everything for 24 hours. The administrator decides, or,
 *   after a refusal or a day without an answer, you can call a family vote.
 *
 * Votes themselves arrive in Approvals, like any other family vote.
 */

type Entry = { id: string; department: string; summary: string; actor: string | null; by_admin: boolean; disputes: string[]; can_dispute: boolean; created_at: string };
type Vote = { status: string; deadline_at: string | null; voters: number; approvals: number; rejections: number; not_voted: number } | null;
type Dispute = { id: string; status: string; status_label: string; reason: string; answer: string; undo_note: string; created_at: string; entry: { summary: string }; vote: Vote; can_call_vote: boolean };
type FullLog = { id: string; status: string; status_label: string; reason: string; answer: string; created_at: string; expires_at: string | null; open_now: boolean; vote: Vote; can_call_vote: boolean };

const TONE: Record<string, StatusTone> = {
  open: "warning", pending: "warning", vote: "info", upheld: "warning", kept: "neutral", undone: "success",
  dismissed: "neutral", refused: "neutral", granted: "success", rejected: "neutral",
};

function voteText(vote: Vote) {
  if (!vote) return null;
  return `${vote.approvals} for, ${vote.rejections} against, ${vote.not_voted} yet to vote`;
}

export default function FamilyLogScreen() {
  const { call } = useSession();
  const toast = useToast();
  // 10 at a time with page numbers.
  // "Admin changes" shows only what the console did, so one can find a change to dispute.
  const [who, setWho] = useState<"all" | "admin">("all");
  const log = usePaged<Entry>(who === "admin" ? "/audit/?admin=true" : "/audit/");
  const disputes = useApi<Dispute[]>("/audit/disputes/");
  const requests = useApi<FullLog[]>("/audit/full-log/requests/");
  const [disputing, setDisputing] = useState<Entry | null>(null);
  const [asking, setAsking] = useState(false);
  const [open, setOpen] = useState<Dispute | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useRefocus(() => { void log.reload(); void disputes.reload(); void requests.reload(); });

  const fullLog = (requests.data || [])[0] || null;
  const isOpen = (requests.data || []).some((r) => r.open_now);
  const waiting = (requests.data || []).some((r) => ["pending", "vote"].includes(r.status));

  async function post(path: string, body: unknown, done: string) {
    setBusy(true);
    setError(null);
    try {
      await call(path, { method: "POST", body: JSON.stringify(body) });
      toast(done);
      await Promise.all([log.refresh(), disputes.refresh(), requests.refresh()]);
      return true;
    } catch (failure) {
      setError(errorText(failure));
      return false;
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen
      back
      title="Family log"
      lead="A permanent record of what's done in the family."
      onRefresh={() => { void log.refresh(); void disputes.refresh(); void requests.refresh(); }}
      refreshing={log.refreshing}
    >
      {error ? <ErrorNote message={error} /> : null}

      <SectionHead title="The full log" />
      <Card>
        <View style={{ gap: 12, padding: 16 }}>
          {isOpen ? (
            <Meta>The whole log is open to you until {fullLog?.expires_at ? formatDateTime(fullLog.expires_at) : "later today"}.</Meta>
          ) : (
            <Meta>You see your own actions and records you can open.</Meta>
          )}
          {fullLog && !isOpen ? (
            <View style={{ gap: 6 }}>
              <StatusDot label={fullLog.status_label} tone={TONE[fullLog.status] || "neutral"} />
              {fullLog.answer ? <Meta>Answer: {fullLog.answer}</Meta> : null}
              {voteText(fullLog.vote) ? <Meta>Family vote: {voteText(fullLog.vote)}</Meta> : null}
            </View>
          ) : null}
          {fullLog?.can_call_vote ? (
            <PrimaryButton label="Call a family vote" busy={busy} onPress={() => void post(`/audit/full-log/requests/${fullLog.id}/vote/`, {}, "Vote called. The family has been told.")} />
          ) : !isOpen && !waiting ? (
            <SecondaryButton label="Ask to see the full log" onPress={() => setAsking(true)} />
          ) : null}
        </View>
      </Card>

      {(disputes.data || []).length ? (
        <>
          <SectionHead title="Your disputes" />
          <LocalPages rows={disputes.data || []}>{(page) => (
          <Rows>
            {page.map((d) => (
              <Row
                key={d.id}
                icon={ScrollText}
                title={d.entry.summary}
                meta={[d.answer ? `Answer: ${d.answer}` : `You said: ${d.reason}`, voteText(d.vote)].filter(Boolean).join(" · ")}
                status={{ label: d.status_label, tone: TONE[d.status] || "neutral" }}
                onPress={() => setOpen(d)}
              />
            ))}
          </Rows>
          )}</LocalPages>
        </>
      ) : null}

      <SectionHead title="Recent" />
      <Segmented label="Show" value={who} onChange={setWho} options={[{ id: "all", label: "Everything" }, { id: "admin", label: "Admin changes" }]} />
      <View style={{ height: 12 }} />
      <PagedList load={log} emptyIcon={ScrollText} empty="Nothing recorded that you can see yet.">
        {(entries) => (
        <Rows>
          {entries.map((e) => (
            <Row
              key={e.id}
              icon={ScrollText}
              tour="log.first" title={e.summary}
              meta={[e.actor || "System", formatDateTime(e.created_at), e.disputes.length ? "Disputed" : null].filter(Boolean).join(" · ")}
              status={e.by_admin ? { label: "Admin change", tone: "info" } : null}
              onPress={e.can_dispute ? () => setDisputing(e) : undefined}
            />
          ))}
        </Rows>
        )}
      </PagedList>
      <Meta>Votes you can take part in appear in Approvals.</Meta>
      <SecondaryButton label="Open Approvals" onPress={() => router.push("/approvals")} />

      <ReasonSheet
        open={disputing !== null}
        title="Dispute this change"
        intro={disputing ? `${disputing.summary}\nThe administrator is asked to keep it, with a reason, or undo it. If they keep it, you can call a family vote.` : undefined}
        prompt="Why do you disagree?"
        submitLabel="Dispute it"
        onClose={() => setDisputing(null)}
        onSubmit={async (reason) => {
          if (!disputing) return;
          if (await post(`/audit/${disputing.id}/dispute/`, { reason }, "Disputed. The administrator has been told.")) setDisputing(null);
        }}
      />
      <ReasonSheet
        open={asking}
        title="Ask to see the full log"
        intro="If the administrator agrees, you can read the whole family log for 24 hours. If they refuse, or don't answer within a day, you can call a family vote."
        prompt="Why do you want to see it?"
        submitLabel="Ask"
        onClose={() => setAsking(false)}
        onSubmit={async (reason) => {
          if (await post("/audit/full-log/requests/", { reason }, "Asked. The administrator has been told.")) setAsking(false);
        }}
      />
      <Sheet open={open !== null} title="Your dispute" onClose={() => setOpen(null)}>
        {open ? (
          <View style={{ gap: 16 }}>
            <Title size={20}>{open.entry.summary}</Title>
            <StatusDot label={open.status_label} tone={TONE[open.status] || "neutral"} />
            <Facts
              items={[
                ["You said", open.reason],
                ["Disputed", formatDateTime(open.created_at)],
                ["Administrator's answer", open.answer || null],
                ["How it was undone", open.undo_note && open.undo_note !== open.answer ? open.undo_note : null],
                ["Family vote", voteText(open.vote)],
              ]}
            />
            {open.can_call_vote ? (
              <PrimaryButton
                label="Call a family vote"
                busy={busy}
                onPress={() => void post(`/audit/disputes/${open.id}/vote/`, {}, "Vote called. The family has been told.").then((ok) => ok && setOpen(null))}
              />
            ) : null}
          </View>
        ) : null}
      </Sheet>
    </Screen>
  );
}
