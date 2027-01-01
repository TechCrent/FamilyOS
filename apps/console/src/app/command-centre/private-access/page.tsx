"use client";

import { useCallback, useEffect, useState } from "react";
import { askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { DetailHeader, DetailSection, Facts } from "@/components/ui/Detail";
import { text } from "@/components/ui/FormDialog";
import { ListDetail, useOpenRecord } from "@/components/ui/ListDetail";
import { LoadState } from "@/components/ui/LoadState";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { RecordList } from "@/components/ui/RecordList";
import { api, apiPost, errorMessage } from "@/lib/useApi";
import { formatDateTime } from "@/lib/format";
import { Part, Split } from "@/components/ui/Split";

type Request = {
  id: string;
  resource_type: string;
  resource_id: string;
  department: string;
  reason: string;
  kind: "consent" | "vote";
  status: string;
  access_level: "view" | "edit";
  is_emergency: boolean;
  objection: string;
  deadline_at: string | null;
  decided_at: string | null;
  subject: string;
  requester: string;
  expires_at: string | null;
  can_answer: boolean;
  can_object: boolean;
  can_revoke: boolean;
  can_vote: boolean;
  /** The member refused and said why; shown to voters too. */
  refusal_reason?: string;
  /** How many records the member chose to share ("Share some"); null when they shared all asked for. */
  shared_count?: number | null;
  shared_all?: boolean;
  /** A vote may be opened: after a refusal, a missed deadline, or when the member can't answer. */
  can_open_vote?: boolean;
  created_at: string;
};

type Activity = {
  id: string;
  action: string;
  summary: string;
  after: Record<string, unknown>;
  created_at: string;
};

const RESOURCE_TYPES = [
  { value: "Task", label: "Task" },
  { value: "Event", label: "Event" },
  { value: "Calendar", label: "Calendar" },
  { value: "Conversation", label: "Message or conversation" },
  { value: "Document", label: "Document" },
  { value: "WelfareCase", label: "Welfare case" },
  { value: "Enrolment", label: "Education record" },
  { value: "FinancialEntity", label: "Personal finance" },
  { value: "Property", label: "Private property" },
  { value: "ContactRecord", label: "Private contacts" },
];

const labelOf = (type: string) => RESOURCE_TYPES.find((t) => t.value === type)?.label || type;

function timestamp(value: string | null) {
  return value ? formatDateTime(value) : null;
}

export default function PrivateAccessPage() {
  const [rows, setRows] = useState<Request[] | null>(null);
  const [activity, setActivity] = useState<Activity[]>([]);
  const [openId, setOpenId] = useOpenRecord();
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setRows(await api<Request[]>("/authz/private-access/"));
  }, []);

  useEffect(() => {
    void Promise.resolve()
      .then(load)
      .catch((failure) => setError(errorMessage(failure, "Could not load private access requests")));
  }, [load]);

  useEffect(() => {
    if (!openId) {
      setActivity([]);
      return;
    }
    let live = true;
    api<Activity[]>(`/authz/private-access/${openId}/activity/`)
      .then((items) => live && setActivity(items))
      .catch((failure) => live && setError(errorMessage(failure)));
    return () => {
      live = false;
    };
  }, [openId]);

  function ask() {
    void askForm({
      title: "Ask for private access",
      intro: "You ask for one area of the member's private records and say what you need. The member chooses which of their records to share, shares them all, or refuses. If they refuse or don't answer in time, you can put it to a family vote.",
      submitLabel: "Send request",
      fields: [
        {
          name: "subject_person_id",
          label: "Member",
          type: "person",
          valueKey: "person_id",
          required: true,
        },
        {
          name: "resource_type",
          label: "Private area",
          type: "select",
          options: RESOURCE_TYPES,
          required: true,
          defaultValue: "Task",
        },
        {
          name: "reason",
          label: "What do you need, and why",
          type: "textarea",
          required: true,
          help: "Be specific, e.g. \"The beach house land title, for the boundary dispute\". The member sees this when choosing what to share.",
        },
        { name: "is_emergency", label: "Emergency involving the member", type: "checkbox" },
      ],
      onSubmit: async (values) => {
        await apiPost("/authz/private-access/", {
          subject_person_id: text(values, "subject_person_id"),
          resource_type: text(values, "resource_type"),
          reason: text(values, "reason"),
          // Private records are only ever shared to view.
          access_level: "view",
          is_emergency: values.is_emergency === true,
        });
        setNotice("Private access request sent.");
        await load();
      },
    });
  }

  async function action(path: string, body: unknown, done: string) {
    if (!openId) return;
    setError(null);
    setNotice(null);
    try {
      await apiPost(`/authz/private-access/${openId}/${path}/`, body);
      setNotice(done);
      await load();
    } catch (failure) {
      setError(errorMessage(failure));
    }
  }

  const selected = openId && rows?.find((row) => row.id === openId) ? rows.find((row) => row.id === openId) : null;

  return (
    <div>
      <PageHeader
        title="Private access"
        intro="Ask the member for access to a private record or area. Every use is recorded and shown to them."
        note="The Vault is never included. If the member refuses or doesn't answer in time, the request can go to a family vote."
        action={<Button onClick={ask}>Ask for access</Button>}
      />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {notice ? <Notice onDismiss={() => setNotice(null)}>{notice}</Notice> : null}
      {!rows && !error ? <LoadState label="Loading private access requests" /> : null}
      {rows ? (
        <ListDetail
          open={Boolean(openId)}
          onBack={() => setOpenId(null)}
          crumb={rows.find((row) => row.id === openId)?.subject}
          placeholder="Choose a request to read its history and actions."
          list={
            <RecordList
              label="Private access requests"
              selectedId={openId}
              onOpen={setOpenId}
              empty="No private access requests yet."
              items={rows.map((row) => ({
                id: row.id,
                title: `${labelOf(row.resource_type)} · ${row.subject}`,
                facts: [row.reason, row.shared_count ? `${row.shared_count} ${row.shared_count === 1 ? "record" : "records"} shared` : null],
                status: row.status,
                flag: row.is_emergency ? { label: "Emergency", tone: "warning" } : null,
              }))}
            />
          }
          detail={
            selected ? (
              <article aria-label="Private access request">
                <DetailHeader
                  title={`${selected.resource_type} access`}
                  subtitle={`Requested by ${selected.requester} for ${selected.subject}`}
                  status={selected.status}
                  primary={
                    selected.can_open_vote ? (
                      <Button onClick={() => action("open-vote", {}, "Family vote opened.")}>
                        Put it to a family vote
                      </Button>
                    ) : null
                  }
                />
                <Split label="Request">
                  <Part label="Request">
                    <Facts
                      items={[
                        ["What you asked for", selected.reason],
                        ["Access", "View only"],
                        ["Method", selected.kind === "vote" ? "Family vote" : "Member consent"],
                        ["What was shared", selected.status === "approved" ? (selected.shared_count && !selected.shared_all ? `${selected.shared_count} ${selected.shared_count === 1 ? "record" : "records"} the member chose` : selected.kind === "vote" ? "Their records in this area (family vote)" : "All their records in this area") : null],
                        ["Member's reason for refusing", selected.refusal_reason || null],
                        ["Expires", timestamp(selected.expires_at)],
                        [selected.kind === "vote" ? "Vote ends" : "Member answers by", selected.status === "pending" || selected.status === "vote" ? timestamp(selected.deadline_at) : null],
                        ["Objection", selected.objection],
                      ]}
                    />
                  </Part>
                  <Part label="Activity">
                    <DetailSection
                      title="Activity"
                      isEmpty={activity.length === 0}
                      empty="No activity recorded yet."
                    >
                      <ul className="activity-list">
                        {activity.map((item) => (
                          <li key={item.id}>
                            {/* Plain wording only, no event codes. */}
                            {item.summary.replace(/^Private (access|record) ([a-z_]+): /, (_m, kind: string, verb: string) => `${kind === "record" ? "Record" : "Request"} ${verb.replace(/_/g, " ")} · `)}
                          </li>
                        ))}
                      </ul>
                    </DetailSection>
                  </Part>
                </Split>
              </article>
            ) : null
          }
        />
      ) : null}
    </div>
  );
}
