"use client";

/**
 * D14 proceedings: decisions (proposals and votes), meetings, elections and succession.
 * Votes are final and the dialogs say so. Results that do not appoint or remove anyone say that too.
 */
import { getUsername } from "@/lib/session";
import { useState } from "react";
import { askConfirm, askForm, askText } from "@/components/ui/ask";
import { list, text, flag, type FieldSpec } from "@/components/ui/FormDialog";
import { Button } from "@/components/ui/Button";
import { NewButton } from "@/components/ui/NewButton";
import { ActionMenu, type MenuAction } from "@/components/ui/ActionMenu";
import { DetailHeader, DetailSection, Facts } from "@/components/ui/Detail";
import { ListDetail } from "@/components/ui/ListDetail";
import { RecordList } from "@/components/ui/RecordList";
import { Status } from "@/components/ui/Status";
import { formatDate, formatDateTime, labelFor } from "@/lib/format";
import {
  ATTENDANCE, DECISION_RULES, INCAPACITY_KINDS, govPost, localStamp, toIso, toLocalStamp,
  type Dispute, type Election, type Incapacity, type Lite, type Meeting, type OfficeLite, type Plan, type Proposal, type Result, type Runner,
} from "./shared";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { Part, Split } from "@/components/ui/Split";

type Common = { openId: string | null; setOpenId: (id: string | null) => void; run: Runner };

const OPEN_STATES = ["draft", "consultation", "deferred"];

/* ================================================================ Decisions */

