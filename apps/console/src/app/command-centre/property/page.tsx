"use client";

/**
 * D05 Estate and Property (Stage 1). The server works out, per property, what
 * each person may do (`my_access`); this page shows what comes back and offers
 * only the actions allowed.
 */
import { PeopleField, usePeopleFilter } from "@/components/ui/PeopleFilter";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { askConfirm, askForm } from "@/components/ui/ask";
import { ActionMenu, type MenuAction } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { DetailHeader, DetailSection, Facts } from "@/components/ui/Detail";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { ListDetail } from "@/components/ui/ListDetail";
import { LoadState } from "@/components/ui/LoadState";
import { NewButton } from "@/components/ui/NewButton";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { PersonPicker } from "@/components/ui/PersonPicker";
import { RecordList } from "@/components/ui/RecordList";
import { Status } from "@/components/ui/Status";
import { formatDate, formatDateTime, labelFor, priorityLabel, statusTone } from "@/lib/format";
import { COUNTRIES, CURRENCIES, METER_UNITS, HOME_COUNTRY, HOME_CURRENCY } from "@/lib/choices";
import { today } from "@/lib/dates";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { SectionNav } from "@/components/ui/SectionNav";
import { AreaMoney } from "../finance/areaMoney";
import { RecordDocuments } from "@/components/RecordDocuments";
import { getFamilyGroupId, getToken, getUsername } from "@/lib/session";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { addEach, usePersonNames } from "@/lib/addMany";
import { useRecordOpened } from "@/lib/navigation";
import { useCrumb } from "@/components/ui/Crumbs";
import { CRUMB_LEVEL, INNER_PARAMS } from "@/lib/crumbs";
import { useMoneyEye } from "./propertyMoney";

type Row = {
  id: string; public_id: string; name: string; property_type: string; status: string; status_label: string; ownership: string;
  review_status: string; city: string; country: string; owner: string | null; my_access: string[];
  can_review?: boolean; can_resubmit?: boolean; review_decisions?: string[];
};
type Maint = {
  id: string; reference: string; category: string; category_label: string; description: string; priority: string; status: string;
  status_label: string; reported_by: string | null; estimated_cost?: string | null; approved_cost?: string | null; actual_cost?: string | null;
  approved_by?: string | null; approval_level?: string; contractor?: string; manager?: string | null; currency?: string;
  needs_emergency_review?: boolean; completion_note?: string; history?: { action: string; by: string }[];
  /** What the server would accept from this person now. */
  allowed?: string[];
};
type Tenancy = {
  id: string; tenant_name: string; rent_amount: string; currency: string; frequency: string; deposit_amount: string; starts_on: string;
  ends_on: string | null; status: string;
  statement: { due_to_date: string; paid_verified: string; awaiting_verification: string; arrears: string; credit: string };
  charges?: { id: string; due_on: string; amount: string; waived: boolean; status: string }[];
  payments: { id: string; amount: string; paid_on: string; reference: string; kind: string; status: string; recorded_by: string | null; allowed?: string[] }[];
};
type Detail = Row & {
  note: string; description?: string; address_line?: string; title_reference?: string; review_note?: string; proposed_by?: string;
  locality?: string; district?: string; region?: string; parcel_reference?: string; condition?: string;
  maintenance_limit?: string; currency?: string;
  components?: { id: string; name: string; component_type: string }[];
  interests?: { id: string; interest_label: string; holder_name: string; share_percentage: string | null; verification_status: string;
    verified_by: string | null; verification_basis: string; recorded_by: string | null }[];
  encumbrances?: { id: string; kind_label: string; description: string; status: string; holder_name?: string; amount?: string | null; currency?: string; recorded_by?: string | null; review_note?: string }[];
  occupancies?: { id: string; category_label: string; occupant: string; occupant_person_id?: string | null; component_id?: string | null; starts_on: string; ends_on: string | null; component?: string | null }[];
  tenancies?: Tenancy[];
  maintenance?: Maint[];
  schedules?: { id: string; name: string; next_due: string; overdue: boolean; responsible: string | null; every_months?: number; category?: string; last_done?: string | null }[];
  grants?: { id: string; grantee: string; actions: string[]; purpose: string; expires_on: string | null; revoked: boolean }[];
  events?: { at: string; by: string | null; action: string; to: string; note: string }[];
  inspections?: { id: string; timing: string; purpose: string; findings: string; status: string; scheduled_on: string | null; contractor: string | null; completed_by: string | null }[];
  engagements?: { id: string; contractor_id: string; contractor: string; trade: string; status: string; scope: string; starts_on: string; ends_on: string | null }[];
  valuations?: { id: string; amount: string; currency: string; as_of: string; basis: string; valued_by: string; note: string }[];
  policies?: { id: string; provider_name: string; policy_reference: string; cover: string; starts_on: string; ends_on: string; premium_reference: string; last_reminded_on: string | null }[];
  utilities?: { id: string; kind: string; account_reference: string; provider_name: string; notes: string; readings: { id: string; read_on: string; value: string; unit: string }[] }[];
  farms?: { id: string; name: string; use: string }[];
  livestock?: { id: string; species: string; count: number; as_of: string; farm_unit: string | null; movements: { id: string; kind: string; quantity: number; reason: string; count_after: number }[] }[];
};

function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}
function call<T>(path: string, method = "GET", body?: unknown) {
  return apiFetch<T>(`/properties${path}`, { method, ...ctx(), body: body === undefined ? undefined : JSON.stringify(body) });
}
const msg = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong");
const CATEGORIES = ["plumbing", "electrical", "roofing", "structural", "painting", "locks", "water", "air_conditioning", "cleaning",
  "landscaping", "pest_control", "waste", "security", "fire_safety", "power", "general"];

