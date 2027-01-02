"use client";

/** One property, opened: its sections and the actions this person may take. */
import { askForm } from "@/components/ui/ask";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { DetailHeader, DetailSection, Facts } from "@/components/ui/Detail";
import { text } from "@/components/ui/FormDialog";
import { Status } from "@/components/ui/Status";
import { formatDate, formatDateTime, labelFor, statusTone } from "@/lib/format";
import { HOME_CURRENCY } from "@/lib/choices";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { SectionNav } from "@/components/ui/SectionNav";
import { AreaMoney } from "../finance/areaMoney";
import { RecordDocuments } from "@/components/RecordDocuments";
import { getUsername } from "@/lib/session";
import { addEach, usePersonNames } from "@/lib/addMany";
import { useCrumb } from "@/components/ui/Crumbs";
import { CRUMB_LEVEL, INNER_PARAMS } from "@/lib/crumbs";
import { allowedReview, placeCan } from "@/lib/place";
import { BuildingWork } from "./BuildingWork";
import { Operators } from "./Operators";
import { PropertyParts } from "./PropertyParts";
import { PlaceNotes, placeMenu } from "@/components/place/PlaceKit";
import { useMoneyEye } from "./propertyMoney";
import { type Detail, call, GROUPS, INTERESTS, PROPERTY_TYPES, LIFECYCLE, NEEDS_OWNER, NEEDS_REASON, ENCUMBRANCE_KINDS, OCCUPANCY_KINDS, UPKEEP_KINDS } from "./types";
import { Tenancies, Maintenance, Inspections, Contractors, Valuations, Insurance, Utilities, Farm, Access } from "./modules";