export function DecisionsSection({
  proposals, bodies, openId, setOpenId, run, onNotice, onError,
}: Common & { proposals: Proposal[]; bodies: Lite[]; onNotice: (n: string) => void; onError: (e: string) => void }) {
  const open = proposals.find((p) => p.id === openId) || null;
  const act = (x: Proposal, body: object, done?: string) => run(() => govPost(`/proposals/${x.id}/`, body), done);

  function newProposal() {
    void askForm({
      title: "Bring a proposal",
      submitLabel: "Draft proposal",
      fields: [
        { name: "body_id", label: "Deciding body", type: "select", required: true, options: bodies.map((b) => ({ value: b.id, label: b.name })) },
        { name: "title", label: "Title", type: "text", required: true },
        { name: "purpose", label: "Purpose", type: "textarea", required: true, help: "Why this is being proposed." },
        { name: "proposed_action", label: "What exactly should be decided", type: "textarea", required: true },
      ],
      onSubmit: (v) =>
        run(() => govPost("/proposals/", { body_id: text(v, "body_id"), title: text(v, "title"), purpose: text(v, "purpose"), proposed_action: text(v, "proposed_action") }), "Proposal drafted."),
    });
  }

  function vote(x: Proposal) {
    const asWho = [
      ...(x.can_vote ? [{ value: "", label: "Myself" }] : []),
      ...x.proxy_for.map((p) => ({ value: p.person_id, label: `As proxy for ${p.person}` })),
    ];
    const fields: FieldSpec[] = [
      {
        name: "choice", label: "Your vote", type: "select", required: true,
        options: [{ value: "for", label: "For" }, { value: "against", label: "Against" }, { value: "abstain", label: "Abstain" }],
      },
    ];
    if (x.proxy_for.length) {
      fields.push({ name: "principal", label: "Cast for", type: "select", required: !x.can_vote, defaultValue: asWho[0]?.value, options: asWho.filter((o) => o.value), placeholder: x.can_vote ? "Myself" : undefined });
    }
    void askForm({
      title: `Vote on ${x.reference}`,
      intro: x.proxy_for.length
        ? "Votes are final. A proxy vote is that person's one vote, not a second vote of yours."
        : "Votes are final and cannot be changed.",
      submitLabel: "Cast vote",
      fields,
      onSubmit: (v) => {
        const principal = text(v, "principal");
        return act(x, { action: "vote", choice: text(v, "choice"), ...(principal ? { principal_id: principal } : {}) }, "Vote recorded.");
      },
    });
  }

  function openVoting(x: Proposal) {
    void askForm({
      title: `Open voting on ${x.reference}`,
      intro: "The rules, including any weights and proxies, are fixed when voting opens. Quorum counts people.",
      submitLabel: "Open voting",
      fields: [
        { name: "method", label: "Decision rule", type: "select", required: true, defaultValue: "simple_majority", options: DECISION_RULES },
        { name: "quorum_percent", label: "Quorum (% of voting members)", type: "number", min: 0, max: 100, required: true, defaultValue: "50" },
        { name: "closes_at", label: "Voting closes", type: "datetime", required: true, defaultValue: localStamp(7) },
        { name: "secret_ballot", label: "Secret ballot", type: "checkbox" },
        { name: "weighted", label: "Weighted votes", type: "checkbox", help: "Uses the weights saved for this proposal." },
      ],
      onSubmit: (v) =>
        act(x, {
          action: "open",
          method: text(v, "method"),
          quorum_percent: Number(text(v, "quorum_percent")),
          closes_at: toIso(text(v, "closes_at")),
          secret_ballot: flag(v, "secret_ballot"),
          weighted: flag(v, "weighted"),
        }, "Voting is open."),
    });
  }

  function setWeights(x: Proposal) {
    void askForm({
      title: `Vote weights for ${x.reference}`,
      intro: "Weights apply only if you open a weighted vote. Leave a weight blank for none.",
      submitLabel: "Save weights",
      fields: x.voters.map((voter) => ({ name: voter.person_id, label: voter.person, type: "number" as const, min: 0, step: 0.5, defaultValue: voter.weight ? String(voter.weight) : "" })),
      onSubmit: (v) =>
        run(
          () =>
            govPost(`/proposals/${x.id}/weights/`, {
              weights: x.voters.filter((voter) => Number(text(v, voter.person_id)) > 0).map((voter) => ({ person_id: voter.person_id, weight: Number(text(v, voter.person_id)) })),
            }),
          "Weights saved. They apply only if you open a weighted vote.",
        ),
    });
  }

  function appointProxy(x: Proposal) {
    void askForm({
      title: "Appoint a proxy",
      intro: "Your proxy casts your one vote on this proposal. It confers no other permission.",
      submitLabel: "Appoint proxy",
      fields: [
        { name: "proxy", label: "Proxy", type: "select", required: true, options: x.voters.map((voter) => ({ value: voter.person_id, label: voter.person })) },
        { name: "starts_at", label: "From", type: "datetime", required: true, defaultValue: localStamp(0, -60_000) },
        { name: "ends_at", label: "Until", type: "datetime", required: true, defaultValue: localStamp(14) },
      ],
      onSubmit: (v) =>
        run(
          () => govPost(`/proposals/${x.id}/proxies/`, { proxy_person_id: text(v, "proxy"), starts_at: toIso(text(v, "starts_at")), ends_at: toIso(text(v, "ends_at")) }),
          "Proxy appointed. It confers no other permission.",
        ),
    });
  }

  function reasonThen(title: string, label: string, then: (reason: string) => Promise<unknown>) {
    void askForm({
      title,
      submitLabel: title,
      fields: [{ name: "reason", label, type: "textarea", required: true }],
      onSubmit: (v) => then(text(v, "reason")),
    });
  }

  function checkBallot(x: Proposal) {
    void askText("Your receipt", { title: "Check my ballot" }).then((receipt) => {
      const value = receipt?.trim();
      if (!value) return;
      govPost<{ counted: boolean; choice?: string }>(`/proposals/${x.id}/`, { action: "verify", receipt: value })
        .then((r) => onNotice(r.counted ? `Counted: ${r.choice}.` : "Not found. Check the receipt."))
        .catch((e: Error) => onError(e.message));
    });
  }

  function assignResolution(x: Proposal) {
    if (!x.resolution) return;
    const resolution = x.resolution;
    void askForm({
      title: `Carry out ${resolution.reference}`,
      intro: "A task is created for the person you choose.",
      submitLabel: "Assign and create task",
      fields: [{ name: "who", label: "Who carries it out", type: "person", valueKey: "username", required: true }],
      onSubmit: (v) => run(() => govPost(`/resolutions/${resolution.id}/`, { responsible: text(v, "who"), create_task: true }), "Task created for them."),
    });
  }

  function primaryFor(x: Proposal) {
    if (x.can_vote || x.proxy_for.length) return <Button type="button" onClick={() => vote(x)}>Vote</Button>;
    if (x.can_run && OPEN_STATES.includes(x.status)) return <Button type="button" onClick={() => openVoting(x)}>Open voting</Button>;
    return null;
  }

  function menuFor(x: Proposal): MenuAction[] {
    const canPrimaryVote = x.can_vote || x.proxy_for.length > 0;
    return [
      { label: "Open voting", hidden: !(x.can_run && OPEN_STATES.includes(x.status)) || !canPrimaryVote, onSelect: () => openVoting(x) },
      { label: "Send for comments", hidden: !(x.is_proposer && x.status === "draft"), onSelect: () => void act(x, { action: "consult" }, "Sent for comments.") },
      { label: "Set vote weights", hidden: !(x.can_run && OPEN_STATES.includes(x.status)), onSelect: () => setWeights(x) },
      { label: "Appoint a proxy", hidden: !x.can_appoint_proxy, onSelect: () => appointProxy(x) },
      {
        label: "Declare an interest",
        hidden: !["draft", "consultation"].includes(x.status),
        onSelect: () => reasonThen("Declare an interest", "What is your interest in this?", (nature) => act(x, { action: "declare", nature, recused: true }, "Interest declared. You will step aside from the vote.")),
      },
      { label: "Check my ballot", hidden: !(x.secret_ballot && x.i_voted), onSelect: () => checkBallot(x) },
      { label: "Assign and create task", hidden: !(x.resolution && x.can_run && !x.resolution.task_id), onSelect: () => assignResolution(x) },
      {
        label: "Dispute this decision",
        hidden: !x.can_dispute,
        onSelect: () =>
          reasonThen("Dispute this decision", "What is in dispute? This is not a finding about anyone.", (reason) =>
            run(() => govPost("/disputes/", { proposal_id: x.id, reason }), "Dispute opened. Upholding it will not reverse the decision."),
          ),
      },
      {
        label: "Defer",
        hidden: !(x.can_run && ["consultation", "voting"].includes(x.status)),
        onSelect: () => reasonThen("Defer", "Why defer it?", (reason) => act(x, { action: "defer", reason }, "Deferred.")),
      },
      {
        label: "Withdraw",
        destructive: true,
        hidden: !(x.is_proposer && OPEN_STATES.includes(x.status)),
        onSelect: () => reasonThen("Withdraw", "Why withdraw it?", (reason) => act(x, { action: "withdraw", reason }, "Withdrawn.")),
      },
    ];
  }

  return (
    <section aria-label="Decisions">
      <div className="section-card-head">
        <h2>Decisions</h2>
        <NewButton onClick={newProposal}>Bring a proposal</NewButton>
      </div>
      <p className="muted small measure">
        Only voting members of the deciding body vote. The rules, including any weights and proxies, are fixed when voting opens. Quorum counts
        people. A decision here isn&apos;t by itself a legal act.
      </p>
      <ListDetail
        crumbLevel={2}
        open={Boolean(open)}
        onBack={() => setOpenId(null)}
        crumb={open?.title}
        placeholder="Choose a proposal to see its votes and what you can do."
        list={
          <RecordList
            label="Proposals"
            selectedId={openId}
            onOpen={setOpenId}
            empty="No proposals yet."
            items={proposals.map((x) => ({
              id: x.id,
              title: x.title,
              facts: [x.reference, x.body.name, x.proposer_name ? `by ${x.proposer_name}` : null,
                x.status === "voting" ? `${x.votes_cast} of ${x.electorate_size} voted` : null],
              status: x.status,
              statusLabel: x.status_label,
              flag: x.outcome_disputed ? { label: "Disputed", tone: "danger" as const } : x.can_vote && !x.i_voted ? { label: "Your vote", tone: "warning" as const } : null,
            }))}
          />
        }
        detail={
          open ? (
            <>
              <DetailHeader
                title={open.title}
                subtitle={`${open.reference} · ${open.body.name} · proposed by ${open.proposer_name || open.proposer}`}
                status={open.status}
                statusLabel={open.status_label}
                primary={primaryFor(open)}
                menu={<ActionMenu actions={menuFor(open)} />}
              />
              {open.outcome_disputed ? <p><Status tone="danger">Disputed, not settled</Status></p> : null}
              <Split label="Proposal">
                <Part label="Proposal">
                  <Facts
                    items={[
                      ["Purpose", open.purpose],
                      ["Proposed action", open.proposed_action],
                      ["Decision rule", open.status === "voting" ? `${open.method_label}, quorum ${open.quorum_percent}%` : null],
                      ["Voting closes", open.status === "voting" && open.closes_at ? formatDateTime(open.closes_at) : null],
                      ["Ballot", open.secret_ballot ? "Secret" : null],
                      ["Your vote", open.i_voted ? (open.my_choice ? labelFor(open.my_choice) : "Cast (secret)") : null],
                      ["Your proxy", open.my_proxy ? `${open.my_proxy.person}, until ${formatDateTime(open.my_proxy.ends_at)}` : null],
                    ]}
                  />
                </Part>
                {(open.result && "eligible" in open.result) || open.voters.some((v) => v.weight) || open.votes?.length ? <Part label="Votes">
                  {open.result && "eligible" in open.result ? (
                    <DetailSection title="Tally">
                      <Tally result={open.result as Result} />
                    </DetailSection>
                  ) : null}
                  {open.voters.some((v) => v.weight) ? (
                    <DetailSection title="Weights">
                      <p className="muted">{open.voters.filter((v) => v.weight).map((v) => `${v.person} × ${v.weight}`).join(", ")}</p>
                    </DetailSection>
                  ) : null}
                  {open.votes?.length ? (
                    <DetailSection title="Votes">
                      <ul className="plain-list">
                        {open.votes.map((v, i) => (
                          <li key={i}>
                            <span>{v.person}{v.proxy ? " (proxy)" : ""}</span>
                            <span>{labelFor(v.choice)}</span>
                          </li>
                        ))}
                      </ul>
                    </DetailSection>
                  ) : null}
                </Part> : null}
                {open.conflicts.length ? (
                  <Part label="Declared interests">
                    <DetailSection title="Declared interests">
                      <ul className="plain-list">
                        {open.conflicts.map((c, i) => (
                          <li key={i}>
                            <span>{c.person}{c.recused ? " (stepped aside)" : ""}</span>
                            <span className="muted small">{c.nature}</span>
                          </li>
                        ))}
                      </ul>
                    </DetailSection>
                  </Part>
                ) : null}
                {open.resolution ? (
                  <Part label="Resolution">
                    <DetailSection title="Resolution">
                      <Facts
                        items={[
                          ["Reference", open.resolution.reference],
                          ["Effective", formatDate(open.resolution.effective_on)],
                          ["Responsible", open.resolution.responsible ?? "Not named yet"],
                          ["Implementation", labelFor(open.resolution.implementation)],
                        ]}
                      />
                    </DetailSection>
                  </Part>
                ) : null}
                {open.disputes.length ? <Part label="Disputes" count={open.disputes.length}>
                  <Disputes rows={open.disputes} run={run} />
                </Part> : null}
              </Split>
            </>
          ) : null
        }
      />
    </section>
  );
}