export default function PropertyPage() {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [open, setOpen] = useState<Detail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const recordId = params.get("id");
  useRecordOpened("Property", recordId);

  function selectProperty(id: string | null) {
    const query = new URLSearchParams(params.toString());
    if (id) query.set("id", id);
    else query.delete("id");
    query.delete("tab");
    INNER_PARAMS.forEach((x) => query.delete(x));
    const next = query.toString();
    const url = next ? `${pathname}?${next}` : pathname;
    if (id) router.push(url, { scroll: false });
    else router.replace(url, { scroll: false });
  }

  // The administrator view's filters.
  const [people, setPeople] = usePeopleFilter();
  const [ptype, setPtype] = useState("");
  const [ownership, setOwnership] = useState("");
  const [review, setReview] = useState("");
  const [openWork, setOpenWork] = useState(false);
  const [arrears, setArrears] = useState(false);
  const filterQuery = (() => {
    const q = new URLSearchParams();
    if (people.length) q.set("person", people.join(","));
    if (ptype) q.set("type", ptype);
    if (ownership) q.set("ownership", ownership);
    if (review) q.set("review", review);
    if (openWork) q.set("open_maintenance", "1");
    if (arrears) q.set("arrears", "1");
    return q.toString() ? `?${q}` : "";
  })();
  const filtered = filterQuery !== "";

  const load = useCallback(async () => {
    try {
      setRows(await call<Row[]>(`/${filterQuery}`));
    } catch (e) {
      setError(msg(e));
    }
  }, [filterQuery]);
  useEffect(() => {
    if (getToken()) void Promise.resolve().then(load);
  }, [load]);
  useEffect(() => {
    if (!recordId || !getToken()) return;
    void call<Detail>(`/${recordId}/`).then(setOpen).catch((e) => setError(msg(e)));
  }, [recordId]);

  async function openProperty(id: string) {
    setError(null);
    try {
      setOpen(await call<Detail>(`/${id}/`));
    } catch (e) {
      setOpen(null);
      setError(msg(e));
    }
  }
  async function act(fn: () => Promise<Detail | unknown>, done?: string) {
    setError(null);
    setInfo(null);
    try {
      const out = await fn();
      if (out && typeof out === "object" && "public_id" in (out as Detail)) setOpen(out as Detail);
      else if (open) await openProperty(open.id);
      if (done) setInfo(done);
      await load();
    } catch (e) {
      setError(msg(e));
    }
  }

  function register() {
    let duplicate = false;
    let dupMessage = "";
    const fields: FieldSpec[] = [
      { name: "name", label: "Property name", type: "text", required: true },
      { name: "property_type", label: "Type", type: "select", required: true, defaultValue: "residential", options: PROPERTY_TYPES.map((t) => ({ value: t, label: labelFor(t) })) },
      {
        name: "ownership", label: "Who owns it", type: "select", required: true, defaultValue: "collective",
        options: [{ value: "collective", label: "The family (collective)" }, { value: "business", label: "A business" }, { value: "individual", label: "A family member (private)" }],
      },
      { name: "owner_person_id", label: "Owner", type: "person", valueKey: "person_id", help: "Only for a private property: the family member who owns it. The console never owns property." },
      { name: "city", label: "Town or city", type: "text" },
      { name: "country", label: "Country", type: "select", defaultValue: HOME_COUNTRY, options: COUNTRIES },
      { name: "address_line", label: "Address", type: "text" },
      { name: "title_reference", label: "Title or registry reference", type: "text" },
      { name: "description", label: "Description", type: "textarea" },
    ];
    const body = (v: FormValues, confirm: boolean) => ({
      name: text(v, "name"), property_type: text(v, "property_type"), ownership: text(v, "ownership"), owner_person_id: text(v, "owner_person_id"), city: text(v, "city"), country: text(v, "country"),
      address_line: text(v, "address_line"), title_reference: text(v, "title_reference"), description: text(v, "description"), confirm_duplicate: confirm,
    });
    let values: FormValues | null = null;
    void askForm({
      title: "Register a property",
      intro: "Registering doesn't establish ownership; someone else reviews and verifies it.",
      submitLabel: "Submit for review",
      fields,
      onSubmit: async (v) => {
        values = v;
        try {
          const d = await call<Detail>("/", "POST", body(v, false));
          selectProperty(d.id);
          setOpen(d);
          setInfo("Submitted for review.");
          await load();
        } catch (err) {
          if ((err as { code?: string }).code === "possible_duplicate") {
            // The server's own words go in the dialog, not a stale page message.
            duplicate = true;
            dupMessage = msg(err);
            return;
          }
          throw err;
        }
      },
    }).then(async () => {
      if (!duplicate || !values) return;
      setInfo(null);
      if (await askConfirm(dupMessage || "A similar property is already registered.", { title: "Possible duplicate", confirmLabel: "Register anyway" })) {
        try {
          const d = await call<Detail>("/", "POST", body(values, true));
          setError(null);
          selectProperty(d.id);
          setOpen(d);
          setInfo("Submitted for review.");
          await load();
        } catch (e) {
          setError(msg(e));
        }
      }
    });
  }

  const shown = recordId && open?.id === recordId ? open : null;

  return (
    <div>
      <PageHeader
        title="Property"
        intro="Land, houses and farms the family holds, with their tenancies, upkeep and paperwork."
        note="Registering a property or a claim doesn't establish ownership; someone else reviews and verifies it. Individually owned property is private to its owner and the people they choose."
        action={<NewButton onClick={register}>Register a property</NewButton>}
      />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {info ? <Notice onDismiss={() => setInfo(null)}>{info}</Notice> : null}
      {!rows ? <LoadState label="Loading properties" /> : (
        <>
        <div className="filters" role="group" aria-label="Filter property">
          <div className="filters-people">
            <PeopleField label="People" value={people} onChange={setPeople} />
          </div>
          <label className="ui-field inline">
            <span className="sr-only">Type</span>
            <SearchSelect value={ptype} onChange={(e) => setPtype(e.target.value)} aria-label="Type">
              <option value="">Any type</option>
              {PROPERTY_TYPES.map((t) => <option key={t} value={t}>{labelFor(t)}</option>)}
            </SearchSelect>
          </label>
          <label className="ui-field inline">
            <span className="sr-only">Ownership</span>
            <SearchSelect value={ownership} onChange={(e) => setOwnership(e.target.value)} aria-label="Ownership">
              <option value="">Any ownership</option>
              <option value="collective">The family&apos;s</option>
              <option value="business">A business&apos;s</option>
              <option value="individual">Private (with access)</option>
            </SearchSelect>
          </label>
          <label className="ui-field inline">
            <span className="sr-only">Registration</span>
            <SearchSelect value={review} onChange={(e) => setReview(e.target.value)} aria-label="Registration">
              <option value="">Any registration</option>
              <option value="pending">Pending review</option>
              <option value="needs_information">Needs information</option>
              <option value="approved">Approved</option>
              <option value="rejected">Rejected</option>
            </SearchSelect>
          </label>
          <label className="check"><input type="checkbox" checked={openWork} onChange={(e) => setOpenWork(e.target.checked)} /><span>Open maintenance</span></label>
          <label className="check"><input type="checkbox" checked={arrears} onChange={(e) => setArrears(e.target.checked)} /><span>Rent arrears</span></label>
          {filtered ? (
            <button type="button" className="link small" onClick={() => { setPeople([]); setPtype(""); setOwnership(""); setReview(""); setOpenWork(false); setArrears(false); }}>Clear filters</button>
          ) : null}
          <span className="filters-count muted">{rows.length} {rows.length === 1 ? "property" : "properties"}</span>
        </div>
        <ListDetail
          open={Boolean(recordId)}
          onBack={() => { selectProperty(null); setOpen(null); }}
          crumb={open && open.id === recordId ? open.name : null}
          placeholder="Choose a property to see its record, tenancies and upkeep."
          list={
            <RecordList
              label="Properties"
              selectedId={recordId}
              onOpen={(id) => selectProperty(id)}
              empty="No properties you can see."
              items={rows.map((r) => ({
                id: r.id,
                title: r.name,
                facts: [labelFor(r.property_type), r.city, labelFor(r.ownership), r.owner ? `Owner: ${r.owner}` : null],
                status: r.status,
                statusLabel: r.status_label,
                flag: r.review_status !== "approved" ? { label: labelFor(r.review_status), tone: "warning" } : null,
              }))}
            />
          }
          detail={shown ? <PropertyView p={shown} act={act} /> : recordId ? <LoadState label="Loading the property" /> : null}
        />
        </>
      )}
    </div>
  );
}

const PROPERTY_TYPES = ["residential", "commercial", "office", "shop", "warehouse", "agricultural", "farm", "plantation", "land", "other"];
const INTERESTS = ["legal_ownership", "beneficial", "joint", "co_ownership", "family_collective", "business_entity", "leasehold", "trusteeship", "customary", "tenancy", "other"];

const LIFECYCLE = ["under_acquisition", "pending_verification", "active", "under_development", "under_construction", "occupied", "vacant",
  "partially_occupied", "under_maintenance", "disputed", "abandoned", "inactive", "transferred", "disposed", "archived"];
const NEEDS_OWNER = ["transferred", "disposed", "archived"];
const NEEDS_REASON = [...NEEDS_OWNER, "disputed", "abandoned"];
const ENCUMBRANCE_KINDS: [string, string][] = [["mortgage", "Mortgage"], ["lien", "Lien"], ["caveat", "Caveat"], ["easement", "Easement or right of way"],
  ["boundary_claim", "Boundary claim"], ["customary_claim", "Customary claim"], ["restriction", "Restriction"], ["other", "Other"]];
const OCCUPANCY_KINDS: [string, string][] = [["owner", "Owner-occupied"], ["family", "Family-occupied"], ["tenant", "Tenant-occupied"],
  ["caretaker", "Employee or caretaker"], ["third_party", "Authorised third party"], ["guest", "Guest or temporary"], ["unauthorised", "Disputed or unauthorised"]];
const UPKEEP_KINDS = ["structural", "roofing", "plumbing", "electrical", "painting", "locks", "water", "air_conditioning", "cleaning", "landscaping", "pest_control", "waste"];

const GROUPS = [
  { id: "record", label: "Record", has: ["record", "parts", "history"] },
  { id: "ownership", label: "Ownership", has: ["ownership", "encumbrances", "valuations", "insurance"] },
  { id: "occupancy", label: "Occupancy", has: ["occupancy", "tenancies"] },
  { id: "upkeep", label: "Upkeep", has: ["maintenance", "upkeep", "inspections", "contractors", "utilities", "farm"] },
  { id: "money", label: "Money", has: ["money"] },
  { id: "access", label: "Access", has: ["access"] },
  { id: "documents", label: "Documents", has: ["documents"] },
];

