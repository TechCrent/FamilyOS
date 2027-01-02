"use client";

/**
 * D02 Family and Members (Stage 2): directory, profiles, relationships and
 * their verification, the family tree, timelines, archive, oral histories,
 * reviews and family settings. The server decides what each person may see
 * and do; this page shows what comes back.
 */
import { PersonPhoto } from "@/components/PersonPhoto";
import { useCallback, useEffect, useState } from "react";
import { RecordDocuments } from "@/components/RecordDocuments";
import { PhotoDrop, photoBatch, PhotoStrip, sendBatch, type RecordPhoto } from "@/components/RecordPhotos";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Download, Lock } from "lucide-react";
import { API_BASE, apiFetch, authFetch } from "@/lib/api";
import { getFamilyGroupId, getToken, getUsername } from "@/lib/session";
import { askConfirm, askForm } from "@/components/ui/ask";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { DetailHeader, DetailSection } from "@/components/ui/Detail";
import { Drawer } from "@/components/ui/Drawer";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { ListDetail } from "@/components/ui/ListDetail";
import { LoadState } from "@/components/ui/LoadState";
import { NewButton } from "@/components/ui/NewButton";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { PersonPicker } from "@/components/ui/PersonPicker";
import { RecordList } from "@/components/ui/RecordList";
import { SectionNav } from "@/components/ui/SectionNav";
import { Status } from "@/components/ui/Status";
import { PEOPLE_DATE_MIN, today } from "@/lib/dates";
import { LocalPages } from "@/components/ui/Pager";
import { formatDate, labelFor, statusTone } from "@/lib/format";
import { GENDERS } from "@/lib/choices";
import { FamilyTreeCanvas } from "./FamilyTreeCanvas";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { RelationshipField } from "@/components/RelationshipField";
import { choiceType, describeChoice, relationshipEnds } from "@/lib/relationships";
import { useRecordOpened } from "@/lib/navigation";
import { Part, Split } from "@/components/ui/Split";
import { ProofChecks } from "./ProofChecks";

type Row = {
  membership_id: string; person_id: string; public_id: string; display_name: string; status: string; branch: string | null;
  family_role: string; is_deceased: boolean; has_account: boolean; has_photo?: boolean; generation: number | null; occupation: string; location: string;
  pending_mine: boolean; unconfirmed?: boolean;
};
type Rel = {
  id: string; from_person_id: string; from_person_name: string; to_person_id: string; to_person_name: string; relationship_type: string;
  custom_label: string; verification_status: string; is_disputed: boolean; date_precision: string; start_date: string | null;
  recorded_by: string | null; dispute_reason: string; sensitive: boolean;
};
type LifeEvent = {
  id: string; event_type: string; custom_label: string; title: string; description: string; occurred_on: string | null;
  date_precision: string; location: string; person: string | null; privacy: string; verification_status: string; recorded_by: string | null;
  people: { id: string; name: string }[]; sensitive: boolean;
};
type Correction = { id: string; person: string; field: string; old_value: string; new_value: string; reason: string; status: string;
  submitted_by: string | null; review_note: string };
type Profile = {
  id: string; public_id: string; legal_name: string; preferred_name: string; display_name: string; is_deceased: boolean; has_photo?: boolean;
  date_of_death: string | null; has_account: boolean; has_birth_date: boolean; is_me: boolean; hidden: string[]; birthday_on_calendar?: boolean | null;
  date_of_birth: string | null; gender: string | null; place_of_birth: string | null; nationality: string | null; occupation: string | null;
  residence_town: string | null; biography: string | null; birth_date_precision: string;
  membership: { id: string; status: string; branch: string | null; branch_id: string | null; family_role: string; joined_on: string | null;
    is_temporary: boolean; is_honorary: boolean;
    needs_confirmation?: boolean; added_by?: string | null; can_confirm?: boolean } | null;
  name_variations: { name: string; name_type: string }[];
  privacy: Record<string, string> | null;
  close_family?: { person_id: string; name: string; group: string; is: string; detail: string }[];
  life_events: LifeEvent[]; relationships: Rel[]; corrections: Correction[];
  membership_history?: { event: string; from: string; to: string; reason: string; at: string; by: string | null }[];
};
type Item = {
  id: string; category: string; title: string; description: string; tags: string[]; date: string | null; date_precision: string;
  date_text: string; collection: string | null; people: { id: string; name: string }[]; contributor: string | null;
  physical_location: string; digitisation_status: string; restricted: boolean; pending_restriction: boolean; can_edit: boolean;
  has_file: boolean; file_available?: boolean; subjects: string; interview_date: string | null; transcript?: string; photos: RecordPhoto[];
};
type Account = { id: string; title: string; text: string; source: string; narrator: string; person: string | null; contributor: string | null;
  can_edit: boolean; photos: RecordPhoto[];
  notes: { kind: string; text: string; author: string | null }[] };
type Overview = {
  family: { id: string; name: string; description: string; history: string; status: string; submission_policy: string };
  me: { person_id: string; username: string };
  can: { manage: boolean; verify: boolean; curate: boolean };
  branches: { id: string; name: string; description: string; members: number }[];
  relationship_types: string[]; life_event_types: string[]; archive_categories: string[]; digitisation: string[];
  collections: { id: string; name: string; restricted: boolean }[];
  my_submissions: { membership_id: string; name: string; status: string; review_note: string }[];
  pending_members?: { membership_id: string; person_id: string; name: string; requested_by: string | null; notes: string }[];
  corrections?: Correction[];
  my_corrections?: Correction[];
  verification_queue?: { relationships: Rel[]; life_events: LifeEvent[] };
  merges?: { id: string; keep: string; keep_id: string; duplicate: string; duplicate_id: string; reason: string; status: string; proposed_by: string | null }[];
  restriction_requests?: { id: string; item: string; reason: string; requested_by: string | null }[];
};
type TreeData = { people: { id: string; name: string; generation: number; deceased: boolean; branch: string | null; born: number | null;
  died: number | null; status: string }[]; relationships: { id: string; from: string; to: string; type: string; verification_status: string }[];
  siblings?: { a: string; b: string; type: string }[] };
type Preview = { id: string; status: string; errors: string[]; people: { xref: string; name: string; born: string; died: string;
  candidates: { id: string; name: string; born: number | null }[] }[]; families: number; result: Record<string, number> };

const ctx = () => ({ token: getToken(), familyGroupId: getFamilyGroupId() });
function call<T>(path: string, method = "GET", body?: unknown) {
  return apiFetch<T>(`/families${path}`, { method, ...ctx(), body: body === undefined ? undefined : JSON.stringify(body) });
}
const act = <T,>(action: string, body: unknown) => call<T>(`/actions/${action}/`, "POST", body);
const msg = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong");
const opts = (values: string[]) => values.map((v) => ({ value: v, label: labelFor(v) }));

const SECTIONS = [
  { id: "directory", label: "Directory" },
  { id: "tree", label: "Tree" },
  { id: "timeline", label: "Timeline" },
  { id: "archive", label: "Archive" },
  { id: "stories", label: "Stories" },
  { id: "review", label: "Review" },
  { id: "family", label: "Family profile" },
] as const;
type Tab = (typeof SECTIONS)[number]["id"];
const FIELDS = ["date_of_birth", "gender", "place_of_birth", "nationality", "occupation", "residence_town", "biography"];
const CORRECTABLE = ["legal_name", "preferred_name", "date_of_birth", "date_of_death", "place_of_birth", "gender", "occupation", "biography"];
const isDateField = (v: FormValues) => v.field === "date_of_birth" || v.field === "date_of_death";
const PRECISION = ["exact", "month", "year", "estimated", "unknown"];

/** A reason with a floor the server also enforces; checked here so the dialog says why. */
function atLeast(value: string, min: number, what = "The reason") {
  if (value.trim().length < min) throw new Error(`${what} needs at least ${min} characters.`);
  return value.trim();
}

async function download(path: string, name: string) {
  const { token, familyGroupId } = ctx();
  const r = await authFetch(`${API_BASE}/families${path}`, { headers: { "X-Family-Group-Id": familyGroupId || "" } });
  if (!r.ok) throw new Error("Download failed");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await r.blob());
  a.download = name;
  a.click();
}

function yearOf(value: string | null, precision: string) {
  if (!value) return "Undated";
  return precision === "year" || precision === "estimated" ? value.slice(0, 4) : formatDate(value);
}