function Tally({ result }: { result: Result }) {
  const quorum = result.quorum_met ? "Met" : `Not met (needed ${result.quorum_needed})`;
  return (
    <Facts
      items={[
        [result.weighted ? "For (weighted)" : "For", String(result.for)],
        [result.weighted ? "Against (weighted)" : "Against", String(result.against)],
        ["Abstained", String(result.abstain)],
        [result.weighted ? "People voting" : "Didn't vote", result.weighted ? `${result.participating} of ${result.eligible}` : `${result.did_not_vote} of ${result.eligible}`],
        ["Quorum (counts people)", quorum],
        ["Tied", result.tied ? "Yes" : null],
      ]}
    />
  );
}

function Disputes({ rows, run }: { rows: Dispute[]; run: Runner }) {
  if (!rows.length) return null;
  return (
    <DetailSection title="Disputes">
      <ul className="plain-list">
        {rows.map((d) => (
          <li key={d.id}>
            <span className="stack tight">
              <span>
                <Status tone={d.status === "upheld" ? "danger" : d.status === "dismissed" ? "neutral" : "warning"}>{d.status_label}</Status> {d.reason}
              </span>
              {d.review_reason ? <span className="muted small">{d.review_reason}</span> : null}
              {d.note ? <span className="muted small">{d.note}</span> : null}
            </span>
            {d.can_review && d.status === "open" ? (
              <Button type="button" size="small" variant="secondary" onClick={() => void run(() => govPost(`/disputes/${d.id}/`, { action: "under_review" }), "Under review.")}>
                Take under review
              </Button>
            ) : null}
            {d.can_review && d.status === "under_review" ? (
              <span className="cluster">
                <Button
                  type="button"
                  size="small"
                  variant="secondary"
                  onClick={() =>
                    void askConfirm("Uphold this dispute? The result is flagged and not treated as settled. Nobody is appointed or removed.", {
                      title: "Uphold dispute",
                      confirmLabel: "Uphold",
                    }).then((ok) => {
                      if (ok) void run(() => govPost(`/disputes/${d.id}/`, { action: "uphold" }), "Upheld. The result is flagged and is not treated as settled. Nobody was appointed or removed.");
                    })
                  }
                >
                  Uphold
                </Button>
                <Button
                  type="button"
                  size="small"
                  variant="destructive"
                  onClick={() =>
                    void askForm({
                      title: "Dismiss dispute",
                      submitLabel: "Dismiss",
                      destructive: true,
                      fields: [{ name: "reason", label: "Why dismiss this dispute?", type: "textarea", required: true }],
                      onSubmit: (v) => run(() => govPost(`/disputes/${d.id}/`, { action: "dismiss", reason: text(v, "reason") }), "Dismissed."),
                    })
                  }
                >
                  Dismiss
                </Button>
              </span>
            ) : null}
          </li>
        ))}
      </ul>
    </DetailSection>
  );
}