function PropertyView({ p, act }: { p: Detail; act: (fn: () => Promise<unknown>, done?: string) => void }) {
  // The open tab lives in the address, so a reload keeps it.
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const section = params.get("tab") || "record";
  const setSection = (id: string) => {
    const query = new URLSearchParams(params.toString());
    if (id === "record") query.delete("tab");
    else query.set("tab", id);
    router.replace(`${pathname}?${query.toString()}`, { scroll: false });
  };
  const me = getUsername();
  const personName = usePersonNames("person_id");
  const can = (a: string) => p.my_access.includes(a) || p.my_access.includes("owner");
  const post = (path: string, body: object = {}) => call<Detail>(`/${p.id}/${path}`, "POST", body);
  const sections = [
    { id: "record", label: "Details" },
    ...(p.components?.length || can("edit") ? [{ id: "parts", label: "Parts" }] : []),
    ...(p.interests ? [{ id: "ownership", label: "Owners" }] : []),
    ...(p.encumbrances?.length || (can("view") && p.review_status === "approved") ? [{ id: "encumbrances", label: "Encumbrances" }] : []),
    ...(p.occupancies?.length || (can("tenants") && p.review_status === "approved") ? [{ id: "occupancy", label: "Occupants" }] : []),
    ...(p.schedules?.length || (can("maintenance") && p.review_status === "approved") ? [{ id: "upkeep", label: "Schedules" }] : []),
    ...(p.tenancies ? [{ id: "tenancies", label: "Tenancies" }] : []),
    { id: "maintenance", label: "Maintenance" },
    ...(p.inspections ? [{ id: "inspections", label: "Inspections" }] : []),
    ...(p.engagements ? [{ id: "contractors", label: "Contractors" }] : []),
    ...(p.valuations ? [{ id: "valuations", label: "Valuations" }] : []),
    ...(p.policies ? [{ id: "insurance", label: "Insurance" }] : []),
    ...(p.utilities ? [{ id: "utilities", label: "Utilities" }] : []),
    ...(p.farms || p.livestock ? [{ id: "farm", label: "Farm" }] : []),
    ...(can("view") || can("finance") ? [{ id: "money", label: "Money" }] : []),
    ...(p.grants ? [{ id: "access", label: "Access" }] : []),
    // Titles, plans, permits and the rest.
    ...(can("view") || can("documents") ? [{ id: "documents", label: "Documents" }] : []),
    ...(p.events?.length ? [{ id: "history", label: "History" }] : []),
  ];
  const current = sections.some((item) => item.id === section) ? section : "record";
  // One eye for the money on the Details and Encumbrances sections (the others have their own).
  const money = useMoneyEye(current === "record" ? Boolean(p.maintenance_limit) : (p.encumbrances || []).some((e) => e.amount));
  // The tab joins the trail when it is not Details, or when something is open inside it.
  useCrumb(CRUMB_LEVEL.tab, sections.find((item) => item.id === current)?.label, () => setSection("record"), current !== "record" || INNER_PARAMS.some((x) => params.get(x)));
  // The address keeps the inner section, so older links still open the right one.
  const groups = GROUPS.map((g) => ({ ...g, inside: g.has.map((id) => sections.find((x) => x.id === id)).filter((x): x is { id: string; label: string } => Boolean(x)) }))
    .filter((g) => g.inside.length);
  const group = groups.find((g) => g.inside.some((x) => x.id === current)) ?? groups[0];

  function noted(title: string, labelText: string, submit: string, fn: (note: string) => Promise<unknown>, done?: string, destructive = false) {
    void askForm({
      title, submitLabel: submit, destructive,
      fields: [{ name: "note", label: labelText, type: "textarea", required: true }],
      onSubmit: async (v) => { await fn(text(v, "note")); act(async () => undefined, done); },
    });
  }

  function reportInterest() {
    void askForm({
      title: "Record an ownership claim or interest",
      intro: "A claim needs independent verification before it counts.",
      submitLabel: "Record claim",
      fields: [
        { name: "interest_type", label: "Interest", type: "select", required: true, defaultValue: "legal_ownership", options: INTERESTS.map((t) => ({ value: t, label: labelFor(t) })) },
        { name: "holder_name", label: "Holder", type: "text", required: true },
        { name: "share_percentage", label: "Share (%)", type: "number", min: 0, max: 100, step: 0.01 },
        { name: "notes", label: "Notes or evidence", type: "textarea" },
      ],
      onSubmit: async (v) => {
        await call(`/${p.id}/interests/`, "POST", { interest_type: text(v, "interest_type"), holder_name: text(v, "holder_name"), share_percentage: text(v, "share_percentage"), notes: text(v, "notes") });
        act(async () => undefined, "Claim recorded; it needs independent verification.");
      },
    });
  }

  function editDetails() {
    void askForm({
      title: "Edit the property's details",
      submitLabel: "Save",
      fields: [
        { name: "name", label: "Property name", type: "text", required: true, defaultValue: p.name },
        { name: "address_line", label: "Address", type: "text", defaultValue: p.address_line || "" },
        { name: "locality", label: "Area", type: "text", defaultValue: p.locality || "" },
        { name: "city", label: "Town or city", type: "text", defaultValue: p.city || "" },
        { name: "district", label: "District", type: "text", defaultValue: p.district || "" },
        { name: "region", label: "Region", type: "text", defaultValue: p.region || "" },
        { name: "title_reference", label: "Title or registry reference", type: "text", defaultValue: p.title_reference || "" },
        { name: "parcel_reference", label: "Parcel reference", type: "text", defaultValue: p.parcel_reference || "" },
        { name: "condition", label: "Condition", type: "text", defaultValue: p.condition || "" },
        { name: "description", label: "Description", type: "textarea", defaultValue: p.description || "" },
        ...(can("owner") ? [{ name: "maintenance_limit", label: "Repairs up to this amount need no second approval", type: "money" as const, currency: p.currency || HOME_CURRENCY, min: 0, step: 0.01, defaultValue: p.maintenance_limit || "" }] : []),
      ],
      onSubmit: async (v) => {
        const changes: Record<string, string> = {};
        for (const f of ["name", "address_line", "locality", "city", "district", "region", "title_reference", "parcel_reference", "condition", "description"]) changes[f] = text(v, f);
        if (can("owner")) changes.maintenance_limit = text(v, "maintenance_limit") || "0";
        await call<Detail>(`/${p.id}/`, "PATCH", changes);
        act(async () => undefined, "Details saved.");
      },
    });
  }

  function changeStatus() {
    const options = LIFECYCLE.filter((s) => s !== p.status && (can("owner") || !NEEDS_OWNER.includes(s)));
    void askForm({
      title: "Change the property's status",
      intro: "Transferred, sold and archived need the owner's authority. Those, disputed and abandoned need a reason.",
      submitLabel: "Change status",
      fields: [
        { name: "status", label: "New status", type: "select", required: true, defaultValue: options[0], options: options.map((s) => ({ value: s, label: s === "disposed" ? "Sold or disposed of" : labelFor(s) })) },
        { name: "note", label: "Reason", type: "textarea" },
      ],
      onSubmit: async (v) => {
        if (NEEDS_REASON.includes(text(v, "status")) && !text(v, "note")) throw new Error("Give a reason for this status.");
        await post("actions/status/", { status: text(v, "status"), note: text(v, "note") });
        act(async () => undefined, "Status changed.");
      },
    });
  }

  function recordEncumbrance() {
    void askForm({
      title: "Record an encumbrance",
      intro: "A verifier reviews it before it counts.",
      submitLabel: "Record",
      fields: [
        { name: "kind", label: "Kind", type: "select", required: true, defaultValue: "mortgage", options: ENCUMBRANCE_KINDS.map(([value, label]) => ({ value, label })) },
        { name: "description", label: "Describe it", type: "textarea", required: true },
        { name: "holder_name", label: "Who holds it", type: "text" },
        { name: "amount", label: "Amount", type: "money", currency: p.currency || HOME_CURRENCY, min: 0, step: 0.01 },
      ],
      onSubmit: async (v) => {
        await post("actions/encumbrance/", { kind: text(v, "kind"), description: text(v, "description"), holder_name: text(v, "holder_name"), amount: text(v, "amount"), currency: p.currency || HOME_CURRENCY });
        act(async () => undefined, "Encumbrance recorded; a verifier reviews it.");
      },
    });
  }

  // People already living there as a whole; with parts, a person may still be added to another part.
  const livingThere = (p.occupancies || [])
    .filter((o) => !o.ends_on && o.occupant_person_id && (!p.components?.length || !o.component_id))
    .map((o) => o.occupant_person_id as string);

  function recordOccupancy() {
    void askForm({
      title: "Record who occupies it",
      submitLabel: "Record",
      fields: [
        { name: "category", label: "Kind of occupancy", type: "select", required: true, defaultValue: "family", options: OCCUPANCY_KINDS.map(([value, label]) => ({ value, label })) },
        { name: "people", label: "Family members", type: "people", valueKey: "person_id", taken: livingThere },
        { name: "occupant_name", label: "Someone outside the family", type: "text", help: "Only for a person who is not a family member." },
        { name: "starts_on", label: "Since", type: "date", required: true, defaultValue: new Date().toISOString().slice(0, 10) },
        ...(p.components?.length ? [{ name: "component_id", label: "Part (optional)", type: "select" as const, options: [{ value: "", label: "The whole property" }, ...p.components.map((c) => ({ value: c.id, label: c.name }))] }] : []),
      ],
      onSubmit: async (v) => {
        const ids = Array.isArray(v.people) ? v.people : [];
        const outside = text(v, "occupant_name");
        if (!ids.length && !outside) throw new Error("Choose who occupies it.");
        const base = { category: text(v, "category"), starts_on: text(v, "starts_on"), component_id: text(v, "component_id") || null };
        await addEach("people", ids, personName, (id) => post("actions/occupancy/", { ...base, occupant_person_id: id }));
        if (outside) await post("actions/occupancy/", { ...base, occupant_name: outside });
        act(async () => undefined, "Occupancy recorded.");
      },
    });
  }

  function addSchedule() {
    void askForm({
      title: "Add an upkeep schedule",
      submitLabel: "Add schedule",
      fields: [
        { name: "name", label: "What needs doing", type: "text", required: true, placeholder: "For example, service the borehole pump" },
        { name: "category", label: "Kind", type: "select", required: true, defaultValue: "plumbing", options: UPKEEP_KINDS.map((c) => ({ value: c, label: labelFor(c) })) },
        { name: "every_months", label: "Every how many months", type: "number", required: true, min: 1, max: 120, defaultValue: "6" },
        { name: "next_due", label: "Next due", type: "date", required: true },
      ],
      onSubmit: async (v) => {
        await post("actions/schedule/", { name: text(v, "name"), category: text(v, "category"), every_months: text(v, "every_months"), next_due: text(v, "next_due") });
        act(async () => undefined, "Schedule added.");
      },
    });
  }

  function addComponent() {
    void askForm({
      title: "Add a part",
      submitLabel: "Add part",
      fields: [
        { name: "component_type", label: "Kind", type: "select", required: true, defaultValue: "unit", options: ["parcel", "building", "floor", "unit", "room", "facility"].map((t) => ({ value: t, label: labelFor(t) })) },
        { name: "name", label: "Name", type: "text", required: true, placeholder: "For example, Flat 2" },
      ],
      onSubmit: async (v) => { await post("actions/component/", { component_type: text(v, "component_type"), name: text(v, "name") }); act(async () => undefined, "Part added."); },
    });
  }

  // Never the submitter or claimed owner; the submitter resubmits instead.
  const reviewing = p.can_review ?? p.my_access.includes("review");
  // While it waits for its sender, a reviewer can only reject it. Older servers send no list.
  const decides = (d: string) => reviewing && (p.review_decisions ? p.review_decisions.includes(d) : true);
  const resubmit = p.can_resubmit ?? (p.review_status === "needs_information" && p.my_access.includes("view") && !reviewing);

  return (
    <article aria-label={`Property detail ${p.name}`} className="property">
      <DetailHeader
        title={p.name}
        subtitle={[labelFor(p.property_type), p.city, p.public_id].filter(Boolean).join(" · ")}
        status={p.status}
        statusLabel={p.status_label}
        primary={
          decides("approve") ? <Button type="button" onClick={() => act(() => post("actions/review/", { decision: "approve" }), "Registration approved.")}>Approve registration</Button>
          : resubmit ? <Button type="button" onClick={() => noted("Resubmit for review", "What did you add?", "Resubmit", (note) => post("actions/resubmit/", { note }), "Resubmitted.")}>Resubmit for review</Button>
          : null
        }
        menu={
          <ActionMenu
            actions={[
              { label: "Ask for more information", hidden: !decides("needs_information"), onSelect: () => noted("Ask for more information", "What more is needed?", "Send request", (note) => post("actions/review/", { decision: "needs_information", note }), "Asked for more information.") },
              { label: "Reject registration", hidden: !decides("reject"), destructive: true, onSelect: () => noted("Reject registration", "Why is it rejected?", "Reject", (note) => post("actions/review/", { decision: "reject", note }), "Registration rejected.", true) },
              { label: "Edit details", hidden: !(can("edit") || p.can_resubmit), onSelect: editDetails },
              { label: "Change status", hidden: !(can("edit") && p.review_status === "approved"), onSelect: changeStatus },
              { label: "Record an encumbrance", hidden: !(can("view") && p.review_status === "approved"), onSelect: recordEncumbrance },
              { label: "Record who occupies it", hidden: !(can("tenants") && p.review_status === "approved"), onSelect: recordOccupancy },
              { label: "Add an upkeep schedule", hidden: !(can("maintenance") && p.review_status === "approved"), onSelect: addSchedule },
              { label: "Record an ownership claim", hidden: !p.my_access.includes("view"), onSelect: reportInterest },
              { label: "Add a part", hidden: !(can("edit") && p.review_status === "approved"), onSelect: addComponent },
            ]}
          />
        }
      />
      {p.note ? <p className="muted small">{p.note}</p> : null}
      <SectionNav label="Property sections" kind="line" sections={groups} value={group.id} onChange={(id) => setSection(groups.find((g) => g.id === id)!.inside[0].id)} />
      <SectionNav label={`${group.label} sections`} sections={group.inside} value={current} onChange={setSection} />

      {current === "record" ? (
        <>
          {money.eye ? <p className="cluster">{money.eye}</p> : null}
          {p.description ? <p className="prose">{p.description}</p> : null}
          <Facts
            items={[
              ["Ownership", labelFor(p.ownership)],
              ["Owner", p.owner],
              ["Address", [p.address_line, p.city].filter(Boolean).join(", ")],
              ["Title reference", p.title_reference],
              ["Registered by", p.proposed_by],
              ["Registration", `${labelFor(p.review_status)}${p.review_note ? ` (${p.review_note})` : ""}`],
              ["Maintenance limit", p.maintenance_limit ? money.show(p.maintenance_limit, p.currency) : null],
            ]}
          />
        </>
      ) : null}

      {current === "parts" ? (
        <DetailSection title="Parts" isEmpty={!p.components?.length} empty="No parts recorded." action={can("edit") && p.review_status === "approved" ? <Button type="button" size="small" variant="quiet" onClick={addComponent}>Add</Button> : null}>
          <ul className="plain-list">{(p.components || []).map((c) => <li key={c.id}><span>{c.name}</span><span className="muted small">{labelFor(c.component_type)}</span></li>)}</ul>
        </DetailSection>
      ) : null}

      {current === "ownership" && p.interests ? (
        <DetailSection title="Ownership and other interests" isEmpty={!p.interests.length} empty="No interests recorded." action={p.my_access.includes("view") ? <Button type="button" size="small" variant="quiet" onClick={reportInterest}>Record a claim</Button> : null}>
          <ul className="plain-list" aria-label="Interests">
            {p.interests.map((i) => (
              <li key={i.id}>
                <span>
                  <strong>{i.holder_name}</strong> <span className="muted small">{i.interest_label}{i.share_percentage ? ` · ${i.share_percentage}%` : ""}</span>
                  <span className="muted small block">{i.recorded_by ? `Reported by ${i.recorded_by}` : ""}{i.verified_by ? ` · ${i.verified_by}: ${i.verification_basis}` : ""}</span>
                </span>
                <span className="cluster">
                  <Status tone={statusTone(i.verification_status)}>{labelFor(i.verification_status)}</Status>
                  {["reported", "under_review"].includes(i.verification_status) && i.recorded_by !== me ? (
                    <ActionMenu
                      label={`Verify ${i.holder_name}'s interest`}
                      actions={[
                        { label: "Verify", onSelect: () => noted("Verify this interest", "Evidence and basis for verifying", "Verify", (basis) => post(`interests/${i.id}/verify/`, { decision: "verified", basis }), "Verified.") },
                        { label: "Dispute", destructive: true, onSelect: () => noted("Dispute this interest", "Why is it disputed?", "Dispute", (basis) => post(`interests/${i.id}/verify/`, { decision: "disputed", basis })) },
                      ]}
                    />
                  ) : null}
                </span>
              </li>
            ))}
          </ul>
        </DetailSection>
      ) : null}

      {current === "encumbrances" ? (
        <>
        {money.eye ? <p className="cluster">{money.eye}</p> : null}
        <DetailSection title="Encumbrances" isEmpty={!p.encumbrances?.length} empty="No encumbrances recorded." action={can("view") && p.review_status === "approved" ? <Button type="button" size="small" variant="quiet" onClick={recordEncumbrance}>Record</Button> : null}>
          <ul className="plain-list">
            {(p.encumbrances || []).map((e) => (
              <li key={e.id}>
                <span>
                  {e.kind_label}: {e.description}
                  <span className="muted small block">{[e.holder_name, e.amount ? money.show(e.amount, e.currency) : null, e.recorded_by ? `Recorded by ${e.recorded_by}` : null, e.review_note].filter(Boolean).join(" · ")}</span>
                </span>
                <span className="cluster">
                  <Status tone={statusTone(e.status)}>{labelFor(e.status)}</Status>
                  {e.status === "reported" && e.recorded_by !== me ? (
                    <ActionMenu
                      label={`Review the ${e.kind_label.toLowerCase()}`}
                      actions={[
                        { label: "Verify it", onSelect: () => noted("Verify the encumbrance", "Evidence or note", "Verify", (note) => post(`encumbrances/${e.id}/review/`, { status: "verified", note }), "Verified.") },
                        { label: "Mark it disputed", destructive: true, onSelect: () => noted("Dispute the encumbrance", "Why is it disputed?", "Dispute", (note) => post(`encumbrances/${e.id}/review/`, { status: "disputed", note }), "Marked disputed.") },
                      ]}
                    />
                  ) : null}
                </span>
              </li>
            ))}
          </ul>
        </DetailSection>
        </>
      ) : null}

      {current === "occupancy" ? (
        <DetailSection title="Who occupies it" isEmpty={!p.occupancies?.length} empty="No occupancy recorded." action={can("tenants") && p.review_status === "approved" ? <Button type="button" size="small" variant="quiet" onClick={recordOccupancy}>Record</Button> : null}>
          <ul className="plain-list">
            {(p.occupancies || []).map((o) => (
              <li key={o.id}>
                <span>
                  <strong>{o.occupant}</strong> <span className="muted small">{o.category_label}{o.component ? ` · ${o.component}` : ""}</span>
                  <span className="muted small block">Since {formatDate(o.starts_on)}{o.ends_on ? `, until ${formatDate(o.ends_on)}` : ""}</span>
                </span>
                {!o.ends_on && can("tenants") ? (
                  <Button type="button" size="small" variant="quiet" onClick={() => void askForm({
                    title: `End ${o.occupant}'s occupancy`, submitLabel: "End occupancy",
                    fields: [{ name: "ends_on", label: "Left on", type: "date", required: true, defaultValue: new Date().toISOString().slice(0, 10) }, { name: "note", label: "Handover notes", type: "textarea" }],
                    onSubmit: async (v) => { await post(`occupancies/${o.id}/end/`, { ends_on: text(v, "ends_on"), note: text(v, "note") }); act(async () => undefined, "Occupancy ended."); },
                  })}>End</Button>
                ) : null}
              </li>
            ))}
          </ul>
        </DetailSection>
      ) : null}

      {current === "upkeep" ? (
        <DetailSection title="Upkeep schedules" isEmpty={!p.schedules?.length} empty="No upkeep scheduled." action={can("maintenance") && p.review_status === "approved" ? <Button type="button" size="small" variant="quiet" onClick={addSchedule}>Add</Button> : null}>
          <ul className="plain-list">
            {(p.schedules || []).map((s) => (
              <li key={s.id}>
                <span>
                  <strong>{s.name}</strong> <span className="muted small">{s.category ? labelFor(s.category) : ""}{s.every_months ? ` · every ${s.every_months} ${s.every_months === 1 ? "month" : "months"}` : ""}</span>
                  <span className="muted small block">{[`Next due ${formatDate(s.next_due)}`, s.last_done ? `last done ${formatDate(s.last_done)}` : null, s.responsible].filter(Boolean).join(" · ")}</span>
                </span>
                {s.overdue ? <Status tone="warning">Overdue</Status> : null}
              </li>
            ))}
          </ul>
        </DetailSection>
      ) : null}

      <div className="property-module">
        {current === "tenancies" && p.tenancies ? <Tenancies p={p} act={act} post={post} /> : null}
        {current === "maintenance" ? <Maintenance p={p} act={act} post={post} can={can} /> : null}
        {current === "inspections" && p.inspections ? <Inspections p={p} act={act} post={post} can={can} /> : null}
        {current === "contractors" && p.engagements ? <Contractors p={p} act={act} can={can} /> : null}
        {current === "valuations" && p.valuations ? <Valuations p={p} act={act} post={post} can={can} /> : null}
        {current === "insurance" && p.policies ? <Insurance p={p} act={act} post={post} can={can} /> : null}
        {current === "utilities" && p.utilities ? <Utilities p={p} act={act} post={post} can={can} /> : null}
        {current === "farm" && (p.farms || p.livestock) ? <Farm p={p} act={act} post={post} can={can} /> : null}
        {current === "access" && p.grants ? <Access p={p} act={act} post={post} /> : null}
      </div>

      {current === "money" ? <AreaMoney kind="property" id={p.id} /> : null}

      {current === "documents" ? <RecordDocuments recordType="Property" recordId={p.id} /> : null}

      {current === "history" && p.events?.length ? (
        <ol className="timeline">
          {p.events.map((e, n) => (
            <li key={n} className="timeline-item">
              <span className="timeline-body">
                <span className="timeline-title">{labelFor(e.action)}{e.to ? `: ${labelFor(e.to)}` : ""}</span>
                <span className="timeline-meta">{formatDateTime(e.at)} · {e.by || "System"}{e.note ? ` · ${e.note}` : ""}</span>
              </span>
            </li>
          ))}
        </ol>
      ) : null}
    </article>
  );
}