export default function MembersPage() {
  const [ov, setOv] = useState<Overview | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [filters, setFilters] = useState({ q: "", branch: "", status: "", generation: "", deceased: "", account: "", household: "", kind: "" });
  const [profile, setProfile] = useState<Profile | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const recordId = params.get("id");
  useRecordOpened("Person", recordId);
  const requested = params.get("section") as Tab | null;

  const loadOverview = useCallback(async () => {
    try { setOv(await call<Overview>("/overview/")); } catch (e) { setError(msg(e)); }
  }, []);
  const [appliedFilters, setAppliedFilters] = useState(filters);
  useEffect(() => {
    const handle = window.setTimeout(() => setAppliedFilters(filters), 300);
    return () => window.clearTimeout(handle);
  }, [filters]);
  const loadRows = useCallback(async () => {
    const q = new URLSearchParams(Object.entries(appliedFilters).filter(([, v]) => v)).toString();
    try { setRows(await call<Row[]>(`/members/${q ? `?${q}` : ""}`)); } catch (e) { setError(msg(e)); }
  }, [appliedFilters]);

  const setQuery = useCallback((change: (q: URLSearchParams) => void, push = false) => {
    const query = new URLSearchParams(params.toString());
    change(query);
    const next = query.toString();
    const url = next ? `${pathname}?${next}` : pathname;
    if (push) router.push(url, { scroll: false });
    else router.replace(url, { scroll: false });
  }, [params, pathname, router]);

  const openPerson = useCallback((id: string) => setQuery((q) => q.set("id", id), true), [setQuery]);
  const closePerson = useCallback(() => setQuery((q) => q.delete("id")), [setQuery]);
  const loadProfile = useCallback(async (id: string) => {
    try { setProfile(await call<Profile>(`/people/${id}/`)); setError(null); } catch (e) { setError(msg(e)); }
  }, []);

  useEffect(() => {
    if (recordId) void Promise.resolve().then(() => loadProfile(recordId));
  }, [recordId, loadProfile]);
  useEffect(() => { void Promise.resolve().then(loadOverview); }, [loadOverview]);
  useEffect(() => { void Promise.resolve().then(loadRows); }, [loadRows]);

  async function run(fn: () => Promise<unknown>, done?: string, fromDialog = false) {
    setError(null);
    try {
      await fn();
    } catch (e) {
      if (fromDialog) throw e;
      setError(msg(e));
      setInfo(null);
      return;
    }
    if (done) setInfo(done);
    await Promise.all([loadOverview(), loadRows(), recordId ? loadProfile(recordId) : Promise.resolve()]);
  }

  if (!ov) {
    return (
      <div>
        <PageHeader title="Family" />
        {error ? <Notice tone="error">{error}</Notice> : <LoadState label="Loading the family" />}
      </div>
    );
  }
  const reviewing = ov.can.manage || ov.can.verify || ov.can.curate;
  const sections = SECTIONS.filter((s) => (s.id === "review" ? reviewing : s.id === "family" ? ov.can.manage : true));
  const tab: Tab = sections.some((s) => s.id === requested) ? (requested as Tab) : "directory";
  const shown = recordId && profile?.id === recordId ? profile : null;
  const panel = shown ? <PersonPanel p={shown} ov={ov} run={run} /> : recordId ? <LoadState label="Loading the profile" /> : null;

  function addPerson() {
    let duplicate: { body: Record<string, unknown>; message: string } | null = null;
    void askForm({
      title: "Add a person",
      intro: "They show on the tree straight away, with a green dot until someone else in the family confirms them.",
      submitLabel: "Add person",
      fields: [
        { name: "legal_name", label: "Legal name", type: "text", required: true },
        { name: "preferred_name", label: "Preferred name", type: "text" },
        { name: "date_of_birth", label: "Date of birth", type: "date", min: PEOPLE_DATE_MIN, max: today() },
        { name: "birth_date_precision", label: "How sure is that date", type: "select", required: true, defaultValue: "exact", options: opts(PRECISION) },
        { name: "gender", label: "Gender", type: "select", options: GENDERS },
        { name: "place_of_birth", label: "Place of birth", type: "text" },
        { name: "is_deceased", label: "Deceased", type: "checkbox" },
        { name: "branch_id", label: "Branch", type: "select", placeholder: "No branch", options: ov!.branches.map((b) => ({ value: b.id, label: b.name })) },
        { name: "other", label: "Related to", type: "person", valueKey: "person_id", includeDeceased: true, help: "Optional. Link them to someone already recorded." },
        {
          name: "choice", label: "How they're related", type: "custom", required: true, when: (v) => Boolean(text(v, "other")),
          render: (value, onChange, v) => (
            <RelationshipField subject={{ name: text(v, "preferred_name") || text(v, "legal_name") }} anchor={{ id: text(v, "other") }}
              types={ov!.relationship_types.filter((t) => t !== "custom")} value={value} onChange={onChange} />
          ),
        },
      ],
      onSubmit: async (v: FormValues) => {
        const body: Record<string, unknown> = {
          legal_name: text(v, "legal_name"), preferred_name: text(v, "preferred_name"), date_of_birth: text(v, "date_of_birth"),
          birth_date_precision: text(v, "birth_date_precision"), gender: text(v, "gender"), place_of_birth: text(v, "place_of_birth"),
          is_deceased: v.is_deceased === true, branch_id: text(v, "branch_id"),
        };
        if (text(v, "other")) {
          const newIsFrom = relationshipEnds(text(v, "choice"), "new", text(v, "other")).from_person_id === "new";
          body.relationship = { other_person_id: text(v, "other"), relationship_type: choiceType(text(v, "choice")), direction: newIsFrom ? "new_to_other" : "other_to_new" };
        }
        try {
          await act("submit-person", body);
        } catch (err) {
          if ((err as { code?: string }).code === "possible_duplicate") {
            duplicate = { body, message: msg(err) };
            return;
          }
          throw err;
        }
        await run(async () => undefined, "Person added. The family has been asked to confirm them.");
      },
    }).then(async () => {
      const found = duplicate as { body: Record<string, unknown>; message: string } | null;
      if (!found) return;
      if (await askConfirm(found.message, { title: "Possible duplicate", confirmLabel: "Add anyway" })) {
        await run(() => act("submit-person", { ...found.body, confirm_duplicate: true }), "Person added. The family has been asked to confirm them.");
      }
    });
  }

  return (
    <div>
      <PageHeader
        title={ov.family.name}
        intro={ov.family.description || "Family members, history and records."}
        action={
          <div className="cluster">
            <ActionMenu
              label="Export"
              icon={<Download size={16} aria-hidden="true" />}
              actions={[
                { label: "Export the list (CSV)", onSelect: () => void download("/export/members.csv", "members.csv").catch((e) => setError(msg(e))) },
                { label: "Export the tree (GEDCOM)", onSelect: () => void download("/export/gedcom/", "family.ged").catch((e) => setError(msg(e))) },
              ]}
            />
            <NewButton onClick={addPerson}>Add a person</NewButton>
          </div>
        }
      />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {info ? <Notice onDismiss={() => setInfo(null)}>{info}</Notice> : null}
      <SectionNav crumb={1} label="Family sections" sections={sections} value={tab} onChange={(id) => setQuery((q) => { q.set("section", id); q.delete("id"); })} />

      {tab === "directory" ? (
        <>
          <Directory ov={ov} rows={rows} filters={filters} setFilters={setFilters} />
          <ListDetail
            crumbLevel={2}
            open={Boolean(recordId)}
            onBack={closePerson}
            crumb={recordId ? rows.find((r) => r.person_id === recordId)?.display_name : null}
            placeholder={<MySubmissions ov={ov} />}
            list={
              <RecordList
                label="Family members"
                selectedId={recordId ? rows.find((r) => r.person_id === recordId)?.membership_id : null}
                onOpen={(membershipId) => {
                  const row = rows.find((r) => r.membership_id === membershipId);
                  if (row) openPerson(row.person_id);
                }}
                empty="Nobody matches."
                items={rows.map((r) => ({
                  id: r.membership_id,
                  title: <>{r.has_photo ? <PersonPhoto personId={r.person_id} size={28} /> : null}{r.display_name}{r.is_deceased ? <span className="muted" aria-label="deceased"> †</span> : null}</>,
                  facts: [
                    r.branch,
                    r.generation ? `Generation ${r.generation}` : null,
                    r.family_role || null,
                    r.occupation || null,
                    r.pending_mine ? "Your submission" : null,
                  ],
                  status: r.unconfirmed ? "to confirm" : r.status !== "active" ? r.status : null,
                }))}
              />
            }
            detail={panel}
          />
        </>
      ) : null}
      {tab === "tree" ? (
        <>
          <Tree ov={ov} rows={rows} open={openPerson} />
          <Drawer open={Boolean(recordId)} title="Profile" onClose={closePerson} wide>
            {panel}
          </Drawer>
        </>
      ) : null}
      {tab === "timeline" ? <Timeline ov={ov} run={run} /> : null}
      {tab === "archive" ? <Archive ov={ov} run={run} /> : null}
      {tab === "stories" ? <Stories run={run} /> : null}
      {tab === "review" ? <><ProofChecks /><Review ov={ov} run={run} /></> : null}
      {tab === "family" ? <FamilySettings ov={ov} run={run} /> : null}
    </div>
  );
}

type Run = (fn: () => Promise<unknown>, done?: string, fromDialog?: boolean) => Promise<void>;