/* ================================================================ Meetings */

export function MeetingsSection({ meetings, bodies, openId, setOpenId, run }: Common & { meetings: Meeting[]; bodies: Lite[] }) {
  const open = meetings.find((m) => m.id === openId) || null;

  function schedule() {
    void askForm({
      title: "Schedule a meeting",
      submitLabel: "Schedule",
      fields: [
        // The console may call a meeting of the whole family; it is sent as "family".
        { name: "body_id", label: "Of", type: "select", required: true, options: [{ value: "family", label: "Whole family" }, ...bodies.map((b) => ({ value: b.id, label: b.name }))] },
        { name: "title", label: "Meeting title", type: "text", required: true },
        { name: "starts_at", label: "Starts", type: "datetime", required: true, defaultValue: localStamp(7) },
        { name: "location", label: "Place", type: "text" },
        { name: "agenda", label: "Agenda", type: "textarea", help: "One item per line." },
      ],
      onSubmit: (v) =>
        run(
          () =>
            govPost("/meetings/", {
              body_id: text(v, "body_id"),
              title: text(v, "title"),
              starts_at: toIso(text(v, "starts_at")),
              location: text(v, "location"),
              agenda: text(v, "agenda").split(/\r?\n/).map((a) => a.trim()).filter(Boolean),
            }),
          "Meeting scheduled. Those invited were told.",
        ),
    });
  }

  return (
    <section aria-label="Meetings">
      <div className="section-card-head">
        <h2>Meetings</h2>
        <NewButton onClick={schedule}>Schedule a meeting</NewButton>
      </div>
      <ListDetail
        crumbLevel={2}
        open={Boolean(open)}
        onBack={() => setOpenId(null)}
        crumb={open?.title}
        placeholder="Choose a meeting to see its agenda, attendance and minutes."
        list={
          <RecordList
            label="Meetings"
            selectedId={openId}
            onOpen={setOpenId}
            empty="No meetings yet."
            items={meetings.map((m) => ({
              id: m.id,
              title: m.title,
              facts: [m.body.name, formatDateTime(m.starts_at)],
              status: m.status,
              flag: m.confidential ? { label: "Confidential", tone: "info" as const } : null,
            }))}
          />
        }
        detail={open ? <MeetingDetail key={open.id} m={open} run={run} /> : null}
      />
    </section>
  );
}