type Post = (path: string, body?: object) => Promise<Detail>;
type Act = (fn: () => Promise<unknown>, done?: string) => void;

function Tenancies({ p, act, post }: { p: Detail; act: Act; post: Post }) {
  const { show, eye } = useMoneyEye((p.tenancies || []).length > 0);
  const [fund, setFund] = useState({ entity_id: "", from_account_id: "" });
  const [entities, setEntities] = useState<{ id: string; name: string }[] | null>(null);
  const [accounts, setAccounts] = useState<{ id: string; name: string }[] | null>(null);
  const [allCharges, setAllCharges] = useState<Record<string, boolean>>({});
  const tenants = p.my_access.includes("tenants") || p.my_access.includes("owner");
  const finance = p.my_access.includes("finance") || p.my_access.includes("owner");
  useEffect(() => {
    if (!finance) return;
    apiFetch<{ id: string; name: string }[]>("/finance/entities/", ctx()).then((rows) => setEntities(Array.isArray(rows) ? rows : null)).catch(() => setEntities(null));
  }, [finance]);
  useEffect(() => {
    if (!fund.entity_id) return;
    apiFetch<{ accounts?: { id: string; name: string }[] }>(`/finance/entities/${fund.entity_id}/`, ctx())
      .then((detail) => setAccounts(Array.isArray(detail.accounts) ? detail.accounts : null))
      .catch(() => setAccounts(null));
  }, [fund.entity_id]);

  function addTenancy() {
    moduleDialog(act, "Add a tenancy", "Add tenancy", [
      { name: "tenant_name", label: "Tenant", type: "text", required: true },
      { name: "rent_amount", label: "Rent", type: "money", currency: p.currency || HOME_CURRENCY, required: true, min: 0, step: 0.01 },
      { name: "frequency", label: "Every", type: "select", required: true, defaultValue: "monthly", options: ["weekly", "monthly", "quarterly", "half_yearly", "annual", "upfront"].map((x) => ({ value: x, label: labelFor(x) })) },
      { name: "starts_on", label: "Starts", type: "date", required: true, defaultValue: new Date().toISOString().slice(0, 10) },
      { name: "deposit_amount", label: "Deposit", type: "money", currency: p.currency || HOME_CURRENCY, min: 0, step: 0.01 },
    ], (v) => call(`/${p.id}/tenancies/`, "POST", {
      tenant_name: text(v, "tenant_name"), rent_amount: text(v, "rent_amount"), frequency: text(v, "frequency"), starts_on: text(v, "starts_on"), deposit_amount: text(v, "deposit_amount"),
    }), "Tenancy drafted.", "It starts once you start it from the tenancy.");
  }

  function recordPayment(t: Tenancy) {
    moduleDialog(act, `Record a payment from ${t.tenant_name}`, "Record payment", [
      { name: "amount", label: "Amount received", type: "money", currency: t.currency, required: true, min: 0, step: 0.01 },
      { name: "reference", label: "Reference", type: "text", help: "Receipt or transaction number." },
      { name: "paid_on", label: "Received on", type: "date", required: true, defaultValue: today(), max: today() },
    ], (v) => post(`tenancies/${t.id}/payment/`, { amount: text(v, "amount"), reference: text(v, "reference"), paid_on: text(v, "paid_on") || today() }),
    "Payment recorded; someone else verifies it.", "Someone else verifies it before it counts as paid.");
  }

  function endTenancy(t: Tenancy) {
    moduleDialog(act, `End the tenancy of ${t.tenant_name}`, "End tenancy", [
      { name: "note", label: "Move-out inspection and handover notes", type: "textarea", required: true },
      { name: "deposit_returned", label: "Deposit returned", type: "money", currency: t.currency, min: 0, step: 0.01, defaultValue: "0" },
    ], (v) => post(`tenancies/${t.id}/end/`, { note: text(v, "note"), deposit_returned: text(v, "deposit_returned") || "0" }), "Tenancy ended.");
  }

  return (
    <section aria-label="Tenancies">
      <h3>Tenancies</h3>
      <ModuleHead action={tenants ? <Button type="button" variant="secondary" size="small" onClick={addTenancy}>Add a tenancy</Button> : null} />
      {finance ? (
        <div className="filters fund-picker" aria-label="Fund for charge payments">
          {entities ? (
            <SearchSelect aria-label="Finance workspace to pay from" value={fund.entity_id} onChange={(e) => setFund({ entity_id: e.target.value, from_account_id: "" })}>
              <option value="">Pay charges from which workspace?</option>
              {entities.map((entity) => <option key={entity.id} value={entity.id}>{entity.name}</option>)}
            </SearchSelect>
          ) : <input aria-label="Finance entity id" placeholder="Finance entity id" value={fund.entity_id} onChange={(e) => setFund((c) => ({ ...c, entity_id: e.target.value }))} />}
          {accounts ? (
            <SearchSelect aria-label="Finance account" value={fund.from_account_id} onChange={(e) => setFund((c) => ({ ...c, from_account_id: e.target.value }))}>
              <option value="">Which account?</option>
              {accounts.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}
            </SearchSelect>
          ) : <input aria-label="Finance account id" placeholder="Finance account id" value={fund.from_account_id} onChange={(e) => setFund((c) => ({ ...c, from_account_id: e.target.value }))} />}
          <a className="link small" href="/command-centre/finance">Open Finance</a>
          <span className="muted small">Requesting payment does not mark the charge paid.</span>
        </div>
      ) : null}
      {eye ? <p className="cluster">{eye}</p> : null}
      {(p.tenancies || []).length ? (
        <div className="tenancies">
          {(p.tenancies || []).map((t) => (
            <article key={t.id} className="tenancy" aria-label={`Tenancy ${t.tenant_name}`}>
              <div className="section-head">
                <h4 className="tenancy-name">{t.tenant_name} <span className="muted small">{show(t.rent_amount, t.currency)} {labelFor(t.frequency).toLowerCase()}</span></h4>
                <span className="cluster">
                  <Status tone={statusTone(t.status)}>{labelFor(t.status)}</Status>
                  {tenants ? (
                    <ActionMenu
                      label={`Actions for ${t.tenant_name}`}
                      actions={[
                        { label: "Start tenancy", hidden: t.status !== "draft", onSelect: () => act(() => post(`tenancies/${t.id}/activate/`), "Tenancy started.") },
                        { label: "Record a payment", hidden: !["active", "notice"].includes(t.status), onSelect: () => recordPayment(t) },
                        { label: "End tenancy", destructive: true, hidden: !["active", "notice"].includes(t.status), onSelect: () => endTenancy(t) },
                      ]}
                    />
                  ) : null}
                </span>
              </div>
              <dl className="tenancy-figures">
                <div><dt>Due so far</dt><dd className="num">{show(t.statement.due_to_date, t.currency)}</dd></div>
                <div><dt>Paid (verified)</dt><dd className="num">{show(t.statement.paid_verified, t.currency)}</dd></div>
                <div><dt>Arrears</dt><dd className="num">{show(t.statement.arrears, t.currency)}</dd></div>
                {t.statement.awaiting_verification !== "0.00" ? <div><dt>Awaiting verification</dt><dd className="num">{show(t.statement.awaiting_verification, t.currency)}</dd></div> : null}
              </dl>
              {(t.charges || []).length ? (
                <ul className="plain-list">
                  {(allCharges[t.id] ? (t.charges || []) : (t.charges || []).slice(-3)).map((c) => (
                    <li key={c.id}>
                      <span>Charge due {formatDate(c.due_on)} <span className="muted small">{show(c.amount, t.currency)}</span></span>
                      <span className="cluster">
                        <Status tone={c.waived ? "neutral" : statusTone(c.status)}>{c.waived ? "Waived" : labelFor(c.status)}</Status>
                        {finance && !c.waived && c.status === "unpaid" ? (
                          <Button type="button" size="small" variant="quiet" disabled={!fund.entity_id.trim() || !fund.from_account_id.trim()}
                            onClick={() => act(() => post(`charges/${c.id}/request_payment/`, fund), "Asked Finance to pay this charge. It stays unpaid until Finance settles it.")}>Request payment</Button>
                        ) : null}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : null}
              {(t.charges || []).length > 3 ? (
                <Button type="button" size="small" variant="quiet" onClick={() => setAllCharges((c) => ({ ...c, [t.id]: !c[t.id] }))}>
                  {allCharges[t.id] ? "Show the latest charges" : `Show all ${(t.charges || []).length} charges`}
                </Button>
              ) : null}
              {t.payments.length ? (
                <ul className="plain-list">
                  {t.payments.map((pay) => (
                    <li key={pay.id}>
                      <span>Payment {formatDate(pay.paid_on)} <span className="muted small">{show(pay.amount, t.currency)} · {labelFor(pay.kind)}{pay.reference ? ` · ${pay.reference}` : ""}{pay.recorded_by ? ` · by ${pay.recorded_by}` : ""}</span></span>
                      <span className="cluster">
                        <Status tone={statusTone(pay.status)}>{labelFor(pay.status)}</Status>
                        {(pay.allowed ? pay.allowed.includes("accept") : pay.status === "recorded" && pay.recorded_by !== getUsername()) ? <Button type="button" size="small" variant="quiet" onClick={() => act(() => post(`payments/${pay.id}/verify/`, { accept: true }), "Payment verified.")}>Verify</Button> : null}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : null}
            </article>
          ))}
        </div>
      ) : <p className="empty-line">No tenancies.</p>}
    </section>
  );
}

function Maintenance({ p, act, post, can }: { p: Detail; act: Act; post: Post; can: (a: string) => boolean }) {
  const { show, eye } = useMoneyEye(Boolean(p.maintenance_limit) || (p.maintenance || []).some((r) => r.estimated_cost || r.approved_cost || r.actual_cost));
  const manager = can("maintenance");
  const cur = p.currency || "";
  const me = getUsername();

  /** A dialog whose submit posts; errors stay in the dialog, success refreshes the record. */
  function dialog(title: string, submitLabel: string, fields: FieldSpec[], send: (v: FormValues) => Promise<unknown>, done?: string, destructive = false) {
    void askForm({
      title, submitLabel, destructive, fields,
      onSubmit: async (v) => {
        const out = await send(v);
        act(async () => out, done);
      },
    });
  }

  function report() {
    dialog("Report a problem", "Report", [
      { name: "category", label: "Problem", type: "select", required: true, defaultValue: "plumbing", options: CATEGORIES.map((c) => ({ value: c, label: labelFor(c) })) },
      { name: "priority", label: "Priority", type: "select", required: true, defaultValue: "normal", options: ["emergency", "urgent", "normal", "low"].map((c) => ({ value: c, label: priorityLabel(c) })) },
      { name: "description", label: "What's wrong", type: "textarea", required: true },
    ], (v) => call(`/${p.id}/maintenance/`, "POST", { category: text(v, "category"), description: text(v, "description"), priority: text(v, "priority") }), "Reported.");
  }

  return (
    <section aria-label="Maintenance">
      <h3>Maintenance</h3>
      <div className="section-head">
        {p.maintenance_limit ? <p className="muted small">Managers approve up to {show(p.maintenance_limit, cur)}; above that needs the owner&apos;s authority.</p> : <span />}
        <span className="cluster">
          {eye}
          {p.review_status === "approved" ? <Button type="button" variant="secondary" size="small" onClick={report}>Report a problem</Button> : null}
        </span>
      </div>
      {(p.maintenance || []).length ? (
        <ul className="plain-list maint-list">
          {(p.maintenance || []).map((r) => {
            const actions: MenuAction[] = manager ? [
              {
                label: "Price and send for approval", hidden: !["reported", "rejected"].includes(r.status),
                onSelect: () => dialog("Price the work", "Send for approval", [
                  { name: "estimated_cost", label: "Estimated cost", type: "money", currency: cur, required: true, min: 0, step: 0.01 },
                  { name: "contractor_name", label: "Contractor", type: "text" },
                ], (v) => post(`maintenance/${r.id}/plan/`, { estimated_cost: text(v, "estimated_cost"), contractor_name: text(v, "contractor_name") }), "Sent for approval."),
              },
              { label: "Approve work", hidden: r.allowed ? !r.allowed.includes("approve") : r.status !== "awaiting_approval" || [r.reported_by, r.manager].includes(me), onSelect: () => act(() => post(`maintenance/${r.id}/approve/`), "Approved.") },
              {
                label: "Start as emergency", hidden: !(r.priority === "emergency" && ["reported", "awaiting_approval"].includes(r.status)),
                onSelect: () => dialog("Start as emergency work", "Start now", [
                  { name: "reason", label: "Why can't it wait?", type: "textarea", required: true },
                  { name: "cost_limit", label: "Spending cap", type: "money", currency: cur, required: true, min: 0, step: 0.01 },
                ], (v) => post(`maintenance/${r.id}/emergency/`, { reason: text(v, "reason"), cost_limit: text(v, "cost_limit") }), "Emergency work started; the owner will review it."),
              },
              {
                label: "Review emergency", hidden: !(r.needs_emergency_review && can("owner")) || r.approved_by === me,
                onSelect: () => dialog("Review the emergency", "Record review", [{ name: "note", label: "Was the emergency justified?", type: "textarea", required: true }],
                  (v) => post(`maintenance/${r.id}/review/`, { note: text(v, "note") })),
              },
              { label: "Mark started", hidden: r.status !== "approved", onSelect: () => act(() => post(`maintenance/${r.id}/start/`), "Work started.") },
              {
                label: "Mark complete", hidden: !["approved", "in_progress"].includes(r.status),
                onSelect: () => dialog("Mark the work complete", "Mark complete", [
                  { name: "note", label: "What was done?", type: "textarea", required: true },
                  { name: "actual_cost", label: "Actual cost", type: "money", currency: cur, required: true, min: 0, step: 0.01 },
                ], (v) => post(`maintenance/${r.id}/complete/`, { note: text(v, "note"), actual_cost: text(v, "actual_cost") }), "Marked complete; someone else verifies it."),
              },
              { label: "Verify work", hidden: r.allowed ? !r.allowed.includes("verify") : r.status !== "completed" || [...(r.history || [])].reverse().find((h) => h.action === "complete")?.by === me, onSelect: () => act(() => post(`maintenance/${r.id}/verify/`), "Verified and closed.") },
              {
                label: "Reject", destructive: true, hidden: r.allowed ? !r.allowed.includes("reject") : r.status !== "awaiting_approval",
                onSelect: () => dialog("Reject the work", "Reject", [{ name: "note", label: "Why reject it?", type: "textarea", required: true }],
                  (v) => post(`maintenance/${r.id}/reject/`, { note: text(v, "note") }), "Work rejected.", true),
              },
            ] : [];
            const costs = [
              r.estimated_cost ? `Estimate ${show(r.estimated_cost, r.currency)}` : null,
              r.approved_cost ? `Approved ${show(r.approved_cost, r.currency)} by ${r.approved_by} (${r.approval_level})` : null,
              r.actual_cost ? `Actual ${show(r.actual_cost, r.currency)}` : null,
            ].filter(Boolean);
            return (
              <li key={r.id} aria-label={`Maintenance ${r.reference}`}>
                <span>
                  <strong>{r.category_label}</strong> {r.description}
                  <span className="muted small block">
                    {[r.reference, r.reported_by ? `Reported by ${r.reported_by}` : null, r.contractor || null, ...costs].filter(Boolean).join(" · ")}
                  </span>
                </span>
                <span className="cluster">
                  {r.priority !== "normal" ? <Status tone={r.priority === "emergency" ? "danger" : r.priority === "urgent" ? "warning" : "neutral"}>{labelFor(r.priority)}</Status> : null}
                  {r.needs_emergency_review ? <Status tone="warning">Needs review</Status> : null}
                  <Status tone={statusTone(r.status)}>{r.status_label}</Status>
                  {actions.some((a) => !a.hidden) ? <ActionMenu label={`Actions for ${r.reference}`} actions={actions} /> : null}
                </span>
              </li>
            );
          })}
        </ul>
      ) : <p className="empty-line">No maintenance requests.</p>}
    </section>
  );
}

/** Opens a form dialog whose submit posts; errors stay in the dialog, success refreshes the record. */
function moduleDialog(act: Act, title: string, submitLabel: string, fields: FieldSpec[], send: (v: FormValues) => Promise<unknown>, done?: string, intro?: string) {
  void askForm({
    title, submitLabel, fields, intro,
    onSubmit: async (v) => {
      const out = await send(v);
      act(async () => out, done);
    },
  });
}

function ModuleHead({ note, action }: { note?: string; action?: ReactNode }) {
  if (!note && !action) return null;
  return (
    <div className="section-head">
      {note ? <p className="muted small">{note}</p> : <span />}
      {action}
    </div>
  );
}

function Inspections({ p, act, post, can }: { p: Detail; act: Act; post: Post; can: (a: string) => boolean }) {
  const engaged = Array.from(new Map((p.engagements || []).map((e) => [e.contractor_id, e.contractor])).entries());
  function schedule() {
    moduleDialog(act, "Schedule an inspection", "Schedule", [
      { name: "purpose", label: "Purpose", type: "text", required: true },
      { name: "timing", label: "Kind", type: "select", required: true, defaultValue: "one_off", options: [{ value: "one_off", label: "One-off" }, { value: "scheduled", label: "Scheduled" }] },
      { name: "scheduled_on", label: "Date", type: "date" },
      engaged.length
        ? { name: "contractor_id", label: "Contractor", type: "select", placeholder: "No contractor", options: engaged.map(([id, name]) => ({ value: id, label: name })) }
        : { name: "contractor_id", label: "Contractor ID", type: "text", help: "Optional. Engage a contractor first to choose them by name." },
    ], (v) => post("inspections/", { purpose: text(v, "purpose"), timing: text(v, "timing"), scheduled_on: text(v, "scheduled_on") || null, contractor_id: text(v, "contractor_id") || null }), "Inspection scheduled.");
  }
  return (
    <section aria-label="Inspections">
      <h3>Inspections</h3>
      <ModuleHead action={can("inspections") ? <Button type="button" variant="secondary" size="small" onClick={schedule}>Schedule an inspection</Button> : null} />
      {(p.inspections || []).length ? (
        <ul className="plain-list">
          {(p.inspections || []).map((i) => (
            <li key={i.id}>
              <span>
                <strong>{i.purpose}</strong>
                <span className="muted small block">{[labelFor(i.timing), i.scheduled_on ? formatDate(i.scheduled_on) : null, i.contractor ? `About ${i.contractor}` : null, i.completed_by ? `Completed by ${i.completed_by}` : null].filter(Boolean).join(" · ")}</span>
                {i.findings ? <span className="block">{i.findings}</span> : null}
              </span>
              <span className="cluster">
                <Status tone={statusTone(i.status)}>{labelFor(i.status)}</Status>
                <ActionMenu
                  label={`Actions for ${i.purpose}`}
                  actions={[
                    { label: "Start", hidden: !(can("inspections") && i.status === "scheduled"), onSelect: () => act(() => post(`inspections/${i.id}/start/`), "Inspection started.") },
                    {
                      label: "Record findings", hidden: i.status !== "in_progress",
                      onSelect: () => moduleDialog(act, "Record findings", "Complete", [{ name: "findings", label: "What you found", type: "textarea", required: true }],
                        (v) => post(`inspections/${i.id}/complete/`, { findings: text(v, "findings") }), "Inspection recorded."),
                    },
                    {
                      label: "Cancel", destructive: true, hidden: !(can("inspections") && (i.status === "scheduled" || i.status === "in_progress")),
                      onSelect: () => moduleDialog(act, "Cancel the inspection", "Cancel inspection", [{ name: "why", label: "Why cancel it?", type: "textarea", required: true }],
                        (v) => post(`inspections/${i.id}/cancel/`, { findings: text(v, "why") }), "Inspection cancelled."),
                    },
                  ]}
                />
              </span>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">No inspections.</p>}
    </section>
  );
}

function Contractors({ p, act, can }: { p: Detail; act: Act; can: (a: string) => boolean }) {
  function engage() {
    moduleDialog(act, "Engage a contractor", "Engage", [
      { name: "name", label: "Name", type: "text", required: true },
      { name: "trade", label: "Trade", type: "text", required: true },
      { name: "contact_reference", label: "Contact reference", type: "text" },
      { name: "scope", label: "Scope of work", type: "textarea", required: true },
      { name: "starts_on", label: "Starts", type: "date", required: true, defaultValue: new Date().toISOString().slice(0, 10) },
      { name: "ends_on", label: "Ends", type: "date" },
    ], async (v) => {
      const created = await call<{ id: string }>("/contractors/", "POST", { name: text(v, "name"), trade: text(v, "trade"), contact_reference: text(v, "contact_reference") });
      return call(`/${p.id}/engagements/`, "POST", { contractor_id: created.id, scope: text(v, "scope"), starts_on: text(v, "starts_on"), ends_on: text(v, "ends_on") || null });
    }, "Contractor engaged.");
  }
  return (
    <section aria-label="Contractors">
      <h3>Contractors</h3>
      <ModuleHead action={can("maintenance") || can("inspections") ? <Button type="button" variant="secondary" size="small" onClick={engage}>Engage a contractor</Button> : null} />
      {(p.engagements || []).length ? (
        <ul className="plain-list">
          {(p.engagements || []).map((e) => (
            <li key={e.id}>
              <span>
                <strong>{e.contractor}</strong> <span className="muted small">{e.trade}</span>
                <span className="muted small block">{e.scope} · {formatDate(e.starts_on)}{e.ends_on ? ` to ${formatDate(e.ends_on)}` : ""}</span>
              </span>
              <Status tone={statusTone(e.status)}>{labelFor(e.status)}</Status>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">No engagements on this property.</p>}
    </section>
  );
}

function Valuations({ p, act, post, can }: { p: Detail; act: Act; post: Post; can: (a: string) => boolean }) {
  const { show, eye } = useMoneyEye((p.valuations || []).length > 0);
  function record() {
    moduleDialog(act, "Record a valuation", "Record valuation", [
      { name: "amount", label: "Amount", type: "money", required: true, min: 0, step: 0.01 },
      { name: "currency", label: "Currency", type: "select", required: true, defaultValue: HOME_CURRENCY, options: CURRENCIES },
      { name: "as_of", label: "As of", type: "date", required: true, defaultValue: new Date().toISOString().slice(0, 10) },
      { name: "valued_by", label: "Valued by", type: "text", required: true },
      { name: "basis", label: "Basis", type: "textarea", required: true },
    ], (v) => post("valuations/", { amount: text(v, "amount"), as_of: text(v, "as_of"), basis: text(v, "basis"), valued_by: text(v, "valued_by"), currency: text(v, "currency") }), "Valuation recorded.");
  }
  return (
    <section aria-label="Valuations">
      <h3>Valuations</h3>
      <ModuleHead note="A valuation is an opinion. It does not sell the property or change who owns it." action={can("edit") || can("finance") ? <Button type="button" variant="secondary" size="small" onClick={record}>Record a valuation</Button> : null} />
      {eye ? <p className="cluster">{eye}</p> : null}
      {(p.valuations || []).length ? (
        <ul className="ledger">
          {(p.valuations || []).map((v) => (
            <li key={v.id}>
              <span className="ledger-main">
                <span className="ledger-title">{v.valued_by}</span>
                <span className="ledger-meta">As of {formatDate(v.as_of)} · {v.basis}</span>
              </span>
              <span className="ledger-amount num">{show(v.amount, v.currency)}</span>
              <span />
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">No valuations.</p>}
    </section>
  );
}

function Insurance({ p, act, post, can }: { p: Detail; act: Act; post: Post; can: (a: string) => boolean }) {
  function record() {
    moduleDialog(act, "Record a policy", "Record policy", [
      { name: "provider_name", label: "Insurer", type: "text", required: true },
      { name: "policy_reference", label: "Policy reference", type: "text", required: true },
      { name: "cover", label: "Cover", type: "text", required: true },
      { name: "starts_on", label: "Starts", type: "date", required: true },
      { name: "ends_on", label: "Ends", type: "date", required: true },
      { name: "premium_reference", label: "Premium reference", type: "text" },
    ], (v) => post("insurance/", {
      provider_name: text(v, "provider_name"), policy_reference: text(v, "policy_reference"), cover: text(v, "cover"),
      starts_on: text(v, "starts_on"), ends_on: text(v, "ends_on"), premium_reference: text(v, "premium_reference"),
    }), "Policy recorded.");
  }
  return (
    <section aria-label="Insurance">
      <h3>Insurance</h3>
      <ModuleHead note="A reminder that cover is ending is not proof it was renewed." action={can("edit") || can("finance") ? <Button type="button" variant="secondary" size="small" onClick={record}>Record a policy</Button> : null} />
      {(p.policies || []).length ? (
        <ul className="plain-list">
          {(p.policies || []).map((x) => (
            <li key={x.id}>
              <span>
                <strong>{x.provider_name}</strong> <span className="muted small">{x.policy_reference}</span>
                <span className="muted small block">{x.cover}{x.premium_reference ? ` · Premium ref ${x.premium_reference}` : ""}{x.last_reminded_on ? ` · Reminded ${formatDate(x.last_reminded_on)}` : ""}</span>
              </span>
              <span className="muted small">{x.starts_on ? formatDate(x.starts_on) : "Start unknown"} to {x.ends_on ? formatDate(x.ends_on) : "no end date"}</span>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">No policies.</p>}
    </section>
  );
}

function Utilities({ p, act, post, can }: { p: Detail; act: Act; post: Post; can: (a: string) => boolean }) {
  const editor = can("edit") || can("finance");
  function add() {
    moduleDialog(act, "Add a utility account", "Add utility", [
      { name: "kind", label: "Kind", type: "select", required: true, defaultValue: "electricity", options: ["electricity", "water", "gas", "internet", "other"].map((k) => ({ value: k, label: labelFor(k) })) },
      { name: "provider_name", label: "Provider", type: "text", required: true },
      { name: "account_reference", label: "Account reference", type: "text", required: true },
      { name: "notes", label: "Notes", type: "textarea", help: "Account references only. Don't store passwords or API keys here." },
    ], (v) => post("utilities/", { kind: text(v, "kind"), account_reference: text(v, "account_reference"), provider_name: text(v, "provider_name"), notes: text(v, "notes") }), "Utility account recorded.");
  }
  function reading(id: string, provider: string) {
    moduleDialog(act, `Add a reading for ${provider}`, "Add reading", [
      { name: "read_on", label: "Date", type: "date", required: true, defaultValue: new Date().toISOString().slice(0, 10) },
      { name: "value", label: "Reading", type: "text", required: true },
      { name: "unit", label: "Unit", type: "select", required: true, options: METER_UNITS },
    ], (v) => post(`utilities/${id}/reading/`, { read_on: text(v, "read_on"), value: text(v, "value"), unit: text(v, "unit") }), "Reading recorded.");
  }
  return (
    <section aria-label="Utilities">
      <h3>Utilities</h3>
      <ModuleHead note="Account references only. Don't store passwords or API keys here." action={editor ? <Button type="button" variant="secondary" size="small" onClick={add}>Add a utility</Button> : null} />
      {(p.utilities || []).length ? (
        <ul className="plain-list">
          {(p.utilities || []).map((u) => {
            const last = u.readings[u.readings.length - 1];
            return (
              <li key={u.id}>
                <span>
                  <strong>{labelFor(u.kind)}</strong> <span className="muted small">{u.provider_name} · {u.account_reference}</span>
                  <span className="muted small block">
                    {last ? `Last reading ${last.value} ${last.unit} on ${formatDate(last.read_on)}` : "No readings yet"}
                    {u.readings.length > 1 ? ` · ${u.readings.length} readings` : ""}{u.notes ? ` · ${u.notes}` : ""}
                  </span>
                </span>
                {editor ? <Button type="button" size="small" variant="quiet" onClick={() => reading(u.id, u.provider_name)}>Add reading</Button> : null}
              </li>
            );
          })}
        </ul>
      ) : <p className="empty-line">No utility accounts.</p>}
    </section>
  );
}

function Farm({ p, act, post, can }: { p: Detail; act: Act; post: Post; can: (a: string) => boolean }) {
  const show = FARM_TYPES.includes(p.property_type) || (p.farms || []).length > 0 || (p.livestock || []).length > 0;
  if (!show) return null;
  const editor = can("edit");
  function addUnit() {
    moduleDialog(act, "Add a farm unit", "Add farm unit", [
      { name: "name", label: "Farm unit", type: "text", required: true },
      { name: "use", label: "Use", type: "text", required: true },
    ], (v) => post("farms/", { name: text(v, "name"), use: text(v, "use") }), "Farm unit recorded.");
  }
  function addHerd() {
    moduleDialog(act, "Record livestock", "Record livestock", [
      { name: "species", label: "Species", type: "text", required: true },
      { name: "count", label: "Count", type: "number", required: true, min: 0, step: 1 },
      { name: "as_of", label: "As of", type: "date", required: true, defaultValue: new Date().toISOString().slice(0, 10) },
      { name: "farm_unit_id", label: "Farm unit", type: "select", placeholder: "Whole property", options: (p.farms || []).map((f) => ({ value: f.id, label: f.name })) },
    ], (v) => post("livestock/", { species: text(v, "species"), count: text(v, "count"), as_of: text(v, "as_of"), farm_unit_id: text(v, "farm_unit_id") || null }), "Livestock recorded.");
  }
  function movement(id: string, species: string) {
    moduleDialog(act, `Record a movement of ${species}`, "Record movement", [
      { name: "kind", label: "Movement", type: "select", required: true, defaultValue: "born", options: ["born", "died", "sold", "bought", "transferred"].map((k) => ({ value: k, label: labelFor(k) })) },
      { name: "quantity", label: "Quantity", type: "number", required: true, min: 1, step: 1 },
      { name: "reason", label: "Reason", type: "text", required: true },
    ], (v) => post(`livestock/${id}/move/`, { kind: text(v, "kind"), quantity: text(v, "quantity"), reason: text(v, "reason") }), "Movement recorded.");
  }
  return (
    <section aria-label="Farm and livestock">
      <h3>Farm and livestock</h3>
      <ModuleHead
        note="A head count changes only when you record a movement. This is a register, not a veterinary record."
        action={editor ? (
          <span className="cluster">
            <Button type="button" variant="quiet" size="small" onClick={addUnit}>Add a farm unit</Button>
            <Button type="button" variant="secondary" size="small" onClick={addHerd}>Record livestock</Button>
          </span>
        ) : null}
      />
      {(p.farms || []).length ? (
        <p className="muted small">Farm units: {(p.farms || []).map((f) => `${f.name} (${f.use})`).join(", ")}</p>
      ) : null}
      {(p.livestock || []).length ? (
        <ul className="ledger">
          {(p.livestock || []).map((g) => (
            <li key={g.id}>
              <span className="ledger-main">
                <span className="ledger-title">{g.species}</span>
                <span className="ledger-meta">
                  As of {formatDate(g.as_of)}{g.farm_unit ? ` · ${g.farm_unit}` : ""}
                  {g.movements.length ? ` · Last: ${labelFor(g.movements[g.movements.length - 1].kind).toLowerCase()} ${g.movements[g.movements.length - 1].quantity}` : ""}
                </span>
              </span>
              <span className="ledger-amount num">{g.count}</span>
              {editor ? <Button type="button" size="small" variant="quiet" onClick={() => movement(g.id, g.species)}>Movement</Button> : <span />}
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">No livestock recorded.</p>}
    </section>
  );
}

const ACCESS_ACTIONS = ["view", "edit", "tenants", "maintenance", "inspections", "finance", "documents"];

function Access({ p, act, post }: { p: Detail; act: Act; post: Post }) {
  const personName = usePersonNames("username");
  function grant() {
    moduleDialog(act, "Give someone access", "Grant access", [
      { name: "usernames", label: "People", type: "people", valueKey: "username", required: true, taken: (p.grants || []).filter((g) => !g.revoked).map((g) => g.grantee) },
      { name: "purpose", label: "Purpose", type: "text", required: true },
      ...ACCESS_ACTIONS.map((a): FieldSpec => ({ name: `a_${a}`, label: `May ${a === "view" ? "view the record" : `work on ${a}`}`, type: "checkbox", defaultValue: a === "view" })),
    ], (v) => {
      const actions = ACCESS_ACTIONS.filter((a) => v[`a_${a}`] === true);
      if (!actions.length) throw new Error("Choose at least one thing they may do.");
      const names = Array.isArray(v.usernames) ? v.usernames : [];
      return addEach("usernames", names, personName, (username) => post("actions/grant/", { username, purpose: text(v, "purpose"), actions }));
    }, "Access granted.");
  }
  const live = (p.grants || []).filter((g) => !g.revoked);
  return (
    <section aria-label="Access">
      <h3>Who else has access</h3>
      <ModuleHead note="Access here covers this property only." action={<Button type="button" variant="secondary" size="small" onClick={grant}>Give access</Button>} />
      {live.length ? (
        <ul className="plain-list">
          {live.map((g) => (
            <li key={g.id}>
              <span>
                <strong>{g.grantee}</strong> <span className="muted small">{g.actions.map(labelFor).join(", ")}</span>
                <span className="muted small block">{g.purpose}{g.expires_on ? ` · Until ${formatDate(g.expires_on)}` : ""}</span>
              </span>
              <Button type="button" size="small" variant="destructive" onClick={() => moduleDialog(act, `Revoke ${g.grantee}'s access`, "Revoke", [{ name: "reason", label: "Why revoke it?", type: "textarea", required: true }],
                (v) => post("actions/revoke/", { grant_id: g.id, reason: text(v, "reason") }), "Access revoked.")}>Revoke</Button>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">Nobody else has access.</p>}
    </section>
  );
}

const FARM_TYPES = ["agricultural", "farm", "plantation", "land"];
