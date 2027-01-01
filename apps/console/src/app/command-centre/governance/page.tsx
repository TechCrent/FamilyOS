"use client";

/**
 * D14 Governance: bodies, offices, governing documents, decisions, meetings, elections and
 * succession. What you see depends on each body's visibility; a title or seat grants no other
 * access, and a family decision recorded here is not by itself a legal act.
 */
import { PeopleField, usePeopleFilter } from "@/components/ui/PeopleFilter";
import { useCallback, useEffect, useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { askForm, askText } from "@/components/ui/ask";
import { isDialogSubmitting, text, optional, type FormValues } from "@/components/ui/FormDialog";
import { Button } from "@/components/ui/Button";
import { NewButton } from "@/components/ui/NewButton";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { DetailHeader, DetailSection, Facts } from "@/components/ui/Detail";
import { ListDetail, useOpenRecord } from "@/components/ui/ListDetail";
import { LoadState } from "@/components/ui/LoadState";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { RecordList } from "@/components/ui/RecordList";
import { PersonPicker } from "@/components/ui/PersonPicker";
import { SectionNav } from "@/components/ui/SectionNav";
import { Status } from "@/components/ui/Status";
import { errorMessage } from "@/lib/useApi";
import { formatDate, labelFor } from "@/lib/format";
import {
  BODY_KINDS, BODY_ROLES, INSTRUMENT_KINDS, SELECTION, gov, govPost,
  type Authority, type Body, type Election, type Incapacity, type Instrument, type Meeting, type Office, type Perms,
  type Plan, type Proposal, type Runner,
} from "./shared";
import { DecisionsSection, ElectionsSection, MeetingsSection, SuccessionSection } from "./proceedings";
import { Part, Split } from "@/components/ui/Split";
import { addEach, usePersonNames } from "@/lib/addMany";

type Data = {
  perms: Perms;
  mine: Authority | null;
  bodies: Body[];
  offices: Office[];
  instruments: Instrument[];
  proposals: Proposal[];
  meetings: Meeting[];
  elections: Election[];
  plans: Plan[];
  notes: Incapacity[];
};

const SECTIONS = [
  { id: "decisions", label: "Decisions" },
  { id: "meetings", label: "Meetings" },
  { id: "elections", label: "Elections" },
  { id: "bodies", label: "Bodies" },
  { id: "offices", label: "Offices" },
  { id: "documents", label: "Documents" },
  { id: "succession", label: "Succession" },
];

/** `people`: the administrator view's person filter. */
async function loadAll(people: string[] = []): Promise<Data> {
  const who = people.length ? `?person=${people.join(",")}` : "";
  const [perms, mine, list, offices, instruments, proposals, meetings, elections, plans, notes] = await Promise.all([
    gov<Perms>("/my-permissions/"),
    gov<Authority>("/my-authority/").catch(() => null),
    gov<Body[]>("/bodies/"),
    gov<Office[]>(`/offices/${who}`),
    gov<Instrument[]>("/instruments/"),
    gov<Proposal[]>(`/proposals/${who}`),
    gov<Meeting[]>(`/meetings/${who}`),
    gov<Election[]>("/elections/"),
    // Succession and incapacity notes are refused to people outside them; that is not a failure.
    gov<Plan[]>("/succession-plans/").catch(() => [] as Plan[]),
    gov<Incapacity[]>("/incapacity-notes/").catch(() => [] as Incapacity[]),
  ]);
  const bodies = await Promise.all(list.map((b) => gov<Body>(`/bodies/${b.id}/`)));
  return { perms, mine, bodies, offices, instruments, proposals, meetings, elections, plans, notes };
}

export default function GovernancePage() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const section = SECTIONS.some((s) => s.id === params.get("section")) ? params.get("section")! : "decisions";
  const [openId, setOpenId] = useOpenRecord();
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [people, setPeople] = usePeopleFilter();
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    loadAll(people)
      .then((next) => live && setData(next))
      .catch((failure) => live && setError(errorMessage(failure, "Could not load governance")));
    return () => {
      live = false;
    };
  }, [people]);

  const reload = useCallback(async () => {
    setData(await loadAll(people));
  }, [people]);

  const run: Runner = useCallback(
    async (fn, done) => {
      // Started by a form dialog: send any error back to it so it stays open with the input.
      const fromDialog = isDialogSubmitting();
      setError(null);
      setNotice(null);
      let out: { receipt?: string; proxy?: boolean } | undefined;
      try {
        out = (await fn()) as typeof out;
      } catch (failure) {
        if (fromDialog) throw failure;
        setError(errorMessage(failure));
        return;
      }
      if (out && out.receipt) {
        setNotice(`Your vote is secret and final.${out.proxy ? " It was cast as a proxy." : ""} Keep this receipt to check it was counted: ${out.receipt}`);
      } else if (out && out.proxy) {
        setNotice("Recorded as a proxy vote. It is their one vote, not a second vote of yours.");
      } else if (done) {
        setNotice(done);
      }
      // The action already succeeded; a failed refresh must not reopen it for a second submit.
      try {
        await reload();
      } catch (failure) {
        setError(`Saved, but the page could not refresh: ${errorMessage(failure)}`);
      }
    },
    [reload],
  );

  function chooseSection(id: string) {
    const next = new URLSearchParams();
    next.set("section", id);
    router.replace(`${pathname}?${next.toString()}`, { scroll: false });
  }

  const admin = Boolean(data?.perms.administer);
  const bodyLite = useMemo(() => (data?.bodies || []).map((b) => ({ id: b.id, name: b.name })), [data]);
  const officeLite = useMemo(() => (data?.offices || []).map((o) => ({ id: o.id, title: o.title })), [data]);

  return (
    <div>
      <PageHeader
        title="Governance"
        intro="Councils, offices, decisions and the family's governing documents."
        note="A title or council seat gives no other access, and a family decision recorded here is not by itself a legal act."
      />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {notice ? <Notice onDismiss={() => setNotice(null)}>{notice}</Notice> : null}

      {data?.mine && (data.mine.offices.length || data.mine.delegated_powers.length) ? (
        <section className="section-card your-roles" aria-label="Your roles">
          <h2>Your roles</h2>
          <ul className="plain-list">
            {data.mine.offices.map((o) => (
              <li key={o.office_id}>
                <span>
                  <strong>{o.title}</strong>
                  {o.kind === "acting" ? " (acting)" : ""}
                </span>
                <span className="muted small">{o.ends_on ? `Until ${formatDate(o.ends_on)}` : "No fixed end"}</span>
              </li>
            ))}
            {data.mine.delegated_powers.map((d, i) => (
              <li key={i}>
                <span>Delegated from <strong>{d.title}</strong></span>
                <span className="muted small">{d.powers.map(labelFor).join(", ")}</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <SectionNav crumb={1} label="Governance sections" sections={SECTIONS} value={section} onChange={chooseSection} />
      <div className="filters" role="group" aria-label="Filter by person">
        <div className="filters-people">
          <PeopleField label="People (proposer, attendee or office holder)" value={people} onChange={setPeople} />
        </div>
      </div>

      {!data && !error ? <LoadState label="Loading governance" /> : null}
      {data ? (
        <>
          {section === "decisions" ? (
            <DecisionsSection proposals={data.proposals} bodies={bodyLite} openId={openId} setOpenId={setOpenId} run={run} onNotice={setNotice} onError={setError} />
          ) : null}
          {section === "meetings" ? (
            <MeetingsSection meetings={data.meetings} bodies={bodyLite} openId={openId} setOpenId={setOpenId} run={run} />
          ) : null}
          {section === "elections" ? (
            <ElectionsSection elections={data.elections} bodies={bodyLite} offices={officeLite} admin={admin} openId={openId} setOpenId={setOpenId} run={run} />
          ) : null}
          {section === "bodies" ? <BodiesSection data={data} openId={openId} setOpenId={setOpenId} run={run} /> : null}
          {section === "offices" ? <OfficesSection data={data} openId={openId} setOpenId={setOpenId} run={run} /> : null}
          {section === "documents" ? <DocumentsSection data={data} openId={openId} setOpenId={setOpenId} run={run} /> : null}
          {section === "succession" ? (
            <SuccessionSection plans={data.plans} notes={data.notes} offices={officeLite} admin={admin} openId={openId} setOpenId={setOpenId} run={run} />
          ) : null}
        </>
      ) : null}
    </div>
  );
}

type SectionProps = { data: Data; openId: string | null; setOpenId: (id: string | null) => void; run: Runner };

const options = (values: string[]) => values.map((v) => ({ value: v, label: labelFor(v) }));

/* ---------------------------------------------------------------- Bodies */

function BodiesSection({ data, openId, setOpenId, run }: SectionProps) {
  const personName = usePersonNames("person_id");
  const admin = data.perms.administer;
  const open = data.bodies.find((b) => b.id === openId) || null;
  const bodyName = (id: string | null) => data.bodies.find((b) => b.id === id)?.name;

  function newBody() {
    void askForm({
      title: "New body",
      submitLabel: "Create body",
      fields: [
        { name: "name", label: "Name", type: "text", required: true },
        { name: "kind", label: "Kind", type: "select", required: true, defaultValue: "family_council", options: options(BODY_KINDS) },
        {
          name: "visibility", label: "Who can see it", type: "select", required: true, defaultValue: "family",
          options: [{ value: "family", label: "The whole family" }, { value: "restricted", label: "Only its members" }],
        },
        { name: "parent_id", label: "Part of", type: "select", placeholder: "No parent body", options: data.bodies.map((b) => ({ value: b.id, label: b.name })) },
        { name: "purpose", label: "Purpose", type: "textarea", required: true },
        { name: "jurisdiction", label: "Jurisdiction", type: "textarea", required: true, help: "What this body may decide." },
      ],
      onSubmit: (v: FormValues) =>
        run(() =>
          govPost("/bodies/", {
            name: text(v, "name"), kind: text(v, "kind"), visibility: text(v, "visibility"),
            parent_id: optional(v, "parent_id") || undefined, purpose: text(v, "purpose"), jurisdiction: text(v, "jurisdiction"),
          }), "Body created."),
    });
  }

  function addMember(body: Body) {
    void askForm({
      title: `Add a member to ${body.name}`,
      submitLabel: "Add member",
      fields: [
        { name: "person_ids", label: "People", type: "people", valueKey: "person_id", required: true, taken: (body.members || []).filter((m) => !m.ends_on && m.person_id).map((m) => m.person_id as string) },
        { name: "role", label: "Role", type: "select", required: true, defaultValue: "voting_member", options: options(BODY_ROLES) },
        { name: "basis", label: "Basis", type: "text", help: "For example, the resolution that seated them." },
      ],
      onSubmit: (v) => run(() => addEach("person_ids", Array.isArray(v.person_ids) ? v.person_ids : [], personName, (person_id) => govPost(`/bodies/${body.id}/members/`, { person_id, role: text(v, "role"), basis: text(v, "basis") })), "Members added."),
    });
  }

  return (
    <section aria-label="Bodies">
      <div className="section-card-head">
        <h2>Bodies</h2>
        {admin ? <NewButton onClick={newBody}>New body</NewButton> : null}
      </div>
      <ListDetail
        crumbLevel={2}
        open={Boolean(open)}
        onBack={() => setOpenId(null)}
        crumb={data.bodies.find((b) => b.id === openId)?.name}
        placeholder="Choose a body to see its members and jurisdiction."
        list={
          <RecordList
            label="Bodies"
            selectedId={openId}
            onOpen={setOpenId}
            empty="No governance bodies you can see."
            items={data.bodies.map((b) => ({
              id: b.id,
              title: b.name,
              facts: [labelFor(b.kind), `${b.members?.length || 0} members`, b.visibility === "restricted" ? "Members only" : null],
              status: b.status !== "active" ? b.status : null,
            }))}
          />
        }
        detail={
          open ? (
            <>
              <DetailHeader
                title={open.name}
                subtitle={labelFor(open.kind)}
                status={open.status}
                primary={admin && open.status === "active" ? <Button type="button" onClick={() => addMember(open)}>Add member</Button> : null}
                menu={admin && open.status === "active" ? (
                  <ActionMenu actions={[
                    { label: "Dissolve this body", destructive: true, onSelect: () => void askForm({
                      title: `Dissolve ${open.name}`, submitLabel: "Dissolve", destructive: true,
                      intro: "Every member's seat ends and each is told why. Its records stay.",
                      fields: [{ name: "reason", label: "Why is it dissolved?", type: "textarea", required: true }],
                      onSubmit: (v) => run(() => govPost(`/bodies/${open.id}/dissolve/`, { reason: text(v, "reason") }), "Body dissolved."),
                    }) },
                  ]} />
                ) : null}
              />
              <Facts
                items={[
                  ["Purpose", open.purpose],
                  ["Jurisdiction", open.jurisdiction],
                  ["Who can see it", open.visibility === "restricted" ? "Only its members" : "The whole family"],
                  ["Part of", bodyName(open.parent_id)],
                ]}
              />
              <DetailSection title="Members" isEmpty={!open.members?.length} empty="No members recorded.">
                <ul className="plain-list">
                  {(open.members || []).map((m) => (
                    <li key={m.id}>
                      <span>{m.name} <span className="muted small">{labelFor(m.role)}{m.ends_on ? ` · until ${formatDate(m.ends_on)}` : ""}</span></span>
                      {admin && open.status === "active" ? (
                        <ActionMenu label={`Actions for ${m.name}`} actions={[
                          { label: "End membership", destructive: true, onSelect: () => void askForm({
                            title: `End ${m.name}'s membership`, submitLabel: "End membership", destructive: true,
                            intro: "They're told, with your reason.",
                            fields: [{ name: "reason", label: "Why does it end?", type: "textarea", required: true }],
                            onSubmit: (v) => run(() => govPost(`/bodies/${open.id}/members/${m.id}/end/`, { reason: text(v, "reason") }), "Membership ended."),
                          }) },
                        ]} />
                      ) : null}
                    </li>
                  ))}
                </ul>
              </DetailSection>
            </>
          ) : null
        }
      />
    </section>
  );
}

/* ---------------------------------------------------------------- Offices */

function OfficesSection({ data, openId, setOpenId, run }: SectionProps) {
  const admin = data.perms.administer;
  const open = data.offices.find((o) => o.id === openId) || null;
  const bodyName = (id: string | null) => data.bodies.find((b) => b.id === id)?.name;

  function newOffice() {
    void askForm({
      title: "New office",
      submitLabel: "Create office",
      fields: [
        { name: "title", label: "Title", type: "text", required: true },
        { name: "selection_method", label: "How the holder is chosen", type: "select", required: true, defaultValue: "election", options: options(SELECTION) },
        { name: "term_months", label: "Term in months", type: "number", min: 1, defaultValue: "24", help: "Leave blank for an indefinite term." },
        { name: "seats", label: "Seats", type: "number", min: 1, defaultValue: "1", required: true },
        { name: "body_id", label: "Part of a body", type: "select", placeholder: "Not part of a body", options: data.bodies.map((b) => ({ value: b.id, label: b.name })) },
        { name: "powers", label: "Powers the holder may delegate", type: "text", help: "Separate several with commas. Optional." },
      ],
      onSubmit: (v) =>
        run(() =>
          govPost("/offices/", {
            title: text(v, "title"),
            selection_method: text(v, "selection_method"),
            term_months: optional(v, "term_months") || undefined,
            seats: text(v, "seats") || 1,
            body_id: optional(v, "body_id") || undefined,
            delegable_powers: text(v, "powers").split(",").map((s) => s.trim()).filter(Boolean),
          }), "Office created."),
    });
  }

  function appoint(office: Office) {
    void askForm({
      title: `Appoint to ${office.title}`,
      submitLabel: "Appoint",
      fields: [
        { name: "person_id", label: "Person", type: "person", valueKey: "person_id", required: true },
        {
          name: "kind", label: "Kind of appointment", type: "select", required: true, defaultValue: "substantive",
          options: [{ value: "substantive", label: "Substantive" }, { value: "acting", label: "Acting" }],
        },
        { name: "basis", label: "Basis", type: "text", required: true, help: "For example, the election result or resolution." },
      ],
      onSubmit: (v) => run(() => govPost(`/offices/${office.id}/appointments/`, { person_id: text(v, "person_id"), kind: text(v, "kind"), basis: text(v, "basis") }), "Appointment recorded."),
    });
  }

  return (
    <section aria-label="Offices">
      <div className="section-card-head">
        <h2>Offices</h2>
        {admin ? <NewButton onClick={newOffice}>New office</NewButton> : null}
      </div>
      <ListDetail
        crumbLevel={2}
        open={Boolean(open)}
        onBack={() => setOpenId(null)}
        crumb={data.offices.find((o) => o.id === openId)?.title}
        placeholder="Choose an office to see who holds it."
        list={
          <RecordList
            label="Offices"
            selectedId={openId}
            onOpen={setOpenId}
            empty="No offices you can see."
            items={data.offices.map((o) => {
              const current = o.holders.filter((h) => h.current !== false);
              return {
                id: o.id,
                title: o.title,
                facts: [current.length ? current.map((h) => h.name).join(", ") : "Vacant", bodyName(o.body_id)],
                flag: current.length ? null : { label: "Vacant", tone: "warning" as const },
              };
            })}
          />
        }
        detail={
          open ? (
            <>
              <DetailHeader
                title={open.title}
                subtitle={bodyName(open.body_id)}
                primary={admin ? <Button type="button" onClick={() => appoint(open)}>Appoint</Button> : null}
              />
              <Facts
                items={[
                  ["Chosen by", labelFor(open.selection_method)],
                  ["Term", open.term_months ? `${open.term_months} months` : "Indefinite"],
                  ["Seats", String(open.seats)],
                  ["Powers that may be delegated", open.delegable_powers.length ? open.delegable_powers.map(labelFor).join(", ") : null],
                ]}
              />
              <DetailSection title="Holders" isEmpty={!open.holders.length} empty="Vacant.">
                <ul className="plain-list">
                  {open.holders.map((h) => (
                    <li key={h.id}>
                      <span>
                        {h.name}
                        {h.kind === "acting" ? " (acting)" : ""}
                      </span>
                      <span className="cluster">
                        {h.status === "suspended" ? <Status tone="warning">Suspended</Status> : null}
                        <span className="muted small">{h.ends_on ? `Until ${formatDate(h.ends_on)}` : "No fixed end"}</span>
                        {admin ? (
                          <ActionMenu label={`Actions for ${h.name}`} actions={[
                            { label: "Suspend", hidden: h.status !== "active", onSelect: () => void askForm({
                              title: `Suspend ${h.name}`, submitLabel: "Suspend", destructive: true, intro: "They keep the office but can't act in it until reinstated. They're told why.",
                              fields: [{ name: "reason", label: "Why?", type: "textarea", required: true }],
                              onSubmit: (v) => run(() => govPost(`/appointments/${h.id}/suspend/`, { reason: text(v, "reason") }), "Suspended."),
                            }) },
                            { label: "Reinstate", hidden: h.status !== "suspended", onSelect: () => void askForm({
                              title: `Reinstate ${h.name}`, submitLabel: "Reinstate",
                              fields: [{ name: "reason", label: "Why?", type: "textarea", required: true }],
                              onSubmit: (v) => run(() => govPost(`/appointments/${h.id}/reinstate/`, { reason: text(v, "reason") }), "Reinstated."),
                            }) },
                            { label: "End the appointment", destructive: true, onSelect: () => void askForm({
                              title: `End ${h.name}'s appointment`, submitLabel: "End appointment", destructive: true,
                              intro: "Their delegations end with it. They're told why.",
                              fields: [
                                { name: "how", label: "How does it end?", type: "select", required: true, defaultValue: "ended", options: [
                                  { value: "resigned", label: "They resigned" }, { value: "removed", label: "They were removed" }, { value: "ended", label: "It simply ends" }] },
                                { name: "reason", label: "Reason", type: "textarea", required: true },
                              ],
                              onSubmit: (v) => run(() => govPost(`/appointments/${h.id}/end/`, { how: text(v, "how"), reason: text(v, "reason") }), "Appointment ended."),
                            }) },
                          ]} />
                        ) : null}
                      </span>
                    </li>
                  ))}
                </ul>
              </DetailSection>
            </>
          ) : null
        }
      />
    </section>
  );
}

/* ---------------------------------------------------------------- Documents */

function DocumentsSection({ data, openId, setOpenId, run }: SectionProps) {
  const { administer, approve_instruments } = data.perms;
  const [open, setOpen] = useState<Instrument | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const listed = data.instruments.find((i) => i.id === openId) || null;

  // The list carries the summary; the versions come from the record itself.
  useEffect(() => {
    if (!openId) return;
    let live = true;
    gov<Instrument>(`/instruments/${openId}/`)
      .then((full) => live && (setOpen(full), setLoadError(null)))
      .catch((failure) => live && setLoadError(errorMessage(failure)));
    return () => {
      live = false;
    };
  }, [openId, data]);

  const shown = open && open.id === openId ? open : null;
  const runVersion = (versionId: string, body: object, done: string) => run(() => govPost(`/versions/${versionId}/`, body), done);

  function newInstrument() {
    void askForm({
      title: "Draft a governing document",
      submitLabel: "Save draft",
      fields: [
        { name: "title", label: "Title", type: "text", required: true },
        { name: "kind", label: "Kind", type: "select", required: true, defaultValue: "constitution", options: options(INSTRUMENT_KINDS) },
        { name: "body_id", label: "Responsible body", type: "select", placeholder: "No responsible body", options: data.bodies.map((b) => ({ value: b.id, label: b.name })) },
        { name: "text", label: "Text of the first version", type: "textarea", required: true },
      ],
      onSubmit: (v) =>
        run(() =>
          govPost("/instruments/", {
            title: text(v, "title"), kind: text(v, "kind"), body_id: optional(v, "body_id") || undefined, text: text(v, "text"), visibility: "family",
          }), "Draft saved."),
    });
  }

  function amend(instrument: Instrument) {
    void askForm({
      title: `Amend ${instrument.title}`,
      intro: "This drafts a new version. The current one stays in force until the new one is approved.",
      submitLabel: "Save amendment draft",
      fields: [
        { name: "change_summary", label: "What changes, in a sentence", type: "text", required: true },
        { name: "text", label: "Full text of the amended version", type: "textarea", required: true, defaultValue: instrument.current_version?.text || "" },
      ],
      onSubmit: (v) => run(() => govPost(`/instruments/${instrument.id}/amendments/`, { text: text(v, "text"), change_summary: text(v, "change_summary") }), "Amendment drafted."),
    });
  }

  return (
    <section aria-label="Governing documents">
      <div className="section-card-head">
        <h2>Governing documents</h2>
        {administer ? <NewButton onClick={newInstrument}>Draft a document</NewButton> : null}
      </div>
      <ListDetail
        crumbLevel={2}
        open={Boolean(listed)}
        onBack={() => setOpenId(null)}
        crumb={data.instruments.find((i) => i.id === openId)?.title}
        placeholder="Choose a document to read it and see its versions."
        list={
          <RecordList
            label="Governing documents"
            selectedId={openId}
            onOpen={setOpenId}
            empty="No governing documents yet."
            items={data.instruments.map((i) => ({
              id: i.id,
              title: i.title,
              facts: [labelFor(i.kind), i.current_version ? `Version ${i.current_version.number} in force` : "Nothing in force yet"],
              status: i.status,
            }))}
          />
        }
        detail={
          listed ? (
            <>
              <DetailHeader
                title={listed.title}
                subtitle={labelFor(listed.kind)}
                status={listed.status}
                primary={administer && !(shown?.versions || []).some((v) => v.status === "draft" || v.status === "proposed") ? <Button type="button" variant="secondary" onClick={() => amend(shown || listed)}>Draft an amendment</Button> : null}
              />
              {loadError ? <p className="ui-error" role="alert">{loadError}</p> : null}
              {!shown && !loadError ? <LoadState label="Loading the document" /> : null}
              {shown ? (
                <>
                  <Split label="Governing document">
                    <Part label="Text in force">
                      <DetailSection title="Text in force" isEmpty={!shown.current_version} empty="No version is in force yet.">
                        <p className="prose">{shown.current_version?.text}</p>
                      </DetailSection>
                    </Part>
                    <Part label="Versions">
                      <DetailSection title="Versions" isEmpty={!shown.versions?.length} empty="No versions.">
                        <ul className="plain-list">
                          {(shown.versions || []).map((v) => (
                            <li key={v.id}>
                              <span className="stack tight">
                                <span>
                                  <strong>Version {v.number}</strong>{" "}
                                  <Status tone={v.status === "in_force" || v.status === "approved" ? "success" : v.status === "proposed" ? "warning" : "neutral"}>{labelFor(v.status)}</Status>
                                </span>
                                <span className="muted small">
                                  {[v.change_summary, `by ${v.author}`, v.approval_reference ? `approved: ${v.approval_reference}` : null, v.effective_from ? `effective ${formatDate(v.effective_from)}` : null]
                                    .filter(Boolean)
                                    .join(" · ")}
                                </span>
                              </span>
                              <span className="cluster">
                                {v.status === "draft" && administer ? (
                                  <Button type="button" size="small" variant="secondary" onClick={() => void runVersion(v.id, { action: "submit" }, "Version proposed for approval.")}>
                                    Propose
                                  </Button>
                                ) : null}
                                {v.status === "proposed" && approve_instruments ? (
                                  <>
                                    <Button
                                      type="button"
                                      size="small"
                                      onClick={() =>
                                        void askForm({
                                          title: `Approve version ${v.number}`,
                                          submitLabel: "Approve",
                                          fields: [{ name: "ref", label: "Approved by", type: "text", required: true, help: "The resolution, vote or meeting that approved it." }],
                                          onSubmit: (vals) => runVersion(v.id, { action: "approve", approval_reference: text(vals, "ref") }, "Version approved."),
                                        })
                                      }
                                    >
                                      Approve
                                    </Button>
                                    <ActionMenu
                                      label={`More actions for version ${v.number}`}
                                      actions={[
                                        {
                                          label: "Reject",
                                          destructive: true,
                                          onSelect: () =>
                                            void askText("Reason for rejecting", { title: `Reject version ${v.number}` }).then((reason) => {
                                              const trimmed = reason?.trim();
                                              if (trimmed) void runVersion(v.id, { action: "reject", reason: trimmed }, "Version rejected.");
                                            }),
                                        },
                                      ]}
                                    />
                                  </>
                                ) : null}
                              </span>
                            </li>
                          ))}
                        </ul>
                      </DetailSection>
                    </Part>
                  </Split>
                </>
              ) : null}
            </>
          ) : null
        }
      />
    </section>
  );
}