function MeetingDetail({ m, run }: { m: Meeting; run: Runner }) {
  const [minutes, setMinutes] = useState(m.minutes);
  const attendance = (pid: string) => m.attendance.find((a) => a.person_id === pid)?.status ?? "";
  const editable = m.can_run && m.status !== "cancelled";

  // Add, reorder or remove agenda items: one per line. Nobody is told about an agenda change.
  function editAgenda() {
    void askForm({
      title: "Change the agenda",
      submitLabel: "Save the agenda",
      fields: [{ name: "agenda", label: "Agenda", type: "textarea", help: "One item per line. Move a line to move the item; delete it to remove it.", defaultValue: m.agenda.join("\n") }],
      onSubmit: (v) => run(() => govPost(`/meetings/${m.id}/`, { action: "agenda", agenda: text(v, "agenda").split(/\r?\n/).map((a) => a.trim()).filter(Boolean) }), "Agenda saved."),
    });
  }

  // A new time or place tells everyone invited.
  function reschedule() {
    void askForm({
      title: "Change the time or place",
      submitLabel: "Save and tell them",
      fields: [
        { name: "starts_at", label: "Starts", type: "datetime", required: true, defaultValue: toLocalStamp(m.starts_at) },
        { name: "location", label: "Place", type: "text", defaultValue: m.location },
      ],
      onSubmit: (v) => run(() => govPost(`/meetings/${m.id}/`, { action: "update", starts_at: toIso(text(v, "starts_at")), location: text(v, "location") }), "Saved. Those invited were told."),
    });
  }
  return (
    <>
      <DetailHeader
        title={m.title}
        subtitle={`${m.body.name} · ${formatDateTime(m.starts_at)}${m.location ? ` · ${m.location}` : ""}`}
        status={m.status}
      />
      <Facts
        items={[
          ["Quorum", m.whole_family ? null : `${m.quorum.voting_present} of ${m.quorum.voting_members} voting members present, ${m.quorum.needed} needed`],
          ["Quorate", m.whole_family ? null : m.quorum.quorate ? "Yes" : "No"],
          ["Confidential", m.confidential ? "Yes" : null],
        ]}
      />
      <Split label="Meeting">
        <Part label="Agenda">
          <DetailSection
            title="Agenda"
            action={m.can_edit ? <span className="cluster"><Button type="button" variant="secondary" onClick={editAgenda}>Change the agenda</Button><Button type="button" variant="secondary" onClick={reschedule}>Change time or place</Button></span> : null}
            isEmpty={!m.agenda.length}
            empty="No agenda items."
          >
            <ol className="agenda">
              {m.agenda.map((item, i) => <li key={i}>{item}</li>)}
            </ol>
          </DetailSection>
        </Part>
        {editable ? (
          <Part label="Attendance">
            <DetailSection title="Attendance" isEmpty={!m.members.length} empty="Nobody is recorded as invited.">
              <ul className="plain-list">
                {m.members.map((p) => (
                  <li key={p.person_id}>
                    <span>
                      {p.person} <span className="muted small">{labelFor(p.role)}</span>
                    </span>
                    <SearchSelect
                      aria-label={`Attendance of ${p.person}`}
                      value={attendance(p.person_id)}
                      onChange={(e) => void run(() => govPost(`/meetings/${m.id}/`, { action: "attendance", entries: [{ person_id: p.person_id, status: e.target.value }] }))}
                    >
                      <option value="">Not recorded</option>
                      {attendance(p.person_id) === "coming" ? <option value="coming" disabled>Said they&apos;re coming</option> : null}
                      {ATTENDANCE.map((a) => <option key={a.value} value={a.value}>{a.label}</option>)}
                    </SearchSelect>
                  </li>
                ))}
              </ul>
            </DetailSection>
          </Part>
        ) : null}
        <Part label="Minutes">
          <DetailSection
            title="Minutes"
            action={m.minutes ? <Status tone={m.minutes_status === "approved" ? "success" : "warning"}>{labelFor(m.minutes_status)}{m.minutes_approved_by ? `, by ${m.minutes_approved_by}` : ""}</Status> : null}
            isEmpty={!editable && !m.minutes}
            empty="No minutes yet."
          >
            {editable ? (
              <div className="stack tight">
                <label className="ui-field">
                  <span className="sr-only">Minutes of {m.title}</span>
                  <textarea
                    aria-label={`Minutes of ${m.title}`}
                    rows={6}
                    value={minutes}
                    onChange={(e) => setMinutes(e.target.value)}
                    placeholder="Decisions, objections, abstentions, actions"
                  />
                </label>
                <span className="cluster">
                  <Button type="button" variant="secondary" onClick={() => void run(() => govPost(`/meetings/${m.id}/`, { action: "minutes", text: minutes }), "Minutes saved as a draft.")}>
                    Save minutes
                  </Button>
                  {/* Someone other than the writer approves them. */}
                  {m.minutes_status === "draft" && m.minutes_history?.[0]?.by !== getUsername() ? (
                    <Button type="button" onClick={() => void run(() => govPost(`/meetings/${m.id}/`, { action: "approve_minutes" }), "Minutes approved.")}>
                      Approve minutes
                    </Button>
                  ) : null}
                </span>
              </div>
            ) : (
              <p className="prose">{m.minutes}</p>
            )}
            {m.minutes_history.length > 1 ? (
              <p className="muted small">History: {m.minutes_history.map((h) => `${h.note} by ${h.by}`).join("; ")}</p>
            ) : null}
          </DetailSection>
        </Part>
      </Split>
    </>
  );
}

/* ================================================================ Elections */

