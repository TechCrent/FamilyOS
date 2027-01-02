import { useEffect, useState } from "react";
import { View } from "react-native";
import * as DocumentPicker from "expo-document-picker";
import { HeartPulse } from "lucide-react-native";
import { ActionSheet, ErrorNote, Meta, PrimaryButton, Row, Rows, SecondaryButton, SectionHead, Sheet, StatusDot, Facts, useToast } from "@/design/ui";
import { ChosenFile, type PreviewFile } from "@/design/FilePreview";
import { ReasonSheet } from "@/design/forms";
import { apiUpload, errorText } from "@/lib/api";
import { appendFile } from "@/lib/formFile";
import { formatDate, formatDateTime, type StatusTone } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

/**
 * Recording that someone has died or is incapacitated.
 * Never one person's word: a second person confirms it, or the family votes.
 * The person themselves can correct a mistake at once.
 */

export type LifeReport = {
  id: string;
  kind: "deceased" | "incapacitated" | "alive" | "recovered";
  kind_label: string;
  status: string;
  status_label: string;
  person_id: string;
  person: string;
  details: string;
  occurred_on: string | null;
  created_at: string;
  confirmed_at: string | null;
  reported_by: string;
  vote: { approvals: number; rejections: number; not_voted: number } | null;
  can_confirm: boolean;
  can_call_vote: boolean;
  can_withdraw: boolean;
  /** Set when the person who reported a death is the only other adult: they confirm it alone after a wait, with proof. */
  sole_adult?: boolean;
  /** Nobody else is left to confirm it, but there was when it was reported: the 72 hours start with a new report. */
  report_again?: boolean;
  confirm_alone_after?: string;
  proof_attached?: boolean;
  can_confirm_alone?: boolean;
  /** The console still has to accept the proof, or said what is wrong with it. */
  proof_needs_check?: boolean;
  proof_waits?: boolean;
  proof_refusal?: string;
};

const TONE: Record<string, StatusTone> = { pending: "warning", vote: "info", confirmed: "neutral", rejected: "neutral", withdrawn: "neutral" };

function proofState(r: LifeReport): string {
  if (!r.proof_attached) return "Attach proof, and wait for the 72 hours to pass.";
  if (r.proof_refusal) return `The proof was not accepted: ${r.proof_refusal}`;
  if (r.proof_waits) return "The proof is attached. Waiting for the console to accept it.";
  if (new Date(r.confirm_alone_after || 0).getTime() > Date.now()) return "The proof is attached. Waiting for the 72 hours to pass.";
  return "Their account has been used since you reported this, so you can't confirm it alone.";
}

