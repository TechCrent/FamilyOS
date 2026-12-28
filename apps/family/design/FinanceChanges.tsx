import { useCallback, useEffect, useState } from "react";
import { View } from "react-native";
import { Body, Card, ErrorNote, Meta, PrimaryButton, SecondaryButton, SectionHead, Sheet, StatusDot, useToast } from "./ui";
import { ChoiceSheet, type ChoiceField } from "./ChoiceSheet";
import { ReasonSheet } from "./forms";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";

export type TargetType = "account" | "book" | "investment" | "budget" | "plan";

export type FinanceChange = {
  target_id: string;
  id: string;
  kind: string;
  kind_label: string;
  target_label: string;
  name: string;
  reason: string;
  status: string;
  status_label: string;
  waiting_for: string[];
  note: string;
  days_left: number | null;
  impact: string | null;
  you: { asked: boolean; approve: boolean; withdraw: boolean; restore: boolean };
};

type Preview = {
  name: string;
  notice?: string | null;
  private_book: boolean;
  approvers: { id: string; name: string }[];
  console_approves: boolean;
  blockers?: string[];
  impact?: string;
};

const TONE: Record<string, "warning" | "success" | "danger" | "neutral"> = { waiting: "warning", done: "success", failed: "danger", rejected: "danger" };

/** Ask to delete something. The server says what would go and who has to approve. */
export function ChangeAsk({ open, targetType, targetId, name, onClose, onDone }: {
  open: boolean; targetType: TargetType; targetId: string; name: string; onClose: () => void; onDone: () => void;
}) {
  const { call } = useSession();
  const toast = useToast();
  const [p, setP] = useState<Preview | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setP(null);
    setProblem(null);
    call<Preview>(`/finance/changes/preview/?kind=delete&target_type=${targetType}&target_id=${targetId}`)
      .then(setP)
      .catch((err) => setProblem(errorText(err)));
  }, [open, targetType, targetId, call]);

  if (!open) return null;
  if (problem || !p) {
    return <Sheet open title="Delete" onClose={onClose}><Body>{problem || "One moment."}</Body></Sheet>;
  }
  if (p.blockers?.length) {
    return (
      <Sheet open title={`Not yet: ${name}`} onClose={onClose}>
        <Body>Settle these first.</Body>
        {p.blockers.map((b) => <Body key={b} tone="secondary">{b}</Body>)}
        <SecondaryButton label="Close" onPress={onClose} />
      </Sheet>
    );
  }
  const who = [p.console_approves ? "the console" : null, p.approvers.length === 1 ? p.approvers[0].name : null].filter(Boolean).join(" and ");
  const fields: ChoiceField[] = [];
  if (p.approvers.length > 1) {
    fields.push({ name: "approver", label: "Who else approves?", required: true, kind: "choice", options: p.approvers.map((a) => ({ id: a.id, label: a.name })) });
  }
  fields.push({ name: "reason", label: "Why?", required: true });
  const intro = [p.impact, who ? `Needs ${who}.` : null,
    p.notice].filter(Boolean).join(" ");
  return (
    <ChoiceSheet open title={`Delete ${name}?`} intro={intro} fields={fields}
      submitLabel="Ask to delete" destructive onClose={onClose}
      onSubmit={async (v) => {
        await call("/finance/changes/", { method: "POST", body: JSON.stringify({
          kind: "delete", target_type: targetType, target_id: targetId, reason: v.reason,
          approver_id: v.approver || p.approvers[0]?.id || undefined }) });
        toast("Asked. You'll be told when it's answered.");
        onDone();
      }} />
  );
}

/** Requests waiting or just answered, or (deleted) what can still be restored. `book` limits it to one book, `only` to one record. */
export function ChangeList({ book, only, deleted, onChanged }: { book?: string; only?: string; deleted?: boolean; onChanged?: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const [rows, setRows] = useState<FinanceChange[]>([]);
  const [problem, setProblem] = useState<string | null>(null);
  const [ask, setAsk] = useState<{ id: string; action: "withdraw" | "restore" } | null>(null);
  const load = useCallback(async () => {
    try {
      const found = await call<FinanceChange[]>(`/finance/changes/?scope=${deleted ? "deleted" : "open"}${book ? `&book=${book}` : ""}`);
      setRows(only ? found.filter((r) => r.target_id === only) : found);
      setProblem(null);
    } catch (err) {
      setProblem(errorText(err));
    }
  }, [call, book, only, deleted]);
  useEffect(() => { void load(); }, [load]);
  if (!rows.length) return problem ? <ErrorNote message={problem} onRetry={() => void load()} /> : null;
  const target = rows.find((r) => r.id === ask?.id);
  return (
    <>
      <SectionHead title={deleted ? "Recently deleted" : "Requests to delete"} aside={rows.length} />
      <Card>
        {rows.map((r) => (
          <View key={r.id} style={{ padding: 16, gap: 6 }}>
            <Body>{`${r.kind_label} ${r.target_label.toLowerCase()}: ${r.name}`}</Body>
            <StatusDot label={deleted && r.days_left != null ? `${r.status_label}, ${r.days_left} days to restore` : r.status_label} tone={TONE[r.status] || "neutral"} />
            {r.impact ? <Meta>{r.impact}</Meta> : null}
            {r.reason ? <Meta>{`Why: ${r.reason}`}</Meta> : null}
            {r.you.withdraw ? <SecondaryButton label="Withdraw" onPress={() => setAsk({ id: r.id, action: "withdraw" })} /> : null}
            {r.you.restore ? <PrimaryButton label="Restore" onPress={() => setAsk({ id: r.id, action: "restore" })} /> : null}
          </View>
        ))}
      </Card>
      <ReasonSheet open={Boolean(ask && target)} title={ask?.action === "restore" ? "Bring it back?" : "Withdraw the request?"} intro={target?.name}
        prompt="Note (optional)" required={false} submitLabel={ask?.action === "restore" ? "Restore" : "Withdraw"} destructive={ask?.action === "withdraw"}
        onClose={() => setAsk(null)}
        onSubmit={async () => {
          if (!ask) return;
          try {
            await call(`/finance/changes/${ask.id}/${ask.action}/`, { method: "POST", body: "{}" });
            toast(ask.action === "restore" ? "Restored" : "Withdrawn");
          } catch (err) {
            toast(errorText(err));
          }
          setAsk(null);
          await load();
          onChanged?.();
        }} />
    </>
  );
}

/** On the approval page: what is being asked, in words. */
export function ChangeSummary({ change }: { change: FinanceChange }) {
  return (
    <Card style={{ marginTop: 12 }}>
      <View style={{ padding: 16, gap: 6 }}>
        <Body>{`${change.kind_label} ${change.target_label.toLowerCase()}: ${change.name}`}</Body>
        {change.impact ? <Meta>{change.impact}</Meta> : null}
        {change.reason ? <Meta>{`Why: ${change.reason}`}</Meta> : null}
        <Meta>{change.waiting_for.length ? `Waiting for ${change.waiting_for.join(" and ")}` : change.status_label}</Meta>
      </View>
    </Card>
  );
}