export function ElectionsSection({
  elections, bodies, offices, admin, openId, setOpenId, run,
}: Common & { elections: Election[]; bodies: Lite[]; offices: OfficeLite[]; admin: boolean }) {
  const open = elections.find((e) => e.id === openId) || null;
  const act = (x: Election, body: object, done?: string) => run(() => govPost(`/elections/${x.id}/`, body), done);

  function callElection() {
    void askForm({
      title: "Call an election",
      submitLabel: "Call election",
      fields: [
        { name: "office_id", label: "Office", type: "select", required: true, options: offices.map((o) => ({ value: o.id, label: o.title })) },
        { name: "electorate_body_id", label: "Who votes", type: "select", required: true, options: bodies.map((b) => ({ value: b.id, label: b.name })), help: "The members of this body vote." },
        {
          name: "method", label: "How votes are counted", type: "select", required: true, defaultValue: "plurality",
          options: [{ value: "plurality", label: "Plurality" }, { value: "ranked", label: "Ranked (instant runoff)" }],
        },
      ],
      onSubmit: (v) =>
        run(() => govPost("/elections/", { office_id: text(v, "office_id"), electorate_body_id: text(v, "electorate_body_id"), method: text(v, "method") }), "Election called. Nominations are open."),
    });
  }

  function votePlurality(x: Election) {
    const standing = x.candidates.filter((c) => c.accepted);
    void askForm({
      title: `Vote for ${x.office.title}`,
      intro: "Votes are final and cannot be changed.",
      submitLabel: "Cast vote",
      fields: [{ name: "candidate", label: "Candidate", type: "select", required: true, options: standing.map((c) => ({ value: c.id, label: c.person })) }],
      onSubmit: (v) => act(x, { action: "vote", candidate_id: text(v, "candidate") }, "Vote recorded."),
    });
  }

  function respond(x: Election, accept: boolean) {
    if (!accept) {
      void askConfirm(`Decline the nomination for ${x.office.title}?`, { title: "Decline nomination", confirmLabel: "Decline", destructive: true }).then((ok) => {
        if (ok) void act(x, { action: "respond", accept: false }, "You declined the nomination.");
      });
      return;
    }
    void askForm({
      title: `Stand for ${x.office.title}`,
      submitLabel: "Accept nomination",
      fields: [{ name: "statement", label: "A short statement", type: "textarea", help: "Optional. Voters see it beside your name." }],
      onSubmit: (v) => act(x, { action: "respond", accept: true, statement: text(v, "statement") }, "You're standing."),
    });
  }

  function nominate(x: Election) {
    void askForm({
      title: `Nominate for ${x.office.title}`,
      intro: "They must accept before they stand.",
      submitLabel: "Nominate",
      fields: [{ name: "person_id", label: "Person", type: "person", valueKey: "person_id", required: true }],
      onSubmit: (v) => act(x, { action: "nominate", person_id: text(v, "person_id") }, "Nominated. They must accept."),
    });
  }

  function primaryFor(x: Election) {
    if (x.can_vote && x.method !== "ranked") return <Button type="button" onClick={() => votePlurality(x)}>Vote</Button>;
    if (x.is_admin && x.status === "closed" && !x.result.tie && x.free_seats !== 0) {
      return (
        <Button
          type="button"
          onClick={() =>
            void askConfirm(`Certify the result and appoint the winner to ${x.office.title}?`, { title: "Certify and appoint", confirmLabel: "Certify and appoint" }).then((ok) => {
              if (ok) void act(x, { action: "certify" }, "Certified. The winner is appointed.");
            })
          }
        >
          Certify and appoint
        </Button>
      );
    }
    if (x.status === "nominations") return <Button type="button" variant="secondary" onClick={() => nominate(x)}>Nominate someone</Button>;
    return null;
  }

  function menuFor(x: Election): MenuAction[] {
    return [
      {
        label: "Open voting for a week",
        hidden: !(x.is_admin && x.status === "nominations" && x.candidates.some((c) => c.accepted)),
        onSelect: () => void act(x, { action: "open", closes_at: new Date(Date.now() + 7 * 86_400_000).toISOString() }, "Voting open for a week."),
      },
      {
        label: "Dispute this election",
        hidden: !x.can_dispute,
        onSelect: () =>
          void askForm({
            title: "Dispute this election",
            submitLabel: "Open dispute",
            fields: [{ name: "reason", label: "What is in dispute? This is not a finding about anyone.", type: "textarea", required: true }],
            onSubmit: (v) => run(() => govPost("/disputes/", { election_id: x.id, reason: text(v, "reason") }), "Dispute opened. The winner is left as certified."),
          }),
      },
    ];
  }

  return (
    <section aria-label="Elections">
      <div className="section-card-head">
        <h2>Elections</h2>
        {admin ? <NewButton onClick={callElection}>Call an election</NewButton> : null}
      </div>
      <p className="muted small measure">Ranked ballots are counted by instant runoff. A tie is not broken here, and nobody is appointed until the result is certified.</p>
      <ListDetail
        crumbLevel={2}
        open={Boolean(open)}
        onBack={() => setOpenId(null)}
        crumb={open?.office.title}
        placeholder="Choose an election to see the candidates."
        list={
          <RecordList
            label="Elections"
            selectedId={openId}
            onOpen={setOpenId}
            empty="No elections."
            items={elections.map((x) => ({
              id: x.id,
              title: x.office.title,
              facts: [x.method === "ranked" ? "Ranked" : "Plurality", `Voters: ${x.electorate_body}`, x.status === "voting" ? `${x.votes_cast} of ${x.eligible} voted` : null],
              status: x.status,
              flag: x.outcome_disputed ? { label: "Disputed", tone: "danger" as const } : x.can_vote && !x.i_voted ? { label: "Your vote", tone: "warning" as const } : null,
            }))}
          />
        }
        detail={
          open ? (
            <>
              <DetailHeader
                title={open.office.title}
                subtitle={`${open.method === "ranked" ? "Ranked" : "Plurality"} · voters: ${open.electorate_body}${open.secret_ballot ? " · secret ballot" : ""}`}
                status={open.status}
                primary={primaryFor(open)}
                menu={<ActionMenu actions={menuFor(open)} />}
              />
              {open.outcome_disputed ? <p><Status tone="danger">Disputed, not settled</Status></p> : null}
              <Facts
                items={[
                  ["Voted", open.status === "voting" ? `${open.votes_cast} of ${open.eligible}` : null],
                  ["Closes", open.closes_at ? formatDateTime(open.closes_at) : null],
                  ["You voted", open.i_voted ? "Yes" : null],
                ]}
              />
              <Split label="Election">
                <Part label="Candidates" count={open.candidates.length}>
                  <DetailSection title="Candidates" isEmpty={!open.candidates.length} empty="No one has been nominated yet.">
                    <ul className="plain-list">
                      {open.candidates.map((c) => (
                        <li key={c.id}>
                          <span className="stack tight">
                            <span>
                              {c.person}{" "}
                              {c.accepted === null ? <Status tone="warning">Hasn&apos;t answered</Status> : c.accepted ? <Status tone="success">Standing</Status> : <Status>Declined</Status>}
                            </span>
                            {c.statement ? <span className="muted small">“{c.statement}”</span> : null}
                          </span>
                          {c.is_me && c.accepted === null ? (
                            <span className="cluster">
                              <Button type="button" size="small" onClick={() => respond(open, true)}>Accept</Button>
                              <Button type="button" size="small" variant="secondary" onClick={() => respond(open, false)}>Decline</Button>
                            </span>
                          ) : null}
                        </li>
                      ))}
                    </ul>
                  </DetailSection>
                </Part>
                {open.can_vote && open.method === "ranked" ? (
                  <Part label="Your ballot">
                    <DetailSection title="Your ballot">
                      <RankedBallot election={open} onCast={(ranking) => void act(open, { action: "vote", ranking }, "Ranking cast.")} />
                    </DetailSection>
                  </Part>
                ) : null}
                {open.result.counts ? (
                  <Part label="Result">
                    <DetailSection title="Result">
                      <ul className="plain-list">
                        {open.result.counts.map((c) => (
                          <li key={c.candidate}>
                            <span>{c.candidate}{open.result.winners?.includes(c.candidate) ? " (elected)" : ""}</span>
                            <span>{c.votes}</span>
                          </li>
                        ))}
                      </ul>
                      {typeof open.result.exhausted === "number" ? <p className="muted small">Exhausted ballots: {open.result.exhausted}</p> : null}
                      {open.result.tie ? <p><Status tone="warning">Tied</Status> Not decided here, and nobody is appointed.</p> : null}
                    </DetailSection>
                  </Part>
                ) : null}
                {open.disputes.length ? <Part label="Disputes" count={open.disputes.length}>
                  <Disputes rows={open.disputes} run={run} />
                </Part> : null}
              </Split>
            </>
          ) : null
        }
      />
    </section>
  );
}

