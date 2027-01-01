"use client";

/**
 * D16 Education (Stage 1): your own education record, what you share with
 * the family, and what others have shared with you.
 */
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { RecordDocuments } from "@/components/RecordDocuments";
import { DetailHeader } from "@/components/ui/Detail";
import { ListDetail } from "@/components/ui/ListDetail";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { RecordList } from "@/components/ui/RecordList";
import { SectionNav } from "@/components/ui/SectionNav";
import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { askForm } from "@/components/ui/ask";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { Status } from "@/components/ui/Status";
import { formatDate, labelFor, statusTone } from "@/lib/format";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { FamilyLearning, PersonRecords, Verification } from "./stage2";
import { Part, Split } from "@/components/ui/Split";

type Enrolment = {
  id: string;
  institution: { id: string; name: string };
  programme_name: string;
  status: string;
  level: string;
  starts_on: string | null;
  completed_on: string | null;
  award: string;
  verification: string;
  notes?: string;
};
type Profile = {
  person_id: string;
  name: string;
  visible_sections: string[];
  full: boolean;
  can_edit: boolean;
  current_status?: string;
  family_visible_sections?: string[];
  enrolments: Enrolment[];
};
type Person = { person_id: string; name: string; sections: string[]; full: boolean };

const NEXT: Record<string, string[]> = {
  planned: ["application_preparing", "application_submitted", "enrolled", "withdrawn"],
  application_preparing: ["application_submitted", "withdrawn"],
  application_submitted: ["awaiting_admission", "admitted", "withdrawn"],
  awaiting_admission: ["admitted", "withdrawn"],
  admitted: ["enrolled", "deferred", "withdrawn"],
  enrolled: ["active", "deferred", "withdrawn"],
  active: ["deferred", "suspended", "withdrawn", "completed", "terminated"],
  deferred: ["enrolled", "active", "withdrawn"],
  suspended: ["active", "withdrawn", "terminated"],
  completed: ["graduated"],
};
const label = (s: string) => labelFor(s);

function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}
function call<T>(path: string, method = "GET", body?: unknown) {
  return apiFetch<T>(`/education${path}`, { method, ...ctx(), body: body === undefined ? undefined : JSON.stringify(body) });
}

export default function EducationPage() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const requested = params.get("section");
  const [people, setPeople] = useState<Person[]>([]);
  const [other, setOther] = useState<Profile | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [p, ppl] = await Promise.all([call<Profile>("/profiles/me/"), call<Person[]>("/people/")]);
      setPeople(ppl.filter((x) => x.person_id !== p.person_id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load");
    }
  }, []);

  useEffect(() => {
    if (getToken()) void Promise.resolve().then(load);
  }, [load]);





  const tabs = [
    // The console has no education of its own: it sees what
    // each person shows the family, and anything shared with it.
    { id: "shared", label: "People" },
    { id: "family", label: "Family learning" },
  ];
  const tab = tabs.some((t) => t.id === requested) ? (requested as string) : "shared";

  return (
    <div>
      <PageHeader
        title="Education"
        intro="Schools, courses, qualifications and goals for each person, and the family's programmes and opportunities."
        note="You see what each person shows the whole family, and anything they share with you. Everything else stays private unless they grant you read-only access. Self-reported, documented and verified records are always shown as such."
      />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      <SectionNav crumb={1} label="Education sections" sections={tabs} value={tab} onChange={(id) => router.replace(id === "shared" ? pathname : `${pathname}?section=${id}`, { scroll: false })} />

      {tab === "shared" ? (
        <ListDetail
          crumbLevel={2}
          open={Boolean(other)}
          onBack={() => setOther(null)}
          crumb={other?.name}
          placeholder="Choose someone to see what they share with you."
          list={
            <RecordList
              label="Shared with me"
              selectedId={other?.person_id}
              onOpen={(id) => void call<Profile>(`/profiles/${id}/`).then(setOther).catch((e: Error) => setError(e.message))}
              empty="Nobody has shared their education with you."
              items={people.map((p) => ({ id: p.person_id, title: p.name, facts: [p.full ? "Full record (you represent them)" : p.sections.map(label).join(", ")] }))}
            />
          }
          detail={other ? (
            <article className="property-module">
              <DetailHeader title={other.name} subtitle={other.current_status ? `Currently ${label(other.current_status).toLowerCase()}` : undefined} />
              <Split label="Education">
                <Part label="Schools and programmes">
                  <EnrolmentList enrolments={other.enrolments} editable={other.can_edit} send={(id, body) => call(`/enrolments/${id}/status/`, "POST", body)}
                    after={() => call<Profile>(`/profiles/${other.person_id}/`).then(setOther).catch((e: Error) => setError(e.message))} onError={setError} />
                </Part>
                <Part label="Records">
                  <PersonRecords key={other.person_id} personId={other.person_id} title={`${other.name}'s records`} />
                </Part>
              </Split>
            </article>
          ) : null}
        />
      ) : null}

      {tab === "family" ? <div className="property-module"><FamilyLearning /></div> : null}
    </div>
  );
}