function MySubmissions({ ov }: { ov: Overview }) {
  if (!ov.my_submissions.length) return <>Choose someone to see their profile.</>;
  return (
    <div className="placeholder-block">
      <p>Choose someone to see their profile.</p>
      <h3>Your submissions</h3>
      <ul className="plain-list">
        {ov.my_submissions.map((s) => (
          <li key={s.membership_id}>
            <span>{s.name}{s.review_note ? <span className="muted small"> · {s.review_note}</span> : null}</span>
            <Status tone={statusTone(s.status)}>{labelFor(s.status)}</Status>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Directory({ ov, filters, setFilters }: {
  ov: Overview; rows: Row[]; filters: Record<string, string>;
  setFilters: (f: { q: string; branch: string; status: string; generation: string; deceased: string; account: string; household: string; kind: string }) => void;
}) {
  const f = (k: keyof typeof filters) => (e: { target: { value: string } }) => setFilters({ ...filters, [k]: e.target.value } as never);
  // Households to filter by.
  const [households, setHouseholds] = useState<{ id: string; name: string }[]>([]);
  useEffect(() => {
    apiFetch<{ households: { id: string; name: string }[] }>("/households/", ctx())
      .then((r) => setHouseholds(r.households || []))
      .catch(() => setHouseholds([]));
  }, []);
  return (
    <div className="filters" role="search" aria-label="Filter the directory">
      <input aria-label="Search names" placeholder="Search names" value={filters.q} onChange={f("q")} />
      <SearchSelect aria-label="Branch" value={filters.branch} onChange={f("branch")}>
        <option value="">All branches</option>
        {ov.branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
      </SearchSelect>
      <SearchSelect aria-label="Status" value={filters.status} onChange={f("status")}>
        <option value="">Any status</option>
        {["active", "pending", "inactive", "suspended", "deceased"].map((s) => <option key={s} value={s}>{labelFor(s)}</option>)}
      </SearchSelect>
      <input aria-label="Generation" placeholder="Generation" inputMode="numeric" className="narrow" value={filters.generation} onChange={f("generation")} />
      <SearchSelect aria-label="Member type" value={filters.kind} onChange={f("kind")}>
        <option value="">Any member type</option>
        <option value="family">Family member</option>
        <option value="minor">Under 18</option>
        <option value="steward">Steward</option>
        <option value="deceased">Deceased</option>
      </SearchSelect>
      <SearchSelect aria-label="Living or deceased" value={filters.deceased} onChange={f("deceased")}>
        <option value="">Living and deceased</option>
        <option value="false">Living</option>
        <option value="true">Deceased</option>
      </SearchSelect>
      <SearchSelect aria-label="App account" value={filters.account} onChange={f("account")}>
        <option value="">With or without the app</option>
        <option value="true">Has an app account</option>
        <option value="false">No app account</option>
      </SearchSelect>
      {households.length ? (
        <SearchSelect aria-label="Household" value={filters.household} onChange={f("household")}>
          <option value="">Any household</option>
          {households.map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
        </SearchSelect>
      ) : null}
    </div>
  );
}

function PersonPanel({ p, ov, run }: { p: Profile; ov: Overview; run: Run }) {
  const me = p.is_me;
  const router = useRouter();

  function verifyRel(r: Rel, decision: string) {
    if (!decision.includes("reject")) {
      void run(() => act("verify", { kind: "relationship", id: r.id, decision, note: "" }), "Updated.");
      return;
    }
    void askForm({
      title: "Reject this relationship",
      submitLabel: "Reject",
      destructive: true,
      fields: [{ name: "note", label: "Reason", type: "textarea", required: true }],
      onSubmit: (v) => run(() => act("verify", { kind: "relationship", id: r.id, decision, note: text(v, "note") }), "Updated.", true),
    });
  }

  function editMine() {
    const current: Record<string, string> = { occupation: p.occupation || "", residence_town: p.residence_town || "", nationality: p.nationality || "" };
    void askForm({
      title: "Edit my details",
      submitLabel: "Save",
      fields: Object.keys(current).map((k): FieldSpec => ({ name: k, label: labelFor(k), type: "text", defaultValue: current[k] })),
      onSubmit: (v) => {
        const changed = Object.fromEntries(Object.keys(current).filter((k) => text(v, k) !== current[k]).map((k) => [k, text(v, k)]));
        return run(() => act("profile-update", changed), "Profile saved.", true);
      },
    });
  }

  function addName() {
    void askForm({
      title: "Add another name",
      submitLabel: "Add name",
      fields: [
        { name: "name", label: "Name they are known by", type: "text", required: true },
        { name: "name_type", label: "Kind of name", type: "select", required: true, defaultValue: "alias", options: opts(["alias", "historical", "nickname", "maiden", "other"]) },
      ],
      onSubmit: (v) => run(() => act("name-add", { person_id: p.id, name: text(v, "name"), name_type: text(v, "name_type") }), "Name added.", true),
    });
  }

  async function suggestCorrection() {
    // A legal-name correction needs a document to be approved, so one can be attached here.
    let docs: { value: string; label: string }[] = [];
    try {
      const list = await apiFetch<{ id: string; title?: string }[]>("/documents/", { method: "GET", ...ctx() });
      docs = Array.isArray(list) ? list.map((d) => ({ value: d.id, label: d.title || d.id })) : [];
    } catch {
      docs = [];
    }
    void askForm({
      title: "Suggest a correction",
      intro: "A member manager reviews it. The current value stays until then.",
      submitLabel: "Submit correction",
      fields: [
        { name: "field", label: "Which detail is wrong", type: "select", required: true, options: opts(CORRECTABLE) },
        { name: "value", label: "What it should be", type: "text", required: true, when: (v) => !isDateField(v) && v.field !== "gender" },
        { name: "value_date", label: "What it should be", type: "date", required: true, min: PEOPLE_DATE_MIN, max: today(), when: isDateField },
        { name: "value_gender", label: "What it should be", type: "select", required: true, options: GENDERS, when: (v) => v.field === "gender" },
        { name: "reason", label: "Why", type: "textarea", required: true, help: "At least 10 characters." },
        { name: "source", label: "Source", type: "text", help: "For example, a birth certificate." },
        ...(docs.length ? [{ name: "document_id", label: "Document", type: "select" as const, placeholder: "None", options: docs,
          help: "A change to the legal name or date of birth needs one before it can be approved." }] : []),
      ],
      onSubmit: (v) =>
        run(() => act("correction-submit", { person_id: p.id, field: text(v, "field"), new_value: text(v, isDateField(v) ? "value_date" : v.field === "gender" ? "value_gender" : "value"), reason: atLeast(text(v, "reason"), 10), source: text(v, "source"), document_id: text(v, "document_id") || undefined }), "Correction submitted.", true),
    });
  }

  function recordRelationship() {
    void askForm({
      title: `Record a relationship for ${p.display_name}`,
      submitLabel: "Record",
      fields: [
        { name: "other", label: "Who", type: "person", valueKey: "person_id", includeDeceased: true, required: true },
        {
          name: "choice", label: "How they're related", type: "custom", required: true, when: (v) => Boolean(text(v, "other")),
          render: (value, onChange, v) => (
            <RelationshipField subject={{ id: text(v, "other") }} anchor={{ name: p.display_name }}
              types={ov.relationship_types.filter((t) => t !== "custom")} value={value} onChange={onChange} />
          ),
        },
        { name: "source", label: "Source", type: "text" },
      ],
      onSubmit: (v) => {
        const choice = text(v, "choice");
        return run(() => call("/relationships/", "POST", { ...relationshipEnds(choice, text(v, "other"), p.id), relationship_type: choiceType(choice), source_notes: text(v, "source") }), "Relationship recorded.", true);
      },
    });
  }

  function evidence(kind: "relationship" | "life_event", id: string) {
    void askForm({
      title: "Add evidence",
      submitLabel: "Add evidence",
      fields: [{ name: "source", label: "Source", type: "textarea", required: true, help: "A document, a register, or who told you." }],
      onSubmit: (v) => run(() => act("evidence-add", { kind, id, source: text(v, "source") }), "Evidence added.", true),
    });
  }

  function dispute(r: Rel) {
    void askForm({
      title: "Dispute this relationship",
      submitLabel: "Mark disputed",
      fields: [{ name: "reason", label: "Why is it wrong", type: "textarea", required: true, help: "At least 10 characters." }],
      onSubmit: (v) => run(() => act("dispute", { kind: "relationship", id: r.id, reason: atLeast(text(v, "reason"), 10) }), "Marked as disputed.", true),
    });
  }

  function correctRel(r: Rel) {
    void askForm({
      title: "Correct this relationship",
      intro: "The old record is kept.",
      submitLabel: "Correct",
      fields: [
        {
          name: "choice", label: "How they're related", type: "custom", required: true, defaultValue: `${r.relationship_type}:from`,
          render: (value, onChange, v) => (
            <RelationshipField subject={{ name: r.from_person_name }} anchor={{ name: r.to_person_name }} types={ov.relationship_types}
              value={value} onChange={onChange} customLabel={text(v, "custom_label")} />
          ),
        },
        { name: "custom_label", label: "Name it", type: "text", required: true, defaultValue: r.custom_label || "", when: (v) => choiceType(text(v, "choice")) === "custom" },
        { name: "reason", label: "Reason", type: "textarea", required: true, help: "At least 10 characters." },
      ],
      onSubmit: (v) => {
        const type = choiceType(text(v, "choice"));
        const changes = { ...relationshipEnds(text(v, "choice"), r.from_person_id, r.to_person_id), relationship_type: type, custom_label: type === "custom" ? text(v, "custom_label") : "" };
        return run(() => act("relationship-correct", { id: r.id, changes, reason: atLeast(text(v, "reason"), 10) }), "Corrected; the old record is kept.", true);
      },
    });
  }

  function removeRel(r: Rel) {
    void askForm({
      title: "Remove this relationship",
      intro: `${r.from_person_name} and ${r.to_person_name} are no longer linked this way. Both people stay.`,
      submitLabel: "Remove",
      destructive: true,
      fields: [{ name: "reason", label: "Reason", type: "textarea", required: true, help: "At least 5 characters." }],
      onSubmit: (v) => run(() => act("relationship-remove", { id: r.id, reason: atLeast(text(v, "reason"), 5) }), "Relationship removed.", true),
    });
  }

  function setStatus(s: string) {
    const m = p.membership!;
    if (s === "active") {
      // Say what the server really recorded: approving someone who has died records them as deceased.
      void run(() => call(`/members/${m.id}/status/`, "POST", { status: s, reason: "" }),
        p.is_deceased ? "Approved, and recorded as deceased." : "Membership is now active.");
      return;
    }
    void askForm({
      title: `Mark ${labelFor(s).toLowerCase()}`,
      submitLabel: `Mark ${labelFor(s).toLowerCase()}`,
      destructive: s !== "inactive",
      fields: [
        { name: "reason", label: s === "deceased" ? "What happened, and how you know" : "Reason", type: "textarea", required: true },
        { name: "dod", label: "Date of death, if known", type: "date", min: PEOPLE_DATE_MIN, max: today(), hidden: s !== "deceased" },
      ],
      onSubmit: (v) =>
        run(
          () => call(`/members/${m.id}/status/`, "POST", { status: s, reason: text(v, "reason"), date_of_death: text(v, "dod") || undefined }),
          // A living member's death needs a second person or a family vote.
          s === "deceased"
            ? "Reported. It takes effect once a second family member confirms it, or a family vote passes."
            : `Membership is now ${s}.`,
          true,
        ),
    });
  }

  function familyRole() {
    const m = p.membership!;
    void askForm({
      title: "Family role",
      submitLabel: "Save",
      fields: [{ name: "role", label: "Role", type: "text", defaultValue: m.family_role, help: "Descriptive only, for example elder. It grants nothing." }],
      onSubmit: (v) => run(() => act("membership-details", { id: m.id, family_role: text(v, "role") }), "Role saved.", true),
    });
  }

  // Only the changes the server allows from the current status (families/services.py TRANSITIONS).
  const allowed: Record<string, string[]> = {
    pending: ["active", "deceased", "archived"],
    active: ["inactive", "suspended", "deceased", "archived"],
    inactive: ["active", "deceased", "archived"],
    suspended: ["active", "inactive", "deceased", "archived"],
    deceased: ["archived"],
    archived: [],
  };
  const statusActions = ov.can.manage && p.membership && !me
    ? (allowed[p.membership.status] || []).filter((s) => !(p.is_deceased && (s === "active" || s === "inactive" || s === "suspended")))
    : [];

  return (
    <article aria-label={`Profile of ${p.display_name}`} className="profile">
      <DetailHeader
        title={<>{p.has_photo ? <PersonPhoto personId={p.id} size={48} /> : null}{p.display_name}{p.is_deceased ? <span className="muted"> †</span> : null}</>}
        subtitle={[p.legal_name !== p.display_name ? p.legal_name : null, p.membership?.branch, p.membership?.family_role].filter(Boolean).join(" · ") || undefined}
        status={p.membership?.needs_confirmation ? "to confirm" : p.membership && p.membership.status !== "active" ? p.membership.status : null}
        primary={me ? <Button type="button" variant="secondary" onClick={editMine}>Edit my details</Button> : null}
        menu={
          <ActionMenu
            actions={[
              {
                label: "Confirm this person",
                onSelect: () => void run(() => act("person-confirm", { person_id: p.id }), `${p.display_name} confirmed.`),
                hidden: !p.membership?.can_confirm,
              },
              { label: "Record a relationship", onSelect: recordRelationship },
              { label: "Add another name", onSelect: addName },
              { label: "Suggest a correction", onSelect: suggestCorrection },
              {
                label: "Give them an account",
                onSelect: () => router.push(`/command-centre/console?person=${p.id}`),
                hidden: !(ov.can.manage && p.membership?.status === "active" && !p.has_account && !p.is_deceased),
              },
              { label: "Family role", onSelect: familyRole, hidden: !(ov.can.manage && p.membership && !me) },
              ...statusActions.map((s) => ({
                label: s === "active" ? (p.membership!.status === "pending" ? "Approve membership" : "Reactivate") : `Mark ${labelFor(s).toLowerCase()}`,
                destructive: ["suspended", "deceased", "archived"].includes(s),
                onSelect: () => setStatus(s),
              })),
            ]}
          />
        }
      />

      {p.membership?.needs_confirmation ? (
        <Notice>
          Added by {p.membership.added_by}. {p.membership.can_confirm ? "Confirm them from the menu, or suggest a correction." : "Someone else in the family has to confirm them."}
        </Notice>
      ) : null}

      <Split label="Profile">
        <Part label="Details">
          <dl className="profile-facts">
            {FIELDS.map((f) => {
              const hidden = p.hidden.includes(f);
              const value = p[f as keyof Profile] as string | null;
              return (
                <div key={f}>
                  <dt>{labelFor(f)}</dt>
                  <dd>
                    {hidden ? (
                      <span className="muted"><Lock size={12} aria-hidden="true" /> Private</span>
                    ) : f === "date_of_birth" && value ? (
                      <>{formatDate(value)}{p.birth_date_precision !== "exact" ? <span className="muted small"> ({p.birth_date_precision})</span> : null}</>
                    ) : value || <span className="muted">Not recorded</span>}
                    {me && p.privacy ? (
                      <button
                        type="button"
                        className="privacy-toggle"
                        aria-label={`Make ${labelFor(f)} ${p.privacy[f] === "family" ? "private" : "visible to family"}`}
                        onClick={() => run(() => act("profile-update", { privacy: { [f]: p.privacy![f] === "family" ? "private" : "family" } }), "Privacy updated.")}
                      >
                        {p.privacy[f] === "family" ? "Family can see" : "Only you"}
                      </button>
                    ) : null}
                  </dd>
                </div>
              );
            })}
            {me && p.has_birth_date && typeof p.birthday_on_calendar === "boolean" ? (
              <div>
                <dt>Birthdays calendar</dt>
                <dd>
                  {p.birthday_on_calendar ? "Day and month shown" : "Not shown"}
                  <button
                    type="button"
                    className="privacy-toggle"
                    aria-label={p.birthday_on_calendar ? "Take my birthday off the Birthdays calendar" : "Put my birthday on the Birthdays calendar"}
                    onClick={() => run(() => act("profile-update", { birthday_on_calendar: !p.birthday_on_calendar }), "Birthdays calendar updated.")}
                  >
                    {p.birthday_on_calendar ? "Take off" : "Put on"}
                  </button>
                </dd>
              </div>
            ) : null}
            {p.is_deceased ? (
              <div>
                <dt>Died</dt>
                <dd>{p.date_of_death ? formatDate(p.date_of_death) : <span className="muted">Date unknown</span>}</dd>
              </div>
            ) : null}
            <div>
              <dt>Record</dt>
              <dd className="muted small">{p.public_id}</dd>
            </div>
          </dl>
          {p.name_variations.length ? <p className="muted small">Also known as {p.name_variations.map((v) => `${v.name} (${v.name_type})`).join(", ")}</p> : null}

          {ov.can.manage && p.membership && !me ? (
            <div className="inline-setting">
              <label htmlFor="assign-branch" className="muted small">Branch</label>
              <SearchSelect id="assign-branch" value={p.membership.branch_id || ""} onChange={(e) => void run(() => act("membership-details", { id: p.membership!.id, branch_id: e.target.value || null }), "Branch saved.")}>
                <option value="">No branch</option>
                {ov.branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              </SearchSelect>
            </div>
          ) : null}
        </Part>

        <Part label="Family">
          <DetailSection title="Family" isEmpty={!p.close_family?.length} empty="No close family recorded.">
            <ul className="plain-list">
              {(p.close_family || []).map((x) => (
                <li key={`${x.group}-${x.person_id}`}>
                  <span>{x.name}</span>
                  <span className="muted small">{x.is.charAt(0).toUpperCase() + x.is.slice(1)}{x.detail ? ` · ${x.detail}` : ""}</span>
                </li>
              ))}
            </ul>
          </DetailSection>
        </Part>

        <Part label="Relationships">
          <DetailSection
            title="Relationships"
            isEmpty={!p.relationships.length}
            empty="None recorded."
            action={<Button type="button" size="small" variant="quiet" onClick={recordRelationship}>Record</Button>}
          >
            <ul className="plain-list">
              {p.relationships.filter((r) => r.verification_status !== "corrected").map((r) => (
                <li key={r.id} aria-label={`Relationship ${r.from_person_name} ${r.relationship_type} ${r.to_person_name}`}>
                  <span>
                    {r.from_person_name} is {r.to_person_name}&apos;s <strong>{describeChoice(`${r.relationship_type}:from`, r.custom_label)?.subjectIs || labelFor(r.relationship_type).toLowerCase()}</strong>
                    {r.dispute_reason ? <span className="muted small block">Disputed: {r.dispute_reason}</span> : null}
                  </span>
                  <span className="cluster">
                    {r.sensitive ? <span className="badge">Sensitive</span> : null}
                    <Status tone={statusTone(r.verification_status)}>{labelFor(r.verification_status)}</Status>
                    <ActionMenu
                      label={`Actions for this relationship`}
                      actions={[
                        { label: "Add evidence", onSelect: () => evidence("relationship", r.id) },
                        { label: "Correct", onSelect: () => correctRel(r) },
                        { label: "Verify", hidden: !(ov.can.verify && r.verification_status !== "disputed" && r.recorded_by !== getUsername()), onSelect: () => verifyRel(r, "verify") },
                        { label: "Uphold", hidden: !(ov.can.verify && r.verification_status === "disputed"), onSelect: () => verifyRel(r, "resolve_verified") },
                        { label: "Reject", destructive: true, hidden: !(ov.can.verify && r.verification_status === "disputed"), onSelect: () => verifyRel(r, "resolve_rejected") },
                        { label: "Dispute", destructive: true, hidden: r.verification_status === "disputed", onSelect: () => dispute(r) },
                        { label: "Remove", destructive: true, hidden: !(ov.can.verify || (r.recorded_by === getUsername() && r.verification_status !== "verified" && !r.sensitive)), onSelect: () => removeRel(r) },
                      ]}
                    />
                  </span>
                </li>
              ))}
            </ul>
          </DetailSection>
        </Part>

        <Part label="Life events">
          <DetailSection title="Life events" isEmpty={!p.life_events.length} empty="None recorded.">
            <ol className="timeline">
              {p.life_events.map((e) => (
                <li key={e.id} className="timeline-item">
                  <span className="timeline-body">
                    <span className="timeline-title">{e.title}</span>
                    <span className="timeline-meta">
                      {yearOf(e.occurred_on, e.date_precision)} · {labelFor(e.custom_label || e.event_type)} · {labelFor(e.privacy)} · {labelFor(e.verification_status)}
                    </span>
                  </span>
                </li>
              ))}
            </ol>
          </DetailSection>
        </Part>

        {p.corrections.length || p.membership_history?.length ? <Part label="Changes">
          {p.corrections.length ? (
            <DetailSection title="Corrections">
              <ul className="plain-list">
                {p.corrections.map((c) => (
                  <li key={c.id}>
                    <span>
                      {labelFor(c.field)}: “{c.old_value}” to “{c.new_value}”
                      <span className="muted small block">{c.reason}</span>
                    </span>
                    <Status tone={statusTone(c.status)}>{labelFor(c.status)}</Status>
                  </li>
                ))}
              </ul>
            </DetailSection>
          ) : null}

          {p.membership_history?.length ? (
            <DetailSection title="Membership history">
              <ol className="timeline">
                {p.membership_history.map((h, i) => (
                  <li key={i} className="timeline-item">
                    <span className="timeline-body">
                      <span className="timeline-title">{labelFor(h.event)}{h.from ? `: ${labelFor(h.from)} to ${labelFor(h.to)}` : h.to ? `: ${labelFor(h.to)}` : ""}</span>
                      <span className="timeline-meta">{formatDate(h.at)}{h.by ? ` · ${h.by}` : ""}{h.reason ? ` · ${h.reason}` : ""}</span>
                    </span>
                  </li>
                ))}
              </ol>
            </DetailSection>
          ) : null}
        </Part> : null}
        {/* Documents on this record; hidden when not allowed. */}
        <Part label="Documents">
          <RecordDocuments recordType="Person" recordId={p.id} />
        </Part>
      </Split>
    </article>
  );
}

function Tree({ ov, rows, open }: { ov: Overview; rows: Row[]; open: (id: string) => void }) {
  const [data, setData] = useState<TreeData | null>(null);
  const [branch, setBranch] = useState("");
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [path, setPath] = useState<string | null>(null);
  const [lineage, setLineage] = useState<{ title: string; people: { name: string; generation: number; relationship_type: string; side: string | null }[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { void Promise.resolve().then(() => call<TreeData>(`/tree/${branch ? `?branch=${branch}` : ""}`)).then(setData).catch(() => setData(null)); }, [branch, rows]); // rows: drawn again after someone is added or linked
  async function findPath() {
    try {
      const r = await call<{ found: boolean; path: { from: string; to: string; to_is: string }[] }>(`/path/?a=${a}&b=${b}`);
      setPath(r.found ? r.path.map((s) => `${s.to} is ${s.from}'s ${s.to_is}`).join(", then ") : "No recorded connection.");
    } catch (e) { setError(msg(e)); }
  }
  async function showLineage(dir: "up" | "down") {
    try {
      const r = await call<{ person: string; people: { name: string; generation: number; relationship_type: string; side: string | null }[] }>(`/lineage/${a}/?direction=${dir}`);
      setLineage({ title: `${dir === "up" ? "Ancestors" : "Descendants"} of ${r.person}`, people: r.people });
    } catch (e) { setError(msg(e)); }
  }
  return (
    <section aria-label="Family tree">
      <div className="section-head">
        <h2 className="sr-only">Family tree</h2>
        <p className="muted small">Choose a person on the tree to open their profile.</p>
        <SearchSelect aria-label="Tree branch" value={branch} onChange={(e) => setBranch(e.target.value)}>
          <option value="">Whole family</option>
          {ov.branches.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
        </SearchSelect>
      </div>
      {!data ? <LoadState label="Loading the tree" /> : data.people.length ? <FamilyTreeCanvas people={data.people} relationships={data.relationships} siblings={data.siblings} open={open} /> : <p className="empty-line">No one is on the tree yet.</p>}

      <section className="section-card tree-tools" aria-label="How are two people related">
        <div className="section-head"><h2>How are two people related?</h2></div>
        <p className="muted small section-lead">Worked out from recorded relationships only. Nothing here is saved or overrides a record.</p>
        {error ? <p className="ui-error" role="alert">{error}</p> : null}
        <div className="form-grid">
          <PersonPicker label="First person" valueKey="person_id" includeDeceased value={a} onChange={setA} />
          <PersonPicker label="Second person" valueKey="person_id" includeDeceased value={b} onChange={setB} />
        </div>
        <div className="cluster">
          <Button type="button" variant="secondary" disabled={!a || !b} onClick={() => void findPath()}>Find the connection</Button>
          <Button type="button" variant="quiet" disabled={!a} onClick={() => void showLineage("up")}>Ancestors of the first</Button>
          <Button type="button" variant="quiet" disabled={!a} onClick={() => void showLineage("down")}>Descendants of the first</Button>
        </div>
        {path ? <p className="answer" aria-label="Connection">{path}</p> : null}
        {lineage ? (
          <div aria-label="Lineage" className="answer">
            <h3>{lineage.title}</h3>
            <ul className="plain-list">
              {lineage.people.map((x, i) => (
                <li key={i}><span>{x.name}</span><span className="muted small">Generation {x.generation}{x.side ? ` · ${x.side}` : ""}</span></li>
              ))}
            </ul>
          </div>
        ) : null}
      </section>
    </section>
  );
}

function Timeline({ ov, run }: { ov: Overview; run: Run }) {
  const [events, setEvents] = useState<LifeEvent[] | null>(null);
  const [person, setPerson] = useState("");
  const load = useCallback(() => call<LifeEvent[]>(`/timeline/${person ? `?person=${person}` : ""}`).then(setEvents).catch(() => setEvents([])), [person]);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);

  function record() {
    void askForm({
      title: "Record a life event",
      submitLabel: "Record event",
      fields: [
        { name: "event_type", label: "Kind of event", type: "select", required: true, defaultValue: "graduation", options: opts(ov.life_event_types) },
        { name: "custom_label", label: "Category name", type: "text", help: "Only for a custom kind." },
        { name: "title", label: "Title", type: "text", required: true },
        { name: "person_id", label: "Who", type: "person", valueKey: "person_id", includeDeceased: true, help: "Leave empty for the whole family." },
        { name: "occurred_on", label: "Date", type: "date", min: PEOPLE_DATE_MIN, max: today() },
        { name: "date_precision", label: "How sure is that date", type: "select", required: true, defaultValue: "exact", options: opts(PRECISION) },
        { name: "privacy", label: "Who can see it", type: "select", required: true, defaultValue: "family", options: opts(["family", "restricted", "private"]) },
        { name: "location", label: "Location", type: "text" },
      ],
      onSubmit: (v) =>
        run(async () => {
          await call("/life-events/", "POST", {
            event_type: text(v, "event_type"), custom_label: text(v, "custom_label"), title: text(v, "title"), occurred_on: text(v, "occurred_on"),
            date_precision: text(v, "date_precision"), location: text(v, "location"), privacy: text(v, "privacy"), person_id: text(v, "person_id") || undefined,
          });
          await load();
        }, "Event recorded.", true),
    });
  }

  return (
    <section aria-label="Timeline">
      <div className="filters">
        <div className="filter-person">
          <PersonPicker label="Whose timeline" valueKey="person_id" includeDeceased value={person} onChange={setPerson} />
        </div>
        <span className="filters-count"><NewButton onClick={record}>Record an event</NewButton></span>
      </div>
      {!events ? <LoadState label="Loading the timeline" /> : events.length ? (
        <LocalPages rows={events} label="Timeline pages">{(page) => (
        <ol className="history">
          {page.map((e) => (
            <li key={e.id} className="history-item" aria-label={`Event ${e.title}`}>
              <span className="history-date">{yearOf(e.occurred_on, e.date_precision)}</span>
              <div className="history-body">
                <p className="history-title">{e.title}</p>
                <p className="muted small">{e.person || "The family"} · {labelFor(e.custom_label || e.event_type)} · {labelFor(e.privacy)}</p>
                <div className="cluster">
                  <Status tone={statusTone(e.verification_status)}>{labelFor(e.verification_status)}</Status>
                  <Button type="button" size="small" variant="quiet" onClick={() => {
                    void askForm({
                      title: "Add evidence",
                      submitLabel: "Add evidence",
                      fields: [{ name: "source", label: "Source", type: "textarea", required: true }],
                      onSubmit: (v) => run(async () => { await act("evidence-add", { kind: "life_event", id: e.id, source: text(v, "source") }); await load(); }, "Evidence added.", true),
                    });
                  }}>Add evidence</Button>
                  {ov.can.verify ? <Button type="button" size="small" variant="quiet" onClick={() => void run(async () => { await act("verify", { kind: "life_event", id: e.id, decision: "verify" }); await load(); }, "Verified.")}>Verify</Button> : null}
                </div>
              </div>
            </li>
          ))}
        </ol>
        )}</LocalPages>
      ) : <p className="empty-line">No events yet.</p>}
    </section>
  );
}

function Archive({ ov, run }: { ov: Overview; run: Run }) {
  const [items, setItems] = useState<Item[] | null>(null);
  const [q, setQ] = useState("");
  const load = useCallback(() => call<Item[]>(`/archive/${q ? `?q=${encodeURIComponent(q)}` : ""}`).then(setItems).catch(() => setItems([])), [q]);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);

  function addItem() {
    const batch = photoBatch();
    let made: string | null = null; // once saved, a retry sends only the photos still waiting
    void askForm({
      title: "Add to the archive",
      submitLabel: "Add item",
      fields: [
        { name: "category", label: "Kind", type: "select", required: true, defaultValue: "photograph", options: opts(ov.archive_categories) },
        { name: "title", label: "Title", type: "text", required: true },
        { name: "description", label: "Caption or description", type: "textarea" },
        { name: "tags", label: "Tags", type: "text", help: "Separated by commas." },
        { name: "date", label: "Date", type: "date", min: PEOPLE_DATE_MIN, max: today() },
        { name: "date_precision", label: "How sure is that date", type: "select", required: true, defaultValue: "exact", options: opts(PRECISION) },
        { name: "person", label: "Who is in it", type: "person", valueKey: "person_id", includeDeceased: true },
        { name: "collection_id", label: "Collection", type: "select", placeholder: "No collection", options: ov.collections.map((c) => ({ value: c.id, label: `${c.name}${c.restricted ? " (restricted)" : ""}` })) },
        { name: "physical_location", label: "Where the original is kept", type: "text" },
        { name: "digitisation_status", label: "Digitisation", type: "select", required: true, defaultValue: "not_applicable", options: opts(ov.digitisation) },
        { name: "photos", label: "Photos", type: "custom", render: () => <PhotoDrop batch={batch} /> },
      ],
      onSubmit: (v) =>
        run(async () => {
          if (!made) made = (await act<{ id: string }>("item-add", {
            category: text(v, "category"), title: text(v, "title"), description: text(v, "description"), tags: text(v, "tags"), date: text(v, "date"),
            date_precision: text(v, "date_precision"), physical_location: text(v, "physical_location"), digitisation_status: text(v, "digitisation_status"),
            collection_id: text(v, "collection_id") || undefined, people_ids: text(v, "person") ? [text(v, "person")] : [],
          })).id;
          await load();
          await sendBatch(batch, "archive", made);
          batch.clear();
        }, "Added to the archive.", true),
    });
  }

  function newCollection() {
    void askForm({
      title: "New collection",
      submitLabel: "Create collection",
      fields: [
        { name: "name", label: "Name", type: "text", required: true },
        { name: "restricted", label: "Restrict it to named people and archive managers", type: "checkbox", hidden: !ov.can.curate },
      ],
      onSubmit: (v) => run(() => act("collection-create", { name: text(v, "name"), restricted: ov.can.curate && v.restricted === true }), "Collection created.", true),
    });
  }

  return (
    <section aria-label="Archive">
      <div className="filters">
        <input aria-label="Search the archive" placeholder="Search titles, descriptions, transcripts" className="wide" value={q} onChange={(e) => setQ(e.target.value)} />
        <span className="filters-count cluster">
          <Button type="button" variant="quiet" onClick={newCollection}>New collection</Button>
          <NewButton onClick={addItem}>Add an item</NewButton>
        </span>
      </div>
      {!items ? <LoadState label="Loading the archive" /> : items.length ? (
        <LocalPages rows={items} label="Archive pages">{(page) => (
        <ul className="archive-grid">
          {page.map((i) => (
            <li key={i.id} className="archive-item" aria-label={`Archive item ${i.title}`}>
              <p className="archive-kind">{labelFor(i.category)}{i.restricted ? <> · <Lock size={11} aria-hidden="true" /> Restricted</> : null}</p>
              <p className="archive-title">{i.title}</p>
              {i.description ? <p className="archive-desc">{i.description}</p> : null}
              <p className="muted small">
                {i.date ? yearOf(i.date, i.date_precision === "exact" ? "exact" : "year") : i.date_text || "Undated"}
                {i.collection ? ` · ${i.collection}` : ""}
                {i.people.length ? ` · ${i.people.map((p) => p.name).join(", ")}` : ""}
              </p>
              <PhotoStrip kind="archive" recordId={i.id} photos={i.photos} canEdit={i.can_edit} onChanged={() => void load()} />
              {i.tags.length ? <p className="archive-tags">{i.tags.map((t) => <span key={t} className="badge">{t}</span>)}</p> : null}
              <p className="muted small">
                {labelFor(i.digitisation_status)}{i.physical_location ? ` · Original: ${i.physical_location}` : ""}{i.contributor ? ` · From ${i.contributor}` : ""}
                {i.pending_restriction ? " · Restriction requested" : ""}
              </p>
              <div className="cluster archive-actions">
                {i.can_edit ? <Button type="button" size="small" variant="quiet" onClick={() => {
                  void askForm({
                    title: "Edit title",
                    intro: "The earlier version is kept.",
                    submitLabel: "Save",
                    fields: [{ name: "title", label: "Title", type: "text", required: true, defaultValue: i.title }],
                    onSubmit: (v) => run(async () => { await act("item-edit", { id: i.id, changes: { title: text(v, "title") } }); await load(); }, "Saved; the earlier version is kept.", true),
                  });
                }}>Edit</Button> : null}
                <Button type="button" size="small" variant="quiet" onClick={() => {
                  void askForm({
                    title: "Ask to restrict this item",
                    intro: "It is restricted while an archive manager reviews your request.",
                    submitLabel: "Ask to restrict",
                    fields: [{ name: "reason", label: "Why", type: "textarea", required: true, help: "At least 10 characters." }],
                    onSubmit: (v) => run(async () => { await act("item-restrict", { id: i.id, reason: atLeast(text(v, "reason"), 10) }); await load(); }, "Restricted while an archive manager reviews it.", true),
                  });
                }}>Ask to restrict</Button>
              </div>
            </li>
          ))}
        </ul>
        )}</LocalPages>
      ) : <p className="empty-line">{q.trim() ? "Nothing in the archive matches that." : "Nothing in the archive yet."}</p>}
    </section>
  );
}

function Stories({ run }: { run: Run }) {
  const [person, setPerson] = useState("");
  const [accounts, setAccounts] = useState<Account[]>([]);
  const load = useCallback(() => (person ? call<Account[]>(`/accounts/?person=${person}`).then(setAccounts).catch(() => setAccounts([])) : Promise.resolve(setAccounts([]))), [person]);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);

  function tell() {
    const batch = photoBatch();
    let made: string | null = null; // once saved, a retry sends only the photos still waiting
    void askForm({
      title: "Tell a story",
      submitLabel: "Save story",
      fields: [
        { name: "title", label: "Title", type: "text", required: true },
        { name: "text", label: "The account", type: "textarea", required: true },
        { name: "narrator", label: "Told by", type: "text", help: "If not you." },
        { name: "source", label: "Source", type: "text" },
        { name: "photos", label: "Photos", type: "custom", render: () => <PhotoDrop batch={batch} /> },
      ],
      onSubmit: (v) =>
        run(async () => {
          if (!made) made = (await act<{ id: string }>("account-add", { title: text(v, "title"), text: text(v, "text"), narrator: text(v, "narrator"), source: text(v, "source"), person_id: person })).id;
          await load();
          await sendBatch(batch, "accounts", made);
          batch.clear();
        }, "Story saved.", true),
    });
  }

  function addNote(a: Account) {
    void askForm({
      title: "Add a note",
      intro: "Kept alongside the account, never replacing it.",
      submitLabel: "Add note",
      fields: [
        { name: "kind", label: "Kind of note", type: "select", required: true, defaultValue: "context", options: [{ value: "context", label: "Context" }, { value: "correction", label: "Correction" }] },
        { name: "text", label: "Note", type: "textarea", required: true },
      ],
      onSubmit: (v) => run(async () => { await act("account-note", { id: a.id, kind: text(v, "kind"), text: text(v, "text") }); await load(); }, "Note added.", true),
    });
  }

  return (
    <section aria-label="Stories">
      <p className="muted section-lead">Different memories of the same person or event are kept side by side, each with who told it.</p>
      <div className="filters">
        <div className="filter-person">
          <PersonPicker label="Stories about" valueKey="person_id" includeDeceased value={person} onChange={setPerson} />
        </div>
        {person ? <span className="filters-count"><NewButton onClick={tell}>Tell a story</NewButton></span> : null}
      </div>
      {!person ? <p className="empty-line">Choose someone to read and tell their stories.</p> : accounts.length ? (
        <div className="stories">
          {accounts.map((a) => (
            <article key={a.id} className="story" aria-label={`Account ${a.title}`}>
              <h3 className="story-title">{a.title}</h3>
              <p className="story-text">{a.text}</p>
              <PhotoStrip kind="accounts" recordId={a.id} photos={a.photos} canEdit={a.can_edit} onChanged={() => void load()} />
              <p className="muted small">{a.narrator ? `Told by ${a.narrator} · ` : ""}Recorded by {a.contributor}{a.source ? ` · ${a.source}` : ""}</p>
              {a.notes.length ? (
                <ul className="story-notes">
                  {a.notes.map((n, i) => <li key={i}><strong>{labelFor(n.kind)}</strong> {n.text} <span className="muted">({n.author})</span></li>)}
                </ul>
              ) : null}
              <Button type="button" size="small" variant="quiet" onClick={() => addNote(a)}>Add a note</Button>
            </article>
          ))}
        </div>
      ) : <p className="empty-line">No stories about them yet.</p>}
    </section>
  );
}

function Review({ ov, run }: { ov: Overview; run: Run }) {
  const [preview, setPreview] = useState<Preview | null>(null);
  const [matches, setMatches] = useState<Record<string, string>>({});
  async function upload(file: File) {
    const { token, familyGroupId } = ctx();
    const body = new FormData();
    body.append("file", file);
    const r = await authFetch(`${API_BASE}/families/import/gedcom/`, { method: "POST", body, headers: { "X-Family-Group-Id": familyGroupId || "" } });
    const data = await r.json();
    if (!r.ok) throw new Error(data.error?.message || "Import failed");
    setPreview(data);
    setMatches({});
  }

  function withReason(title: string, label: string, submit: string, fn: (note: string) => Promise<unknown>, done: string, destructive = false) {
    void askForm({
      title, submitLabel: submit, destructive,
      fields: [{ name: "note", label, type: "textarea", required: true }],
      onSubmit: (v) => run(() => fn(text(v, "note")), done, true),
    });
  }

  async function proposeMerge() {
    let people: { value: string; label: string }[];
    try {
      people = (await call<Row[]>("/members/")).map((r) => ({ value: r.public_id, label: `${r.display_name}${r.generation ? ` · generation ${r.generation}` : ""} · ${r.public_id}` }));
    } catch (e) {
      void run(() => Promise.reject(e));
      return;
    }
    void askForm({
      title: "Propose a merge",
      intro: "Another member manager must approve it.",
      submitLabel: "Propose merge",
      fields: [
        { name: "keep", label: "The record to keep", type: "select", required: true, options: people },
        { name: "duplicate", label: "The duplicate", type: "select", required: true, options: people },
        { name: "reason", label: "Why they are the same person", type: "textarea", required: true, help: "At least 10 characters." },
      ],
      onSubmit: (v) => run(() => act("merge-propose", { keep: text(v, "keep"), duplicate: text(v, "duplicate"), reason: atLeast(text(v, "reason"), 10) }), "Merge proposed; another member manager must approve it.", true),
    });
  }

  const empties = [
    ov.pending_members && !ov.pending_members.length ? "New people" : null,
    ov.corrections && !ov.corrections.length ? "Corrections" : null,
    ov.verification_queue && !(ov.verification_queue.relationships.length + ov.verification_queue.life_events.length) ? "Verification" : null,
    ov.restriction_requests && !ov.restriction_requests.length ? "Restriction requests" : null,
  ].filter(Boolean) as string[];

  return (
    <section aria-label="Review" className="review">
      {empties.length ? <p className="muted review-empty">Nothing waiting in {empties.join(", ").toLowerCase()}.</p> : null}
      <Split label="Review" kind="pill">
        {ov.pending_members?.length ? (
          <Part label="New people" count={ov.pending_members.length}>
            <section className="section-card">
              <div className="section-head"><h2>New people waiting <span className="section-count num">{ov.pending_members.length || ""}</span></h2></div>
              {ov.pending_members.length ? (
                <ul className="plain-list">
                  {ov.pending_members.map((m) => (
                    <li key={m.membership_id} aria-label={`Pending ${m.name}`}>
                      <span>{m.name} <span className="muted small">from {m.requested_by}</span></span>
                      <span className="cluster">
                        <Button type="button" size="small" variant="secondary" onClick={() => void run(() => call(`/members/${m.membership_id}/status/`, "POST", { status: "active" }), `${m.name} approved.`)}>Approve</Button>
                        <Button type="button" size="small" variant="quiet" onClick={() => withReason("Decline", "Reason for not accepting", "Decline", (r) => call(`/members/${m.membership_id}/status/`, "POST", { status: "archived", reason: r }), "Not accepted.", true)}>Decline</Button>
                      </span>
                    </li>
                  ))}
                </ul>
              ) : <p className="empty-line">Nobody waiting.</p>}
            </section>
          </Part>
        ) : null}
        {ov.corrections?.length ? (
          <Part label="Corrections" count={ov.corrections.length}>
            <section className="section-card">
              <div className="section-head"><h2>Corrections <span className="section-count num">{ov.corrections.length || ""}</span></h2></div>
              {ov.corrections.length ? (
                <ul className="plain-list">
                  {ov.corrections.map((c) => (
                    <li key={c.id} aria-label={`Correction ${c.person} ${c.field}`}>
                      <span>
                        {c.person}: {labelFor(c.field)} “{c.old_value}” to “{c.new_value}”
                        <span className="muted small block">{c.reason} · from {c.submitted_by}</span>
                      </span>
                      <span className="cluster">
                        <Button type="button" size="small" variant="secondary" onClick={() => void run(() => act("correction-review", { id: c.id, approve: true }), "Correction applied.")}>Apply</Button>
                        <Button type="button" size="small" variant="quiet" onClick={() => withReason("Reject correction", "Reason", "Reject", (n) => act("correction-review", { id: c.id, approve: false, note: n }), "Correction rejected.", true)}>Reject</Button>
                      </span>
                    </li>
                  ))}
                </ul>
              ) : <p className="empty-line">None waiting.</p>}
            </section>
          </Part>
        ) : null}
        {ov.my_corrections?.length ? (
          <Part label="Your corrections">
            <section className="section-card">
              <div className="section-head"><h2>Your corrections <span className="section-count num">{ov.my_corrections.length}</span></h2></div>
              <ul className="plain-list">
                {ov.my_corrections.map((c) => (
                  <li key={c.id} aria-label={`Your correction ${c.person} ${c.field}`}>
                    <span>
                      {c.person}: {labelFor(c.field)} “{c.old_value}” to “{c.new_value}”
                      <span className="muted small block">Waiting for someone else: a family verifier reviews corrections you send.</span>
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          </Part>
        ) : null}
        {ov.verification_queue && ov.verification_queue.relationships.length + ov.verification_queue.life_events.length ? (
          <Part label="To verify" count={ov.verification_queue.relationships.length + ov.verification_queue.life_events.length}>
            <section className="section-card">
              <div className="section-head"><h2>Waiting for verification</h2></div>
              {ov.verification_queue.relationships.length + ov.verification_queue.life_events.length ? (
                <ul className="plain-list">
                  {ov.verification_queue.relationships.map((r) => (
                    <li key={r.id}>
                      <span>{r.from_person_name} to {r.to_person_name} <span className="muted small">({labelFor(r.relationship_type)})</span></span>
                      <span className="cluster">
                        <Status tone={statusTone(r.verification_status)}>{labelFor(r.verification_status)}</Status>
                        {r.verification_status === "disputed" ? (
                          <>
                            <Button type="button" size="small" variant="secondary" onClick={() => void run(() => act("verify", { kind: "relationship", id: r.id, decision: "resolve_verified" }), "Upheld.")}>Uphold</Button>
                            <Button type="button" size="small" variant="quiet" onClick={() => withReason("Reject relationship", "Reason", "Reject", (n) => act("verify", { kind: "relationship", id: r.id, decision: "resolve_rejected", note: n }), "Rejected.", true)}>Reject</Button>
                          </>
                        ) : (
                          <>
                            <Button type="button" size="small" variant="secondary" onClick={() => void run(() => act("verify", { kind: "relationship", id: r.id, decision: "verify" }), "Verified.")}>Verify</Button>
                            <Button type="button" size="small" variant="quiet" onClick={() => withReason("Reject relationship", "Reason", "Reject", (n) => act("verify", { kind: "relationship", id: r.id, decision: "reject", note: n }), "Rejected.", true)}>Reject</Button>
                          </>
                        )}
                      </span>
                    </li>
                  ))}
                  {ov.verification_queue.life_events.map((e) => (
                    <li key={e.id}>
                      <span>{e.title}{e.person ? <span className="muted small"> · {e.person}</span> : null}</span>
                      <span className="cluster">
                        <Status tone={statusTone(e.verification_status)}>{labelFor(e.verification_status)}</Status>
                        {e.recorded_by !== getUsername() ? (e.verification_status === "disputed" ? (
                          <>
                            <Button type="button" size="small" variant="secondary" onClick={() => void run(() => act("verify", { kind: "life_event", id: e.id, decision: "resolve_verified" }), "Upheld.")}>Uphold</Button>
                            <Button type="button" size="small" variant="quiet" onClick={() => withReason("Reject life event", "Reason", "Reject", (n) => act("verify", { kind: "life_event", id: e.id, decision: "resolve_rejected", note: n }), "Rejected.", true)}>Reject</Button>
                          </>
                        ) : (
                          <>
                            <Button type="button" size="small" variant="secondary" onClick={() => void run(() => act("verify", { kind: "life_event", id: e.id, decision: "verify" }), "Verified.")}>Verify</Button>
                            <Button type="button" size="small" variant="quiet" onClick={() => withReason("Reject life event", "Reason", "Reject", (n) => act("verify", { kind: "life_event", id: e.id, decision: "reject", note: n }), "Rejected.", true)}>Reject</Button>
                          </>
                        )) : <span className="muted small">You recorded it</span>}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : <p className="empty-line">Nothing waiting.</p>}
            </section>
          </Part>
        ) : null}
        {ov.restriction_requests?.length ? (
          <Part label="Restrictions" count={ov.restriction_requests.length}>
            <section className="section-card">
              <div className="section-head"><h2>Restriction requests</h2></div>
              {ov.restriction_requests.length ? (
                <ul className="plain-list">
                  {ov.restriction_requests.map((r) => (
                    <li key={r.id}>
                      <span>{r.item}<span className="muted small block">{r.reason} ({r.requested_by})</span></span>
                      <span className="cluster">
                        <Button type="button" size="small" variant="secondary" onClick={() => withReason("Uphold restriction", "Note", "Uphold", (n) => act("restriction-decide", { id: r.id, uphold: true, note: n }), "Restriction upheld.")}>Uphold</Button>
                        <Button type="button" size="small" variant="quiet" onClick={() => withReason("Lift restriction", "Why lift it", "Lift", (n) => act("restriction-decide", { id: r.id, uphold: false, note: n }), "Restriction lifted.")}>Lift</Button>
                      </span>
                    </li>
                  ))}
                </ul>
              ) : <p className="empty-line">None.</p>}
            </section>
          </Part>
        ) : null}
        {ov.merges ? (
            <Part label="Duplicates">
              <section className="section-card">
                <div className="section-head">
                  <h2>Duplicate records</h2>
                  <Button type="button" size="small" variant="secondary" onClick={proposeMerge}>Propose a merge</Button>
                </div>
                {ov.merges.length ? (
                  <ul className="plain-list">
                    {ov.merges.map((m) => (
                      <li key={m.id}>
                        <span>{m.duplicate} ({m.duplicate_id}) into {m.keep} ({m.keep_id})<span className="muted small block">{m.reason} ({m.proposed_by})</span></span>
                        <span className="cluster">
                          <Status tone={statusTone(m.status)}>{labelFor(m.status)}</Status>
                          {m.status === "proposed" && m.proposed_by === getUsername() ? (
                            <Button type="button" size="small" variant="quiet" onClick={() => void run(() => act("merge-withdraw", { id: m.id }), "Merge withdrawn.")}>Withdraw</Button>
                          ) : m.status === "proposed" ? (
                            <>
                              <Button type="button" size="small" variant="secondary" onClick={() => void run(() => act("merge-decide", { id: m.id, approve: true }), "Merged.")}>Approve</Button>
                              <Button type="button" size="small" variant="quiet" onClick={() => withReason("Reject merge", "Reason", "Reject", (n) => act("merge-decide", { id: m.id, approve: false, note: n }), "Merge rejected.", true)}>Reject</Button>
                            </>
                          ) : null}
                        </span>
                      </li>
                    ))}
                  </ul>
                ) : <p className="empty-line">No merges proposed.</p>}
              </section>
            </Part>
        ) : null}
        {ov.merges ? (
            <Part label="Import a tree">
              <section className="section-card">
                <div className="section-head"><h2>Import a family tree (GEDCOM)</h2></div>
                <label className="ui-field">
                  GEDCOM file
                  <input type="file" accept=".ged,text/plain" onChange={(e) => { const file = e.target.files?.[0]; if (file) void upload(file).catch((err) => void run(() => Promise.reject(err))); }} />
                </label>
                {preview ? (
                  <div aria-label="Import preview">
                    <p>{preview.people.length} people, {preview.families} families{preview.errors.length ? `, ${preview.errors.length} problems` : ""}.</p>
                    {preview.errors.slice(0, 5).map((er, i) => <p key={i} className="muted small">{er}</p>)}
                    <ul className="plain-list">
                      {preview.people.filter((p) => p.candidates.length).map((p) => (
                        <li key={p.xref}>
                          <span>{p.name} {p.born ? `(b. ${p.born})` : ""} may already be recorded</span>
                          <SearchSelect aria-label={`Match for ${p.name}`} value={matches[p.xref] || ""} onChange={(e) => setMatches({ ...matches, [p.xref]: e.target.value })}>
                            <option value="">Choose</option>
                            <option value="new">A different person, add new</option>
                            {p.candidates.map((c) => <option key={c.id} value={c.id}>Same as {c.name}{c.born ? ` (b. ${c.born})` : ""}</option>)}
                          </SearchSelect>
                        </li>
                      ))}
                    </ul>
                    {preview.status === "preview" ? (
                      <Button type="button" onClick={() => void run(async () => setPreview(await act<Preview>("gedcom-apply", { id: preview.id, matches })), "Imported.")}>Apply import</Button>
                    ) : (
                      <p>Imported: {preview.result.created} new, {preview.result.linked} matched, {preview.result.relationships} relationships.</p>
                    )}
                  </div>
                ) : null}
              </section>
            </Part>
        ) : null}
      </Split>
    </section>
  );
}

function FamilySettings({ ov, run }: { ov: Overview; run: Run }) {
  const [f, setF] = useState({ name: ov.family.name, description: ov.family.description, history: ov.family.history, submission_policy: ov.family.submission_policy });
  return (
    <section aria-label="Family settings" className="settings-layout">
      <form className="settings-form" onSubmit={(e) => { e.preventDefault(); void run(() => act("family-update", f), "Family profile saved."); }}>
        <label className="ui-field">Family name<input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
        <label className="ui-field">Description<textarea rows={3} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></label>
        <label className="ui-field">The family&apos;s history<textarea rows={8} value={f.history} onChange={(e) => setF({ ...f, history: e.target.value })} /></label>
        <label className="ui-field">
          New people and corrections from members
          <SearchSelect value={f.submission_policy} onChange={(e) => setF({ ...f, submission_policy: e.target.value })}>
            <option value="approval">Wait for a member manager</option>
            <option value="open">Apply straight away (legal details are always reviewed)</option>
          </SearchSelect>
        </label>
        <div><Button type="submit">Save family profile</Button></div>
      </form>
      <aside className="settings-aside">
        <div className="section-head">
          <h2>Branches</h2>
          <Button type="button" size="small" variant="quiet" onClick={() => {
            void askForm({
              title: "New branch",
              submitLabel: "Add branch",
              fields: [{ name: "name", label: "Branch name", type: "text", required: true }],
              onSubmit: (v) => run(() => call("/branches/", "POST", { name: text(v, "name") }), "Branch created.", true),
            });
          }}>Add</Button>
        </div>
        {ov.branches.length ? (
          <ul className="plain-list">
            {ov.branches.map((b) => <li key={b.id}><span>{b.name}</span><span className="muted small num">{b.members} members</span></li>)}
          </ul>
        ) : <p className="empty-line">No branches yet.</p>}
      </aside>
    </section>
  );
}