function RankedBallot({ election, onCast }: { election: Election; onCast: (ranking: string[]) => void }) {
  const standing = election.candidates.filter((c) => c.accepted);
  const [order, setOrder] = useState<string[]>([]);
  const name = (id: string) => standing.find((c) => c.id === id)?.person ?? "Candidate";
  function move(index: number, dir: -1 | 1) {
    const next = order.slice();
    const target = index + dir;
    if (target < 0 || target >= next.length) return;
    [next[index], next[target]] = [next[target], next[index]];
    setOrder(next);
  }
  return (
    <div className="stack tight">
      <p className="muted small">Rank the candidates you consent to, first preference first.</p>
      {order.length ? (
        <ol className="plain-list ranked">
          {order.map((id, index) => (
            <li key={id}>
              <span>{index + 1}. {name(id)}</span>
              <span className="cluster">
                <Button type="button" size="small" variant="quiet" aria-label={`Move ${name(id)} up`} disabled={index === 0} onClick={() => move(index, -1)}>Up</Button>
                <Button type="button" size="small" variant="quiet" aria-label={`Move ${name(id)} down`} disabled={index === order.length - 1} onClick={() => move(index, 1)}>Down</Button>
                <Button type="button" size="small" variant="quiet" onClick={() => setOrder(order.filter((item) => item !== id))}>Remove</Button>
              </span>
            </li>
          ))}
        </ol>
      ) : null}
      <span className="cluster">
        {standing.filter((c) => !order.includes(c.id)).map((c) => (
          <Button key={c.id} type="button" size="small" variant="secondary" onClick={() => setOrder([...order, c.id])}>Add {c.person}</Button>
        ))}
      </span>
      <span>
        <Button
          type="button"
          disabled={order.length === 0}
          onClick={() => {
            void askConfirm("Cast this ranking? Votes are final.", { title: "Cast ranking", confirmLabel: "Cast ranking" }).then((ok) => {
              if (ok) onCast(order);
            });
          }}
        >
          Cast ranking
        </Button>
      </span>
    </div>
  );
}