export function PropertyView({ p, act }: { p: Detail; act: (fn: () => Promise<unknown>, done?: string) => void }) {
  // The open tab lives in the address, so a reload keeps it.
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const section = params.get("tab") || "record";
  const setSection = (id: string) => {
    const query = new URLSearchParams(params.toString());
    if (id === "record") query.delete("tab");
    else query.set("tab", id);
    INNER_PARAMS.forEach((x) => query.delete(x));
    const next = query.toString();
    router.replace(next ? `${pathname}?${next}` : pathname, { scroll: false });
  };
  const me = getUsername();
  const personName = usePersonNames("person_id");
  const can = (a: string) => p.my_access.includes(a) || p.my_access.includes("owner");
  const post = (path: string, body: object = {}) => call<Detail>(`/${p.id}/${path}`, "POST", body);
  const sections = [
    { id: "record", label: "Details" },
    ...(p.components?.length || (can("edit") && p.review_status === "approved") ? [{ id: "parts", label: "Parts" }] : []),
    ...(p.interests ? [{ id: "ownership", label: "Owners" }] : []),
    ...(p.encumbrances?.length || (can("view") && p.review_status === "approved") ? [{ id: "encumbrances", label: "Encumbrances" }] : []),
    ...(p.occupancies?.length || (can("tenants") && p.review_status === "approved") ? [{ id: "occupancy", label: "Occupants" }] : []),
    ...(p.schedules?.length || (can("maintenance") && p.review_status === "approved") ? [{ id: "upkeep", label: "Schedules" }] : []),
    ...(p.tenancies ? [{ id: "tenancies", label: "Tenancies" }] : []),
    { id: "maintenance", label: "Maintenance" },
    ...(p.review_status === "approved" && can("view") ? [{ id: "building", label: "Building work" }] : []),
    ...(p.inspections ? [{ id: "inspections", label: "Inspections" }] : []),
    ...(p.engagements ? [{ id: "contractors", label: "Contractors" }] : []),
    ...(p.valuations ? [{ id: "valuations", label: "Valuations" }] : []),
    ...(p.policies ? [{ id: "insurance", label: "Insurance" }] : []),
    ...(p.utilities ? [{ id: "utilities", label: "Utilities" }] : []),
    ...(p.farms || p.livestock ? [{ id: "farm", label: "Farm" }] : []),
    ...(can("view") || can("finance") ? [{ id: "money", label: "Money" }] : []),
    ...(p.grants ? [{ id: "access", label: "Access" }] : []),
    ...(p.review_status === "approved" && can("owner") ? [{ id: "operators", label: "Run by a business" }] : []),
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
      title: "Add a share or role",
      intro: "It counts once it is confirmed.",
      submitLabel: "Add it",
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
        { name: "property_type", label: "Type", type: "select", required: true, defaultValue: p.property_type, options: PROPERTY_TYPES.map((t) => ({ value: t, label: labelFor(t) })) },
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
        for (const f of ["name", "property_type", "address_line", "locality", "city", "district", "region", "title_reference", "parcel_reference", "condition", "description"]) changes[f] = text(v, f);
        // Sent only when changed here: an old form must not undo a limit agreed meanwhile.
        const limit = text(v, "maintenance_limit") || "0";
        if (can("owner") && Number(limit) !== Number(p.maintenance_limit || 0)) changes.maintenance_limit = limit;
        const saved = await call<Detail>(`/${p.id}/`, "PATCH", changes);
        const asked = saved.limit_request && !p.limit_request;
        act(async () => undefined, asked ? "Saved. Another adult has to say yes to the higher limit." : "Details saved.");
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

  function movedOut() {
    void askForm({
      title: "Someone moved out",
      intro: "This ends their link to the property. Nothing else is deleted.",
      submitLabel: "Save",
      fields: [
        ...(p.households?.length ? [{ name: "household_id", label: "Who moved out?", type: "select" as const, required: true, defaultValue: p.households.length === 1 ? p.households[0].id : "", options: p.households.map((h) => ({ value: h.id, label: h.name })) }] : []),
        { name: "ended_on", label: "Moved out on", type: "date", required: true, defaultValue: new Date().toISOString().slice(0, 10) },
      ],
      onSubmit: async (v) => {
        await post("actions/moved_out/", { ended_on: text(v, "ended_on"), ...(text(v, "household_id") ? { household_id: text(v, "household_id") } : {}) });
        act(async () => undefined, "Moved out.");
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

  // Never the submitter or claimed owner; the submitter resubmits instead.
  const reviewing = p.can_review ?? p.my_access.includes("review");
  // While it waits for its sender, a reviewer can only reject it. Older servers send no list.
  const decides = (d: string) => reviewing && (p.review_decisions ? p.review_decisions.includes(d) : true) && allowedReview([d], p.request).length > 0;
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
              { label: "Edit details", hidden: !(can("edit") || p.can_resubmit || placeCan(p, "edit")), onSelect: editDetails },
              ...placeMenu(p, "property", p.id, p.name, (done) => act(async () => undefined, done)),
              { label: "Someone moved out", hidden: !placeCan(p, "moved_out"), onSelect: movedOut },
              { label: "Change status", hidden: !(can("edit") && p.review_status === "approved"), onSelect: changeStatus },
              { label: "Record an encumbrance", hidden: !(can("view") && p.review_status === "approved"), onSelect: recordEncumbrance },
              { label: "Record who occupies it", hidden: !(can("tenants") && p.review_status === "approved"), onSelect: recordOccupancy },
              { label: "Add an upkeep schedule", hidden: !(can("maintenance") && p.review_status === "approved"), onSelect: addSchedule },
              { label: "Add a share or role", hidden: !(p.can ? placeCan(p, "claim") : p.my_access.includes("view")), onSelect: reportInterest },
            ]}
          />
        }
      />
      <PlaceNotes x={p} reload={() => act(async () => undefined)} />
      {p.limit_request ? <PlaceNotes x={{ request: p.limit_request }} reload={() => act(async () => undefined)} /> : null}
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

      {current === "building" ? <BuildingWork p={p} act={act} /> : null}
      {current === "operators" ? <Operators where={{ propertyId: p.id, parts: p.components || [] }} act={act} /> : null}
      {current === "parts" ? <PropertyParts p={p} act={act} /> : null}

      {current === "ownership" && p.interests ? (
        <DetailSection title="Ownership and other interests" isEmpty={!p.interests.length} empty="No interests recorded." action={(p.can ? placeCan(p, "claim") : p.my_access.includes("view")) ? <Button type="button" size="small" variant="quiet" onClick={reportInterest}>Add a share or role</Button> : null}>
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