/** A dialog that writes, then calls after(); errors stay in the dialog. */
function writeDialog(title: string, submitLabel: string, fields: FieldSpec[], send: (v: FormValues) => Promise<unknown>, after: () => unknown, destructive = false) {
  void askForm({
    title, submitLabel, fields, destructive,
    onSubmit: async (v) => {
      await send(v);
      void after();
    },
  });
}

function EnrolmentList({
  enrolments,
  editable,
  send,
  after,
  onError,
}: {
  enrolments: Enrolment[];
  editable: boolean;
  send: (id: string, body: object) => Promise<unknown>;
  after: () => unknown;
  onError: (message: string) => void;
}) {
  const [docsOpen, setDocsOpen] = useState<string | null>(null);
  if (enrolments.length === 0) return <p className="empty-line">No education records yet.</p>;
  function move(e: Enrolment, s: string) {
    if (["withdrawn", "terminated", "suspended"].includes(s)) {
      writeDialog(`Mark ${label(s).toLowerCase()}`, "Save", [{ name: "reason", label: "Reason", type: "textarea", required: true }],
        (v) => send(e.id, { status: s, reason: text(v, "reason") }), after, true);
    } else if (["completed", "admitted", "enrolled"].includes(s)) {
      writeDialog(`Mark ${label(s).toLowerCase()}`, "Save", [{ name: "on", label: "Date", type: "date", required: true, defaultValue: new Date().toISOString().slice(0, 10) }],
        (v) => send(e.id, { status: s, on: text(v, "on") }), after);
    } else {
      void send(e.id, { status: s }).then(after).catch((err: Error) => onError(err.message));
    }
  }
  return (
    <ul className="plain-list">
      {enrolments.map((e) => (
        <li key={e.id} className="edu-enrolment">
          <span>
            <strong>{e.programme_name}</strong> <span className="muted small">{e.institution.name}</span>
            <span className="muted small block">
              {[e.level || null, e.starts_on ? `From ${formatDate(e.starts_on)}` : null, e.completed_on ? `Completed ${formatDate(e.completed_on)}` : null, e.award || null].filter(Boolean).join(" · ")}
            </span>
          </span>
          <span className="cluster">
            <Verification value={e.verification} />
            <Status tone={statusTone(e.status)}>{label(e.status)}</Status>
            {editable && (NEXT[e.status] || []).length ? (
              <ActionMenu label={`Update ${e.programme_name}`} actions={(NEXT[e.status] || []).map((s) => ({
                label: `Mark ${label(s).toLowerCase()}`, destructive: ["withdrawn", "terminated", "suspended"].includes(s), onSelect: () => move(e, s),
              }))} />
            ) : null}
            <Button size="small" variant="quiet" aria-expanded={docsOpen === e.id} onClick={() => setDocsOpen(docsOpen === e.id ? null : e.id)}>Documents</Button>
          </span>
          {/* Results, report cards, certificates. */}
          {docsOpen === e.id ? <div className="edu-docs"><RecordDocuments recordType="Enrolment" recordId={e.id} heading={`Documents: ${e.programme_name}`} /></div> : null}
        </li>
      ))}
    </ul>
  );
}