/* ================================================================ Succession */

export function SuccessionSection({
  plans, notes, offices, admin, openId, setOpenId, run,
}: Common & { plans: Plan[]; notes: Incapacity[]; offices: OfficeLite[]; admin: boolean }) {
  const open = plans.find((p) => p.id === openId) || null;

  function draftPlan() {
    void askForm({
      title: "Draft a succession plan",
      intro: "A plan names who might follow in an office. It appoints nobody.",
      submitLabel: "Draft plan",
      fields: [
        { name: "office_id", label: "Office", type: "select", required: true, options: offices.map((o) => ({ value: o.id, label: o.title })) },
        { name: "basis", label: "Recorded basis", type: "text", required: true, help: "Why these people, in this order. This does not appoint anyone." },
        { name: "successors", label: "Successors, in order", type: "people", valueKey: "person_id", help: "The first person you add is first in line." },
      ],
      onSubmit: (v) => run(() => govPost("/succession-plans/", { office_id: text(v, "office_id"), basis: text(v, "basis"), successors: list(v, "successors") }), "Plan drafted. It appoints nobody."),
    });
  }

  function recordIncapacity() {
    void askForm({
      title: "Record an incapacity note",
      intro: "This records what the family was told. It is not a medical determination and it removes nobody.",
      submitLabel: "Record note",
      fields: [
        { name: "office_id", label: "Office", type: "select", required: true, options: offices.map((o) => ({ value: o.id, label: o.title })) },
        { name: "person_id", label: "Person the note is about", type: "person", valueKey: "person_id", required: true },
        { name: "noted_on", label: "Date", type: "date", required: true },
        { name: "kind", label: "Kind", type: "select", required: true, defaultValue: "temporary_absence", options: INCAPACITY_KINDS },
        { name: "note", label: "What was recorded, and who should read it", type: "textarea", required: true },
      ],
      onSubmit: (v) =>
        run(
          () => govPost("/incapacity-notes/", { office_id: text(v, "office_id"), person_id: text(v, "person_id"), noted_on: text(v, "noted_on"), kind: text(v, "kind"), note: text(v, "note") }),
          "Note recorded. Nobody was removed.",
        ),
    });
  }

  return (
    <section aria-label="Succession">
      <div className="section-card-head">
        <h2>Succession</h2>
        {admin ? (
          <span className="cluster">
            <Button type="button" variant="secondary" onClick={recordIncapacity}>Record an incapacity note</Button>
            <NewButton onClick={draftPlan}>Draft a plan</NewButton>
          </span>
        ) : null}
      </div>
      <p className="muted small measure">
        Activating a plan does not appoint anyone, and it is not by itself a legal act. A vacancy still needs the ordinary appointment.
      </p>
      <ListDetail
        crumbLevel={2}
        open={Boolean(open)}
        onBack={() => setOpenId(null)}
        crumb={open?.office.title}
        placeholder="Choose a plan to see who is named."
        list={
          <RecordList
            label="Succession plans"
            selectedId={openId}
            onOpen={setOpenId}
            empty="No succession plans."
            items={plans.map((p) => ({
              id: p.id,
              title: p.office.title,
              facts: [p.successors.length ? `${p.successors.length} named` : "No successors yet"],
              status: p.status,
              statusLabel: p.status_label,
            }))}
          />
        }
        detail={
          open ? (
            <>
              <DetailHeader
                title={`Succession for ${open.office.title}`}
                status={open.status}
                statusLabel={open.status_label}
                primary={
                  admin && open.status === "draft" ? (
                    <Button type="button" onClick={() => void run(() => govPost(`/succession-plans/${open.id}/`, { action: "activate" }), "Plan activated. Nobody was appointed.")}>Activate</Button>
                  ) : admin && open.status === "active" ? (
                    <Button type="button" variant="secondary" onClick={() => void run(() => govPost(`/succession-plans/${open.id}/`, { action: "supersede" }), "Plan superseded. Nobody was removed.")}>Supersede</Button>
                  ) : null
                }
              />
              <Facts items={[["Basis", open.basis]]} />
              <DetailSection title="Successors, in order" isEmpty={!open.successors.length} empty="No successors yet.">
                <ol className="agenda">
                  {open.successors.map((s) => <li key={s.person_id}>{s.person}</li>)}
                </ol>
              </DetailSection>
              {open.text ? (
                <DetailSection title="Plan">
                  <p className="prose">{open.text}</p>
                </DetailSection>
              ) : null}
              {open.note ? <p className="muted small">{open.note}</p> : null}
            </>
          ) : null
        }
      />

      <div className="section-card incapacity">
        <h3>Incapacity notes</h3>
        {notes.length ? (
          <ul className="plain-list">
            {notes.map((row) => (
              <li key={row.id}>
                <span className="stack tight">
                  <span><strong>{row.person}</strong> <span className="muted small">{row.office.title} · {row.kind_label}</span></span>
                  <span className="prose">{row.note}</span>
                </span>
                <span className="muted small">{formatDate(row.noted_on)} · recorded by {row.recorded_by}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="empty-line">No incapacity notes.</p>
        )}
      </div>
    </section>
  );
}
