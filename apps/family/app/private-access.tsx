import { useEffect, useState } from "react";
import { View } from "react-native";
import { Eye } from "lucide-react-native";
import { ActionSheet, Body, Card, CheckRow, Empty, ErrorNote, Facts, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, SectionHead, Sheet, Skeleton, StatusDot, TextField, Title, useToast } from "@/design/ui";
import { PagedList } from "@/design/PagedList";
import { usePaged } from "@/lib/usePaged";
import { ReasonSheet } from "@/design/forms";
import { errorText } from "@/lib/api";
import { formatDate, formatDateTime, labelFor, statusTone } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";
import { router } from "expo-router";

type Request = {
  id: string;
  resource_type: string;
  resource_id: string;
  reason: string;
  kind: "consent" | "vote";
  status: string;
  access_level: "view" | "edit";
  is_emergency: boolean;
  objection: string;
  deadline_at: string | null;
  expires_at: string | null;
  requester_label?: string | null;
  grant_hours?: number;
  objection_is_mine?: boolean;
  subject: string;
  requester: string;
  can_answer: boolean;
  can_object: boolean;
  can_revoke: boolean;
  can_vote: boolean;
  refusal_reason?: string;
  shared_count?: number | null;
  shared_all?: boolean;
  created_at: string;
};
type MyRecord = { id: string; title: string; date: string | null };

// The areas the console may ask about; never the vault.
const AREA: Record<string, string> = {
  Task: "tasks", Event: "events", Calendar: "calendars", Conversation: "messages", Document: "documents",
  WelfareCase: "welfare cases", Enrolment: "education records", FinancialEntity: "personal finance books",
  Property: "private properties", ContactRecord: "private contacts",
};
const areaOf = (type: string) => AREA[type] || type;

type Choice = "answer" | "revoke" | "refuse" | "some" | null;
type Vote = "approve" | "reject" | null;

