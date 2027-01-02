import { useState } from "react";
import { View } from "react-native";
import { router } from "expo-router";
import { Download, Gavel, Stamp, UserRoundCheck } from "lucide-react-native";
import { ActionSheet, Body, Empty, ErrorNote, LinkButton, Meta, Row, Rows, Screen, SectionHead, Segmented, Sheet, Skeleton, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { LocalPages } from "@/design/PagedList";
import { HandoversOffered, SuccessorsAsked } from "@/design/PlaceLists";
import { departmentIcon } from "@/design/departments";
import { ExportSheet } from "@/design/ExportSheet";
import { INBOX_VIEWS, owner, type InboxRow, type InboxView } from "@/lib/approvals";
import { formatDateTime, formatRelative, statusTone } from "@/lib/format";
import { useMemberNames } from "@/lib/members";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";
import { useEvery } from "@/lib/useEvery";

// A family decision put to the vote.
type Vote = { id: string; reference: string; title: string; body: string; purpose: string; proposed_action: string;
  closes_at: string | null; secret_ballot: boolean; mine: boolean; proxy_for: Record<string, string> };

const EMPTY: Record<InboxView, string> = {
  waiting: "Nothing is waiting for your decision.",
  sent: "You haven't asked for anything yet.",
  approved: "Nothing approved yet.",
  rejected: "Nothing rejected.",
  expired: "Nothing has expired.",
};

/** The Approval Centre (A9): Waiting for me, Sent by me, Approved, Rejected, Expired. */
export default function ApprovalsScreen() {
  const [view, setView] = useState<InboxView>("waiting");
  const inbox = useApi<InboxRow[]>(`/approvals/inbox/?view=${view}`);
  const away = useApi<{ given: { person: string; ends_at: string; active: boolean }[]; held: { person: string; active: boolean }[] }>("/approvals/delegations/");
  const votes = useApi<Vote[]>(view === "waiting" ? "/governance/my-votes/" : null);
  const { call } = useSession();
  const toast = useToast();
  const { nameOf } = useMemberNames();
  const [exporting, setExporting] = useState(false);
  const [voting, setVoting] = useState<{ vote: Vote; principal?: string } | null>(null);
  const [choosing, setChoosing] = useState<Vote | null>(null);
  const [receipt, setReceipt] = useState<string | null>(null);
  const [voteError, setVoteError] = useState<string | null>(null);
  useRefocus(() => { void inbox.reload(); void away.reload(); void votes.reload(); });

  async function cast(choice: "for" | "against" | "abstain") {
    if (!voting) return;
    const { vote, principal } = voting;
    setVoting(null);
    try {
      const out = await call<{ receipt?: string }>(`/governance/proposals/${vote.id}/`, {
        method: "POST", body: JSON.stringify({ action: "vote", choice, ...(principal ? { principal_id: principal } : {}) }),
      });
      if (out?.receipt) setReceipt(out.receipt);
      else toast("Vote recorded. Votes are final.");
      await votes.reload();
    } catch (err) {
      setVoteError(errorText(err));
    }
  }
  useEvery(() => void inbox.reload());

  const standIn = away.data?.given.find((g) => g.active);
  const holding = (away.data?.held || []).filter((h) => h.active).map((h) => h.person);

  return (
    <Screen back title="Approvals" onRefresh={inbox.refresh} refreshing={inbox.refreshing}
      action={{ icon: Download, label: "Export my approvals", onPress: () => setExporting(true) }}>
      <Segmented label="Show" value={view} onChange={setView} options={INBOX_VIEWS} />
      <View style={{ marginTop: 12, marginBottom: 12, gap: 4 }}>
        {standIn ? <Meta>{`${standIn.person} is standing in for you until ${formatDateTime(standIn.ends_at)}.`}</Meta> : null}
        {holding.length ? <Meta>{`You're standing in for ${holding.join(", ")}. Their requests are marked.`}</Meta> : null}
        <LinkButton label={standIn ? "Change who stands in for you" : "Away? Choose someone to stand in"} onPress={() => router.push("/approvals-away")} />
      </View>
      {voteError ? <ErrorNote message={voteError} /> : null}
      {view === "waiting" ? <><HandoversOffered /><SuccessorsAsked /></> : null}
      {view === "waiting" && (votes.data || []).length ? (
        <>
          <SectionHead title="Votes" aside={(votes.data || []).length} />
          <Rows>
            {(votes.data || []).map((v) => (
              <Row key={v.id} icon={Gavel} title={v.title}
                meta={[v.body, v.reference, v.closes_at ? `Closes ${formatDateTime(v.closes_at)}` : null, v.secret_ballot ? "Secret ballot" : null,
                  Object.keys(v.proxy_for).length ? `You hold a proxy for ${Object.values(v.proxy_for).join(", ")}` : null].filter(Boolean).join(" · ")}
                status={{ label: "Vote", tone: "warning" }}
                onPress={() => {
                  setVoteError(null);
                  const proxies = Object.keys(v.proxy_for);
                  if (v.mine && !proxies.length) setVoting({ vote: v });
                  else if (!v.mine && proxies.length === 1) setVoting({ vote: v, principal: proxies[0] });
                  else setChoosing(v);
                }} />
            ))}
          </Rows>
          <SectionHead title="Requests" />
        </>
      ) : null}
      {inbox.loading ? <Skeleton rows={3} /> : inbox.error ? <ErrorNote message={inbox.error} onRetry={inbox.refresh} /> : (inbox.data || []).length ? (
        <LocalPages rows={inbox.data || []} resetKey={view}>{(page) => (
          <Rows>
            {page.map((q) => (
              <Row
                key={q.id}
                icon={q.role === "standing_in" ? UserRoundCheck : departmentIcon(q.department)}
                tour="approval.first" title={q.title}
                meta={[
                  q.role === "asked" ? "You asked" : `From ${nameOf(q.requester)}`,
                  q.for ? `For ${q.for}` : q.role === "watching" ? "Watching" : null,
                  owner(q.department),
                  q.conditions_open ? `${q.conditions_open} condition${q.conditions_open === 1 ? "" : "s"} open` : null,
                  q.review_due ? "Review due" : null,
                  q.deadline_at && view === "waiting" ? `Decide by ${formatDateTime(q.deadline_at)}` : formatRelative(q.updated_at),
                ].filter(Boolean).join(" · ")}
                status={{ label: q.status_label, tone: q.is_emergency ? "danger" : statusTone(q.status) }}
                onPress={() => router.push({ pathname: "/approval/[id]", params: { id: q.id } })}
              />
            ))}
          </Rows>
        )}</LocalPages>
      ) : (
        <Empty icon={Stamp}>{EMPTY[view]}</Empty>
      )}
      {/* Money asked from a book waits in that book, not here. */}
      {view === "sent" ? <Meta style={{ marginTop: 12 }}>Money requests are in their book, under Waiting.</Meta> : null}
      <ActionSheet open={Boolean(choosing)} title="Whose vote?" onClose={() => setChoosing(null)}
        actions={choosing ? [
          ...(choosing.mine ? [{ label: "My own vote", onPress: () => setVoting({ vote: choosing }) }] : []),
          ...Object.entries(choosing.proxy_for).map(([pid, name]) => ({ label: `For ${name}, as their proxy`, onPress: () => setVoting({ vote: choosing, principal: pid }) })),
        ] : []} />
      <ActionSheet open={Boolean(voting)} title={voting ? `${voting.vote.title}${voting.principal ? ` (for ${voting.vote.proxy_for[voting.principal]})` : ""}: ${voting.vote.proposed_action.slice(0, 160)}` : ""}
        onClose={() => setVoting(null)}
        actions={[
          { label: "For", onPress: () => void cast("for") },
          { label: "Against", onPress: () => void cast("against") },
          { label: "Abstain", onPress: () => void cast("abstain") },
        ]} />
      <Sheet open={Boolean(receipt)} title="Your ballot receipt" onClose={() => setReceipt(null)}>
        <Body>{`Keep this code to check your vote was counted. It's shown only once: ${receipt || ""}`}</Body>
      </Sheet>
      <ExportSheet open={exporting} title="Export my approvals" path="/approvals/export/?scope=mine" onClose={() => setExporting(false)} />
    </Screen>
  );
}
