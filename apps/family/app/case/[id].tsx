import { useCallback, useEffect, useState } from "react";
import { RecordDocuments } from "@/design/RecordDocuments";
import { Text, View } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { ActionSheet, Body, Card, Empty, ErrorNote, Facts, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, SectionHead, Skeleton, StatusDot, Title, useToast, type SheetAction } from "@/design/ui";
import { ChoiceSheet, type ChoiceField } from "@/design/ChoiceSheet";
import { HandHeart } from "lucide-react-native";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { errorText, loadError } from "@/lib/api";
import { formatDateTime, formatMoney, labelFor, statusTone } from "@/lib/format";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";
import { ASSIST_NEXT, CASE_NEEDS_REASON, CASE_NEXT, type Case, type CaseAssistance } from "@/lib/welfare";
import { useRecordNav } from "@/lib/navigation";

type Event = { action: string; actor: string | null; from: string; to: string; reason: string; at: string };
type Form = { title: string; intro?: string; fields: ChoiceField[]; submitLabel: string; destructive?: boolean; run: (v: Record<string, string>) => Promise<void> };

/** One support case, showing only what the server lets this person see. */
export default function CaseScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const nav = useRecordNav("WelfareCase", id);
  const { call } = useSession();
  const { colors } = useTheme();
  const { nameOf, members } = useMemberNames();
  const toast = useToast();
  const [c, setC] = useState<Case | null>(null);
  const [history, setHistory] = useState<Event[]>([]);
  const [assistance, setAssistance] = useState<CaseAssistance[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState<Form | null>(null);
  const [menu, setMenu] = useState<{ title: string; actions: SheetAction[] } | null>(null);

  const load = useCallback(async () => {
    try {
      const [k, h, a] = await Promise.all([
        call<Case>(`/welfare/cases/${id}/`),
        call<Event[]>(`/welfare/cases/${id}/history/`).catch(() => [] as Event[]),
        call<CaseAssistance[]>(`/welfare/cases/${id}/assistance/`).catch(() => [] as CaseAssistance[]),
      ]);
      setC(k);
      setHistory(h);
      setAssistance(Array.isArray(a) ? a : []);
      setError(null);
    } catch (err) {
      setError(loadError(err, "Could not load the case"));
    }
  }, [call, id]);
  useEffect(() => {
    void load();
  }, [load]);

  if (!c) return <Screen back pin={nav} title=" ">{error ? <ErrorNote message={error} onRetry={() => void load()} /> : <Skeleton rows={3} />}</Screen>;

  const notes = (c.notes || []).filter((n) => !n.internal);
  const moves = history.filter((e) => e.to && e.from !== e.to);
  const caseId = c.id;

  async function post(path: string, body: object, done: string) {
    await call(path, { method: "POST", body: JSON.stringify(body) });
    toast(done);
    await load();
  }
  const tap = (path: string, body: object, done: string) => void post(path, body, done).catch((err) => setError(errorText(err)));

  // Officer actions on the case; each shows only when the server says it's allowed.
  function move(s: string) {
    if (CASE_NEEDS_REASON.includes(s) || s === "resolved") {
      const resolved = s === "resolved";
      setForm({
        title: resolved ? "Resolve the case" : `Move to ${labelFor(s).toLowerCase()}`,
        submitLabel: resolved ? "Resolve" : "Move case",
        destructive: s === "declined" || s === "ineligible",
        fields: [{ name: "text", label: resolved ? "Outcome" : "Reason", required: true, multiline: true }],
        run: (v) => post(`/welfare/cases/${caseId}/status/`, resolved ? { status: s, outcome: v.text } : { status: s, reason: v.text }, "Case updated."),
      });
    } else tap(`/welfare/cases/${caseId}/status/`, { status: s }, "Case updated.");
  }
  const caseActions: SheetAction[] = [
    ...(c.can_assign ? [{
      label: c.owner ? "Change who looks after it" : "Choose who looks after it",
      onPress: () => setForm({
        title: "Who looks after the case?",
        submitLabel: "Assign",
        intro: "Choose a welfare officer.",
        fields: [{ name: "username", label: "Welfare officer", kind: "choice" as const, required: true,
          options: (members.data || []).filter((m) => m.username).map((m) => ({ id: m.username as string, label: m.display_name })) }],
        run: (v) => post(`/welfare/cases/${caseId}/owner/`, { username: v.username }, "Assigned."),
      }),
    }] : []),
    ...(c.can_manage && !c.via_emergency_access ? [{
      label: "Add a note",
      onPress: () => setForm({
        title: "Add a note",
        submitLabel: "Add note",
        fields: [
          { name: "text", label: "Note", required: true, multiline: true },
          { name: "source", label: "Where it comes from", kind: "choice" as const, initial: "observation", options: [
            { id: "observation", label: "Observation" }, { id: "reported", label: "Reported (not verified)" }, { id: "beneficiary", label: "Their own account" },
          ] },
        ],
        run: (v) => post(`/welfare/cases/${caseId}/notes/`, { text: v.text, source: v.source || "observation" }, "Note added."),
      }),
    }] : []),
    ...(c.can_manage ? (CASE_NEXT[c.status] || []).map((s) => ({ label: s === "resolved" ? "Resolve" : `Move to ${labelFor(s).toLowerCase()}`, destructive: s === "declined" || s === "ineligible", onPress: () => move(s) })) : []),
  ];

  function assistanceMenu(a: CaseAssistance) {
    const actions: SheetAction[] = [];
    if (a.can_decide) {
      actions.push({ label: "Approve", onPress: () => tap(`/welfare/assistance/${a.id}/decide/`, { approve: true }, "Approved.") });
      actions.push({ label: "Decline", destructive: true, onPress: () => setForm({
        title: "Decline the help", submitLabel: "Decline", destructive: true,
        fields: [{ name: "reason", label: "Why is it declined?", required: true, multiline: true }],
        run: (v) => post(`/welfare/assistance/${a.id}/decide/`, { approve: false, reason: v.reason }, "Declined."),
      }) });
    }
    if (a.can_review) actions.push({ label: "Review the emergency decision", onPress: () => setForm({
      title: "Review the emergency decision", submitLabel: "Record review",
      fields: [{ name: "note", label: "Was it justified?", required: true, multiline: true }],
      run: (v) => post(`/welfare/assistance/${a.id}/review/`, { note: v.note }, "Review recorded."),
    }) });
    if (a.kind !== "financial" && ASSIST_NEXT[a.status] && (a.can_manage || (a.is_beneficiary && a.status === "delivered"))) {
      actions.push({ label: a.status === "delivered" ? "Confirm it arrived" : `Mark ${ASSIST_NEXT[a.status]}`,
        onPress: () => tap(`/welfare/assistance/${a.id}/advance/`, {}, "Updated.") });
    }
    if (a.can_manage && ["requested", "approved", "prepared", "dispatched"].includes(a.status)) actions.push({ label: "Cancel", destructive: true, onPress: () => setForm({
      title: "Cancel the help", submitLabel: "Cancel help", destructive: true,
      fields: [{ name: "reason", label: "Why cancel it?", required: true, multiline: true }],
      run: (v) => post(`/welfare/assistance/${a.id}/cancel/`, { reason: v.reason }, "Cancelled."),
    }) });
    if (actions.length) setMenu({ title: a.description, actions });
  }

  return (
    <Screen name={c.summary || c.category} back pin={nav}>
      <Title size={23}>{c.summary || c.category}</Title>
      <View style={{ flexDirection: "row", gap: 12, marginTop: 8, flexWrap: "wrap", alignItems: "center" }}>
        <StatusDot label={labelFor(c.status)} tone={statusTone(c.status)} />
        <StatusDot label={labelFor(c.urgency)} tone={c.urgency === "emergency" || c.urgency === "urgent" ? "danger" : "neutral"} />
        {c.confidential ? <StatusDot label="Confidential" tone="warning" /> : null}
      </View>
      <Meta style={{ marginTop: 6 }}>{[c.reference, c.category].join(" · ")}</Meta>
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}

      <SectionHead title="The case" />
      <Facts
        items={[
          ["For", c.beneficiary || null],
          ["Raised by", c.reported_by ? nameOf(c.reported_by) : null],
          ["Looked after by", c.owner ? nameOf(c.owner) : "Not assigned yet"],
          ["What's happening", c.details || null],
          ["Needed now", c.immediate_needs || null],
          ["Asked for", c.requested_assistance || null],
          ["Outcome", c.outcome || null],
        ]}
      />
      {c.my_access !== "full" ? <Meta style={{ marginTop: 8 }}>You see what the case team has shared with you.</Meta> : null}

      {c.can_decide ? (
        <Card style={{ padding: 16, marginTop: 14, gap: 10 }}>
          <Body>This case is waiting for your decision.</Body>
          <PrimaryButton label="Approve the case" onPress={() => tap(`/welfare/cases/${caseId}/status/`, { status: "approved" }, "Approved.")} />
          <SecondaryButton danger label="Decline" onPress={() => move("declined")} />
        </Card>
      ) : null}
      {caseActions.length ? (
        <View style={{ marginTop: 12 }}>
          <SecondaryButton label="Case actions" onPress={() => setMenu({ title: "Case actions", actions: caseActions })} />
        </View>
      ) : null}

      {assistance.length ? (
        <>
          <SectionHead title="Help" aside={assistance.length} />
          <Rows>
            {assistance.map((a) => (
              <Row key={a.id} icon={HandHeart} title={a.description}
                meta={[labelFor(a.kind), a.amount ? formatMoney(a.amount, a.currency) : null, a.decision_reason || null].filter(Boolean).join(" · ")}
                status={{ label: labelFor(a.status), tone: statusTone(a.status) }}
                onPress={() => assistanceMenu(a)} />
            ))}
          </Rows>
        </>
      ) : null}

      {notes.length ? (
        <>
          <SectionHead title="Notes" aside={notes.length} />
          <Card>
            {notes.map((n, k) => (
              <View key={n.id} style={{ padding: 16, gap: 4, borderBottomWidth: k < notes.length - 1 ? 1 : 0, borderBottomColor: colors.border }}>
                <View style={{ flexDirection: "row", gap: 8, flexWrap: "wrap" }}>
                  <Text style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 14 }}>{nameOf(n.author)}</Text>
                  <Meta>{formatDateTime(n.at)}</Meta>
                </View>
                <Body>{n.text}</Body>
              </View>
            ))}
          </Card>
        </>
      ) : null}

      <SectionHead title="What's happened so far" />
      {moves.length ? (
        <Card>
          {moves.map((e, k) => (
            <View key={`${e.at}-${k}`} style={{ padding: 14, gap: 2, borderBottomWidth: k < moves.length - 1 ? 1 : 0, borderBottomColor: colors.border }}>
              <Body style={{ fontSize: 14 }}>{`${labelFor(e.to)}${e.reason ? `: ${e.reason}` : ""}`}</Body>
              <Meta>{[e.actor ? nameOf(e.actor) : null, formatDateTime(e.at)].filter(Boolean).join(" · ")}</Meta>
            </View>
          ))}
        </Card>
      ) : (
        <Empty>Nothing yet. The welfare team will review it.</Empty>
      )}
      {/* Documents on this record; hidden when not allowed. */}
      <RecordDocuments recordType="WelfareCase" recordId={id} />
      <ActionSheet open={Boolean(menu)} title={menu?.title || ""} actions={menu?.actions || []} onClose={() => setMenu(null)} />
      <ChoiceSheet open={Boolean(form)} title={form?.title || ""} intro={form?.intro} fields={form?.fields || []} submitLabel={form?.submitLabel || ""}
        destructive={form?.destructive} onSubmit={(v) => form?.run(v) ?? Promise.resolve()} onClose={() => setForm(null)} />
    </Screen>
  );
}