export default function PrivateAccessScreen() {
  const list = useApi<Request[]>("/authz/private-access/");
  const { call } = useSession();
  const toast = useToast();
  const [detailId, setDetailId] = useState<string | null>(null);
  const [choice, setChoice] = useState<Choice>(null);
  const [vote, setVote] = useState<Vote>(null);
  const [objecting, setObjecting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useRefocus(() => void list.reload());

  const selected = (list.data || []).find((item) => item.id === detailId) || null;

  async function send(path: string, body: unknown, done: string) {
    if (!selected) return;
    setBusy(true);
    setError(null);
    try {
      await call(`/authz/private-access/${selected.id}/${path.replace(/\/$/, "")}/`, {
        method: "POST",
        body: JSON.stringify(body),
      });
      toast(done);
      setChoice(null);
      setVote(null);
      setObjecting(false);
      setDetailId(null);
      await list.refresh();
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen
      back
      title="Private access"
      onRefresh={list.refresh}
      refreshing={list.refreshing}
    >
      <Meta style={{ marginBottom: 12 }}>Your answers are recorded.</Meta>
      {error ? <ErrorNote message={error} /> : null}
      {list.loading ? <Skeleton rows={3} /> : list.error ? <ErrorNote message={list.error} onRetry={list.refresh} /> : (list.data || []).length ? (
        <Rows>
          {(list.data || []).map((row) => (
            <Row
              key={row.id}
              icon={Eye}
              tour="access.first" title={`${row.subject}'s ${areaOf(row.resource_type)}`}
              meta={[row.is_emergency ? "Emergency" : null, `Asked by ${row.requester_label || row.requester}`, row.reason].filter(Boolean).join(" · ")}
              status={{ label: labelFor(row.status), tone: statusTone(row.status) }}
              aside={row.status === "approved" && row.expires_at ? "Shared now" : row.can_answer ? "Your answer" : null}
              onPress={() => {
                setError(null);
                setDetailId(row.id);
              }}
            />
          ))}
        </Rows>
      ) : (
        <Empty icon={Eye}>No private access requests are waiting for you.</Empty>
      )}

      <Sheet open={Boolean(selected)} title="Private access request" onClose={() => setDetailId(null)}>
        {selected ? (
          <View style={{ gap: 16 }}>
            <Title size={21}>{`${selected.subject}'s ${areaOf(selected.resource_type)}`}</Title>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 10 }}>
              <StatusDot label={labelFor(selected.status)} tone={statusTone(selected.status)} />
              {selected.is_emergency ? <StatusDot label="Emergency" tone="danger" /> : null}
            </View>
            <Facts
              items={[
                ["Asked by", selected.requester_label || selected.requester],
                ["About", selected.subject],
                ["Access", `View only, for ${selected.grant_hours ?? 12} hours`],
                ["Method", selected.kind === "vote" ? "Family vote" : "Your consent"],
                ["What they need, and why", selected.reason],
                ["Shared", selected.shared_all
                  ? `Everything the member had here${selected.shared_count ? ` (${selected.shared_count} ${selected.shared_count === 1 ? "record" : "records"})` : ""}`
                  : selected.shared_count ? `${selected.shared_count} ${selected.shared_count === 1 ? "record" : "records"} chosen by the member` : null],
                ["Refused because", selected.refusal_reason || null],
                [selected.kind === "vote" ? "Vote ends" : "Answer by", selected.deadline_at && (selected.status === "pending" || selected.status === "vote") ? formatDateTime(selected.deadline_at) : null],
                ["Access ends", selected.expires_at ? formatDateTime(selected.expires_at) : null],
                [selected.objection_is_mine === false ? `${selected.subject}'s objection` : "Your objection", selected.objection],
              ]}
            />
            {selected.can_answer ? (
              <PrimaryButton label="Answer consent request" onPress={() => setChoice("answer")} />
            ) : null}
            {selected.can_vote ? (
              <View style={{ gap: 10 }}>
                <PrimaryButton label="Approve in family vote" onPress={() => setVote("approve")} />
                <SecondaryButton label="Reject in family vote" danger onPress={() => setVote("reject")} />
              </View>
            ) : null}
            {selected.can_object ? (
              <SecondaryButton label={selected.objection ? "Change objection" : "Object to this vote"} onPress={() => setObjecting(true)} />
            ) : null}
            {selected.can_revoke ? (
              <SecondaryButton label="Revoke access now" danger onPress={() => setChoice("revoke")} />
            ) : null}
            {!selected.can_answer && !selected.can_vote && !selected.can_object && !selected.can_revoke ? (
              <Meta>There is nothing you need to do for this request.</Meta>
            ) : null}
            {busy ? <Meta>Working…</Meta> : null}
            {error ? <ErrorNote message={error} /> : null}
          </View>
        ) : null}
      </Sheet>

      <ActionSheet
        open={choice === "answer"}
        title="Answer this request"
        onClose={() => setChoice(null)}
        actions={[
          { label: "Choose what to share", hint: "Tick only the records they need. Nothing else is shared.", onPress: () => setChoice("some") },
          { label: selected?.resource_id ? "Share this record" : `Share all my ${areaOf(selected?.resource_type || "")}`, hint: `Read-only, for ${selected?.grant_hours ?? 12} hours, or until you end it.`, onPress: () => void send("decide", { decision: "view" }, "Shared for viewing") },
          { label: "Refuse", destructive: true, hint: "If you refuse, the console may still ask the family to vote.", onPress: () => setChoice("refuse") },
        ]}
      />
      <ReasonSheet
        open={choice === "refuse"}
        title="Refuse this request"
        intro="Your reason is shown to the console, and to the family if they are asked to vote."
        prompt="Why? (optional)"
        submitLabel="Refuse"
        required={false}
        destructive
        onClose={() => setChoice(null)}
        onSubmit={async (reason) => send("decide", { decision: "refuse", reason }, "Request refused")}
      />
      {selected && choice === "some" ? (
        <ShareSome
          request={selected}
          busy={busy}
          onClose={() => setChoice(null)}
          onShare={(ids) => void send("decide", { decision: "some", chosen_ids: ids }, `${ids.length} shared for viewing`)}
        />
      ) : null}
      <ActionSheet
        open={choice === "revoke"}
        title="Revoke this access"
        onClose={() => setChoice(null)}
        actions={[
          { label: "Revoke access", destructive: true, hint: "The console office loses access immediately.", onPress: () => void send("revoke/", {}, "Access revoked") },
        ]}
      />
      <ReasonSheet
        open={vote !== null}
        title={vote === "approve" ? "Approve in family vote" : "Reject in family vote"}
        intro={selected?.reason}
        prompt="Note for the record (optional)"
        submitLabel={vote === "approve" ? "Approve" : "Reject"}
        required={false}
        destructive={vote === "reject"}
        onClose={() => setVote(null)}
        onSubmit={async (reason) => {
          if (!vote) return;
          await send("vote/", { decision: vote, reason }, vote === "approve" ? "Vote recorded: approved" : "Vote recorded: rejected");
        }}
      />
      <ReasonSheet
        open={objecting}
        title="Object to this vote"
        intro="The family sees your objection. It does not stop the vote."
        prompt="Why do you object? (optional)"
        submitLabel="Save objection"
        required={false}
        onClose={() => setObjecting(false)}
        onSubmit={async (objection) => send("objection/", { objection }, "Objection saved")}
      />
    </Screen>
  );
}

/** The member's own records in the requested area, 10 at a time, to tick which to share. */
function ShareSome({ request, busy, onClose, onShare }: { request: Request; busy: boolean; onClose: () => void; onShare: (ids: string[]) => void }) {
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState<Record<string, MyRecord>>({});
  useEffect(() => {
    const t = setTimeout(() => setQuery(q.trim()), 300);
    return () => clearTimeout(t);
  }, [q]);
  const records = usePaged<MyRecord>(`/authz/private-access/${request.id}/records/${query ? `?q=${encodeURIComponent(query)}` : ""}`);
  const count = Object.keys(picked).length;
  return (
    <Sheet open title="Choose what to share" onClose={onClose}>
      <Meta style={{ marginBottom: 10 }}>{`They asked for: ${request.reason}`}</Meta>
      <TextField label="Search your records" value={q} onChangeText={setQ} placeholder="Part of a title" />
      <PagedList load={records} empty={query ? "Nothing matches." : "You have no records in this area."}>
        {(rows) => (
          <View>
            {rows.map((r) => (
              <CheckRow
                key={r.id}
                label={r.title}
                meta={r.date ? formatDate(r.date) : null}
                checked={Boolean(picked[r.id])}
                onToggle={() => setPicked((cur) => {
                  const next = { ...cur };
                  if (next[r.id]) delete next[r.id];
                  else next[r.id] = r;
                  return next;
                })}
              />
            ))}
          </View>
        )}
      </PagedList>
      <View style={{ height: 14 }} />
      <PrimaryButton label={count ? `Share ${count} ${count === 1 ? "record" : "records"}` : "Tick what to share"} disabled={!count} busy={busy} onPress={() => onShare(Object.keys(picked))} />
    </Sheet>
  );
}