export function LifeStatusPanel({ personId, name, isMe, isDeceased, onChanged }: { personId: string; name: string; isMe: boolean; isDeceased: boolean; onChanged: () => void }) {
  const { call, session } = useSession();
  const toast = useToast();
  const list = useApi<LifeReport[]>(`/families/life-status/?person=${personId}`);
  const [choosing, setChoosing] = useState(false);
  const [kind, setKind] = useState<LifeReport["kind"] | null>(null);
  const [open, setOpen] = useState<LifeReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [proof, setProof] = useState<PreviewFile | null>(null);
  const openId = open?.id;
  useEffect(() => setProof(null), [openId]);

  async function chooseProof() {
    const res = await DocumentPicker.getDocumentAsync({ copyToCacheDirectory: true, multiple: false });
    if (res.canceled || !res.assets?.length) return;
    const a = res.assets[0];
    setProof({ uri: a.uri, name: a.name, mimeType: a.mimeType, size: a.size });
  }

  async function addProof(row: LifeReport) {
    if (!proof) return;
    setBusy(true);
    setError(null);
    try {
      const form = new FormData();
      await appendFile(form, "file", { uri: proof.uri, name: proof.name, type: proof.mimeType || "application/octet-stream" });
      await apiUpload(`/families/life-status/${row.id}/proof/`, form, session?.token, session?.familyGroupId);
      toast("Proof attached");
      await list.refresh();
      setOpen(null);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const reports = list.data || [];
  const confirmed = reports.filter((r) => r.status === "confirmed" && (r.kind === "incapacitated" || r.kind === "recovered"));
  const incapacitated = confirmed.length > 0 && confirmed[0].kind === "incapacitated";
  const live = reports.filter((r) => r.status === "pending" || r.status === "vote");

  async function post(path: string, body: unknown, done: string) {
    setBusy(true);
    setError(null);
    try {
      await call(path, { method: "POST", body: JSON.stringify(body) });
      toast(done);
      await list.refresh();
      onChanged();
      return true;
    } catch (err) {
      setError(errorText(err));
      return false;
    } finally {
      setBusy(false);
    }
  }

  const canReport = !isMe && !isDeceased && !live.length;
  const wronglyDead = isMe && live.some((r) => r.kind === "deceased");
  if (!live.length && !canReport && !(isMe && incapacitated)) return null;

  return (
    <View>
      <SectionHead title="Life status" />
      {error ? <ErrorNote message={error} /> : null}
      {live.length ? (
        <Rows>
          {live.map((r) => (
            <Row
              key={r.id}
              icon={HeartPulse}
              title={`${r.person} ${r.kind_label.toLowerCase()}`}
              meta={`Reported by ${r.reported_by} · ${formatDate(r.created_at)}`}
              status={{ label: r.status_label, tone: TONE[r.status] || "neutral" }}
              onPress={() => setOpen(r)}
            />
          ))}
        </Rows>
      ) : null}
      {canReport ? <SecondaryButton label={`Report that ${name} has died or is incapacitated`} onPress={() => setChoosing(true)} /> : null}
      {wronglyDead ? (
        <PrimaryButton label="I'm alive" busy={busy} onPress={() => void post("/families/life-status/", { person_id: personId, kind: "alive", details: "" }, "The report was stopped.")} />
      ) : null}
      {isMe && incapacitated ? (
        <PrimaryButton label="I'm well again" busy={busy} onPress={() => void post("/families/life-status/", { person_id: personId, kind: "recovered", details: "" }, "Recorded. Thank you.")} />
      ) : null}
      <Meta>Nothing is recorded on one person's word. A second family member has to confirm it, or the family votes.</Meta>

      <ActionSheet
        open={choosing}
        title={`Report about ${name}`}
        onClose={() => setChoosing(false)}
        actions={[
          { label: "Has died", destructive: true, onPress: () => { setChoosing(false); setKind("deceased"); } },
          { label: "Is incapacitated", hint: "Can't take part in family decisions for now.", onPress: () => { setChoosing(false); setKind("incapacitated"); } },
        ]}
      />
      <ReasonSheet
        open={kind !== null}
        title={kind === "deceased" ? `${name} has died` : `${name} is incapacitated`}
        intro="The family is asked to confirm. It takes effect once a second person confirms it, or a family vote passes."
        prompt="What happened, and how do you know?"
        submitLabel="Report"
        destructive={kind === "deceased"}
        onClose={() => setKind(null)}
        onSubmit={async (details) => {
          if (kind && (await post("/families/life-status/", { person_id: personId, kind, details }, "Reported. The family has been asked to confirm."))) setKind(null);
        }}
      />
      <Sheet open={open !== null} title="Report" onClose={() => setOpen(null)}>
        {open ? (
          <View style={{ gap: 14 }}>
            {error ? <ErrorNote message={error} /> : null}
            <StatusDot label={open.status_label} tone={TONE[open.status] || "neutral"} />
            <Facts
              items={[
                ["About", open.person],
                ["Report", open.kind_label],
                ["Reported by", open.reported_by],
                ["When", formatDateTime(open.created_at)],
                ["Date", open.occurred_on ? formatDate(open.occurred_on) : null],
                ["Details", open.details],
                ["Family vote", open.vote ? `${open.vote.approvals} for, ${open.vote.rejections} against, ${open.vote.not_voted} yet to vote` : null],
              ]}
            />
            {open.can_confirm ? (
              <PrimaryButton label="I confirm this is true" busy={busy} onPress={() => void post(`/families/life-status/${open.id}/confirm/`, {}, "Confirmed.").then((ok) => ok && setOpen(null))} />
            ) : null}
            {open.report_again ? <Meta>Nobody else is left to confirm this. Withdraw it and report it again, to confirm it yourself after 72 hours.</Meta> : null}
            {open.sole_adult ? (
              <>
                <Meta>
                  {`You are the only other adult, so nobody else can confirm this. You can confirm it yourself from ${formatDateTime(open.confirm_alone_after || open.created_at)}, ${open.proof_needs_check ? "once the console has accepted your proof" : "with proof attached"}, such as a death certificate.`}
                </Meta>
                {proof ? (
                  <>
                    <ChosenFile file={proof} onRemove={() => setProof(null)} />
                    <PrimaryButton label="Attach this file" busy={busy} onPress={() => void addProof(open)} />
                  </>
                ) : <SecondaryButton label={open.proof_attached ? "Replace the proof" : "Attach proof"} onPress={() => void chooseProof()} />}
                {open.can_confirm_alone ? (
                  <PrimaryButton label="I confirm this is true" busy={busy} onPress={() => void post(`/families/life-status/${open.id}/confirm/`, {}, "Confirmed.").then((ok) => ok && setOpen(null))} />
                ) : <Meta>{proofState(open)}</Meta>}
              </>
            ) : null}
            {open.can_call_vote ? (
              <SecondaryButton label="Not sure: ask the family to vote" onPress={() => void post(`/families/life-status/${open.id}/vote/`, {}, "Vote called.").then((ok) => ok && setOpen(null))} />
            ) : null}
            {open.can_withdraw ? (
              <SecondaryButton label="Withdraw my report" danger onPress={() => void post(`/families/life-status/${open.id}/withdraw/`, {}, "Withdrawn.").then((ok) => ok && setOpen(null))} />
            ) : null}
            {open.status === "vote" ? <Meta>The vote is in Approvals for everyone who can take part.</Meta> : null}
          </View>
        ) : null}
      </Sheet>
    </View>
  );
}
