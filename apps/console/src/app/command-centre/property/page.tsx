"use client";

/**
 * D05 Estate and Property (Stage 1). The server works out, per property, what
 * each person may do (`my_access`); this page shows what comes back and offers
 * only the actions allowed.
 */
import { PeopleField, usePeopleFilter } from "@/components/ui/PeopleFilter";
import { useCallback, useEffect, useState } from "react";
import { askConfirm, askForm } from "@/components/ui/ask";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { ListDetail } from "@/components/ui/ListDetail";
import { LoadState } from "@/components/ui/LoadState";
import { NewButton } from "@/components/ui/NewButton";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { RecordList } from "@/components/ui/RecordList";
import { labelFor } from "@/lib/format";
import { COUNTRIES, HOME_COUNTRY } from "@/lib/choices";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { apiFetch } from "@/lib/api";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { useRecordOpened } from "@/lib/navigation";
import { INNER_PARAMS } from "@/lib/crumbs";
import { type Row, type Detail, call, msg, PROPERTY_TYPES } from "./types";
import { PropertyView } from "./PropertyView";
import { privacyLabel, registerPayload } from "@/lib/place";
import { chooseFamily } from "@/components/place/PlaceKit";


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

  async function register() {
    // First the choice: the console registers family records, and names the family member who runs it.
    if (!(await chooseFamily("property"))) return;
    // A business may own it; a private business's property follows that business.
    const businesses = await apiFetch<{ id: string; name: string }[]>("/businesses/", { token: getToken(), familyGroupId: getFamilyGroupId() }).catch(() => []);
    let duplicate = false;
    let dupMessage = "";
    const fields: FieldSpec[] = [
      { name: "name", label: "Property name", type: "text", required: true },
      { name: "owner_kind", label: "Who owns it", type: "select", required: true, defaultValue: "collective", options: [{ value: "collective", label: "The family" }, ...(businesses.length ? [{ value: "business", label: "A business" }] : [])] },
      { name: "business_id", label: "Which business", type: "select", required: true, options: businesses.map((b) => ({ value: b.id, label: b.name })), when: (v) => v.owner_kind === "business" },
      { name: "owner_person_id", label: "Who runs it", type: "person", valueKey: "person_id", required: true, help: "A family member runs the property. The console never owns property." },
      { name: "more", label: "More details", type: "checkbox", defaultValue: false },
      { name: "property_type", label: "Type", type: "select", defaultValue: "residential", options: PROPERTY_TYPES.map((t) => ({ value: t, label: labelFor(t) })), when: (v) => v.more === true },
      { name: "city", label: "Town or city", type: "text", when: (v) => v.more === true },
      { name: "country", label: "Country", type: "select", defaultValue: HOME_COUNTRY, options: COUNTRIES, when: (v) => v.more === true },
      { name: "address_line", label: "Address", type: "text", when: (v) => v.more === true },
      { name: "title_reference", label: "Title or registry reference", type: "text", when: (v) => v.more === true },
      { name: "description", label: "Description", type: "textarea", when: (v) => v.more === true },
    ];
    const body = (v: FormValues, confirm: boolean) => registerPayload("family", {
      name: text(v, "name"), property_type: text(v, "property_type") || "residential", ownership: text(v, "owner_kind") === "business" ? "business" : "collective", ...(text(v, "owner_kind") === "business" ? { business_id: text(v, "business_id") } : {}), city: text(v, "city"), country: text(v, "country") || HOME_COUNTRY,
      address_line: text(v, "address_line"), title_reference: text(v, "title_reference"), description: text(v, "description"), confirm_duplicate: confirm,
    }, text(v, "owner_person_id"));
    let values: FormValues | null = null;
    void askForm({
      title: "Register a family property",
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
        action={<NewButton onClick={() => void register()}>Register a property</NewButton>}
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
                facts: [privacyLabel(r), labelFor(r.property_type), r.city, privacyLabel(r) ? null : labelFor(r.ownership), r.owner_name ? `Owner: ${r.owner_name}` : r.owner ? `Owner: ${r.owner}` : null],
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
