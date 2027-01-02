"use client";

/**
 * D17 Households (Stages 1-3): who lives where, household roles, household
 * rules, and day-to-day running. Living in a household gives access to shared
 * household information only, never to anyone's private records.
 */
import { PeopleField, usePeopleFilter } from "@/components/ui/PeopleFilter";
import { RecordDocuments } from "@/components/RecordDocuments";
import { DetailHeader } from "@/components/ui/Detail";
import { ListDetail } from "@/components/ui/ListDetail";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { PersonPicker } from "@/components/ui/PersonPicker";
import { RecordList } from "@/components/ui/RecordList";
import { useCallback, useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { askForm } from "@/components/ui/ask";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { NewButton } from "@/components/ui/NewButton";
import { Status } from "@/components/ui/Status";
import { formatDate, labelFor, statusTone } from "@/lib/format";
import { getFamilyGroupId, getToken, getUsername } from "@/lib/session";
import { Operations } from "./operations";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { useRecordOpened } from "@/lib/navigation";
import { Part, Split } from "@/components/ui/Split";
import { addEach, usePersonNames } from "@/lib/addMany";

type Summary = {
  id: string;
  name: string;
  category: string;
  location: string;
  status: string;
  my_view: "limited" | "member" | "admin";
  my_powers: string[];
};
type Rule = { id: string; category: string; title: string; text: string; status: string };
type Member = { id: string; person_id?: string; username?: string | null; name: string; occupancy: string; status: string; ended_on: string | null };
type Role = { id: string; username: string; role: string; title: string; powers: string[]; revoked_at: string | null };
type Linked = { property_id: string | null; id?: string; private_home?: boolean; name?: string; basis: string; is_primary: boolean; starts_on: string | null };
type HomeAsk = { id: string; status: string; status_label: string; basis_label: string; created_at: string };
type Detail = Summary & { rules: Rule[]; members?: Member[]; roles?: Role[]; properties?: Linked[]; home_asks?: HomeAsk[] };
const BASES: [string, string][] = [["family_owned", "Family-owned"], ["individually_owned", "Owned by an individual"], ["rented", "Rented"],
  ["shared", "Shared"], ["managed_by_other", "Managed by another party"], ["other", "Other"]];

/** Each person once: current stays, then each one who left with their latest departure. */
function occupantsOf(members: Member[]): Member[] {
  const current = members.filter((m) => !m.ended_on);
  const here = new Set(current.map((m) => m.person_id || m.id));
  const left = new Map<string, Member>();
  for (const m of members.filter((x) => x.ended_on)) {
    const key = m.person_id || m.id;
    if (here.has(key)) continue;
    const seen = left.get(key);
    if (!seen || (m.ended_on || "") > (seen.ended_on || "")) left.set(key, m);
  }
  return [...current, ...left.values()];
}
type FamilyMember = { person_id: string; display_name: string };

const POWERS = ["manage_membership", "manage_rules", "manage_information", "coordinate_staff", "manage_supplies", "approve_requests", "report_maintenance", "organise_activities"];
const OCCUPANCY = ["permanent_resident", "temporary_resident", "child_dependant", "relative", "spouse_partner", "domestic_employee", "caregiver", "live_in_staff", "guest", "other"];
const RULE_CATS = ["expectations", "shared_space", "cleaning", "visitors", "quiet_hours", "shared_resources", "security", "waste", "kitchen", "staff", "communication", "other"];
const CATEGORIES = ["family_residence", "branch_residence", "individual", "shared", "multigenerational", "temporary", "staff_managed", "student", "custom"];
const label = (s: string) => labelFor(s);
const ROLES = ["head", "administrator", "coordinator", "financial_coordinator", "domestic_supervisor", "property_liaison", "caregiving_coordinator"];

function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}
function call<T>(path: string, method = "GET", body?: unknown) {
  return apiFetch<T>(`/households${path}`, { method, ...ctx(), body: body === undefined ? undefined : JSON.stringify(body) });
}

export default function HouseholdsPage() {
  const [list, setList] = useState<Summary[]>([]);
  const [canCreate, setCanCreate] = useState(false);
  const [open, setOpen] = useState<Detail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const recordId = params.get("id");
  useRecordOpened("Household", recordId);
  const personName = usePersonNames("person_id");
  const usernameName = usePersonNames("username");

  function selectHousehold(id: string | null) {
    const query = new URLSearchParams(params.toString());
    if (id) query.set("id", id);
    else query.delete("id");
    const next = query.toString();
    const url = next ? `${pathname}?${next}` : pathname;
    if (id) router.push(url, { scroll: false });
    else router.replace(url, { scroll: false });
  }

  // The administrator view's filters.
  const [filterPeople, setFilterPeople] = usePeopleFilter();
  const [filterKind, setFilterKind] = useState("");
  const [openRepairs, setOpenRepairs] = useState(false);
  const filterQuery = (() => {
    const q = new URLSearchParams();
    if (filterPeople.length) q.set("person", filterPeople.join(","));
    if (filterKind) q.set("category", filterKind);
    if (openRepairs) q.set("open_repairs", "1");
    return q.toString() ? `?${q}` : "";
  })();

  const load = useCallback(async () => {
    try {
      const r = await call<{ can_create: boolean; households: Summary[] }>(`/${filterQuery}`);
      setList(r.households);
      setCanCreate(r.can_create);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load");
    }
  }, [filterQuery]);

  useEffect(() => {
    if (getToken()) void Promise.resolve().then(load);
  }, [load]);
  useEffect(() => {
    if (!recordId || !getToken()) return;
    void call<Detail>(`/${recordId}/`).then(setOpen).catch((err) => setError(err instanceof Error ? err.message : "Could not open"));
  }, [recordId]);

  async function openHousehold(id: string) {
    try {
      setOpen(await call<Detail>(`/${id}/`));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not open");
    }
  }

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      await load();
      if (open) await openHousehold(open.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    }
  }

  const can = (p: string) => !!open && (open.my_view === "admin" || open.my_powers.includes(p));

  /** A dialog that writes, then refreshes; errors stay in the dialog. */
  async function linkProperty(h: Detail) {
    // Only properties this person may see in Property are offered; the server checks again.
    let props: { id: string; name: string; city?: string }[] = [];
    try {
      props = await apiFetch<{ id: string; name: string; city?: string }[]>("/properties/", { token: getToken(), familyGroupId: getFamilyGroupId() });
    } catch {
      props = [];
    }
    const linked = new Set((h.properties || []).map((l) => l.property_id));
    const choices = props.filter((p) => !linked.has(p.id));
    dialog(`Link a property to ${h.name}`, "Link property", [
      choices.length
        ? { name: "property_id", label: "Property", type: "select", required: true, placeholder: "Choose a property", options: choices.map((p) => ({ value: p.id, label: [p.name, p.city].filter(Boolean).join(", ") })) }
        : { name: "property_id", label: "Property", type: "select", required: true, placeholder: "No properties you can see", options: [] },
      { name: "basis", label: "The household lives there because it is", type: "select", required: true, defaultValue: "family_owned", options: BASES.map(([value, l]) => ({ value, label: l })) },
      { name: "is_primary", label: "This is the household's main home", type: "checkbox", defaultValue: !h.properties?.length },
    ], (v) => call(`/${h.id}/properties/`, "POST", { property_id: text(v, "property_id"), basis: text(v, "basis"), is_primary: v.is_primary === true }), false,
    "Records where the household lives, not who owns it.");
  }

  function dialog(title: string, submitLabel: string, fields: FieldSpec[], send: (v: FormValues) => Promise<unknown>, destructive = false, intro?: string) {
    void askForm({
      title, submitLabel, fields, destructive, intro,
      onSubmit: async (v) => {
        await send(v);
        void act(async () => undefined);
      },
    });
  }

  function newHousehold() {
    dialog("Register a household", "Register household", [
      { name: "name", label: "Household name", type: "text", required: true },
      { name: "category", label: "Kind", type: "select", required: true, defaultValue: "family_residence", options: CATEGORIES.map((c) => ({ value: c, label: label(c) })) },
      { name: "location", label: "Town or area", type: "text" },
    ], (v) => call("/", "POST", { name: text(v, "name"), category: text(v, "category"), location: text(v, "location") }));
  }

  return (
    <div>
      <PageHeader
        title="Households"
        intro="Who lives where, and how each household runs."
        note="Living in a household doesn't make anyone an owner of the property, and household roles give only the powers listed."
        action={canCreate ? <NewButton onClick={newHousehold}>Register a household</NewButton> : undefined}
      />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      <ListDetail
        open={Boolean(recordId)}
        onBack={() => { selectHousehold(null); setOpen(null); }}
        crumb={open && open.id === recordId ? open.name : null}
        placeholder="Choose a household to see who lives there, its rules and how it runs."
        list={
          <>
            <div className="filters" role="group" aria-label="Filter households">
              <div className="filters-people">
                <PeopleField label="Who lives there" value={filterPeople} onChange={setFilterPeople} />
              </div>
              <SearchSelect aria-label="Kind" value={filterKind} onChange={(e) => setFilterKind(e.target.value)}>
                <option value="">Any kind</option>
                {CATEGORIES.map((c) => <option key={c} value={c}>{label(c)}</option>)}
              </SearchSelect>
              <label className="check"><input type="checkbox" checked={openRepairs} onChange={(e) => setOpenRepairs(e.target.checked)} /><span>Open repairs</span></label>
            </div>
            <RecordList
              label="Households"
              selectedId={recordId}
              onOpen={(id) => selectHousehold(id)}
              empty="You aren't part of any household here."
              items={list.map((h) => ({
                id: h.id,
                title: h.name,
                facts: [label(h.category), h.location || null, h.my_view === "admin" ? "Administrator" : h.my_powers.length ? `You: ${h.my_powers.map(label).join(", ")}` : label(h.my_view)],
              }))}
            />
          </>
        }
        detail={open && open.id === recordId ? (
          <article className="household">
            <DetailHeader title={open.name} />


          <Split label="Household" start={params.get("ops") ? "Running the home" : undefined}>
            {open.members ? (
              <Part label="Occupants">
                <section aria-label="Occupants">
                  <div className="section-head">
                    <h3>Occupants</h3>
                    {can("manage_membership") ? <Button type="button" variant="secondary" size="small" onClick={() => dialog("Add an occupant", "Add occupant", [
                      { name: "person_ids", label: "Family members", type: "people", valueKey: "person_id", required: true, taken: (open.members || []).filter((m) => !m.ended_on && m.person_id).map((m) => m.person_id as string) },
                      { name: "occupancy", label: "Lives here as", type: "select", required: true, defaultValue: "permanent_resident", options: OCCUPANCY.map((o) => ({ value: o, label: label(o) })) },
                    ], (v) => addEach("person_ids", Array.isArray(v.person_ids) ? v.person_ids : [], personName, (id) => call(`/${open.id}/members/`, "POST", { person_id: id, occupancy: text(v, "occupancy") })))}>Add occupants</Button> : null}
                  </div>
                  {open.members.length ? (
                    <ul className="plain-list">
                      {occupantsOf(open.members).map((m) => (
                        <li key={m.id}>
                          <span><strong>{m.name}</strong> <span className="muted small">{label(m.occupancy)}{m.ended_on ? ` · left ${m.ended_on}` : ""}</span></span>
                          <span className="cluster">
                            <Status tone={statusTone(m.status)}>{label(m.status)}</Status>
                            {can("manage_membership") && ["active", "temporarily_absent", "departing"].includes(m.status) ? (
                              <ActionMenu label={`Actions for ${m.name}`} actions={[
                                { label: "End membership", destructive: true, onSelect: () => dialog(`End ${m.name}'s membership`, "End membership", [{ name: "reason", label: "Reason", type: "textarea", required: true }],
                                  (v) => call(`/${open.id}/members/${m.id}/status/`, "POST", { status: "ended", reason: text(v, "reason") }), true) },
                              ]} />
                            ) : null}
                          </span>
                        </li>
                      ))}
                    </ul>
                  ) : <p className="empty-line">No occupants recorded.</p>}
                </section>
              </Part>
            ) : null}

            {open.members ? (
              <Part label="Property">
                <section aria-label="Property">
                  <div className="section-head">
                    <h3>Property</h3>
                    {can("manage_information") ? <Button type="button" variant="secondary" size="small" onClick={() => void linkProperty(open)}>Link a property</Button> : null}
                  </div>
                  {open.properties?.length ? (
                    <ul className="plain-list">
                      {open.properties.map((l) => (
                        <li key={l.id || l.property_id}>
                          <span><strong>{l.name || "Property"}</strong> <span className="muted small">{BASES.find(([v]) => v === l.basis)?.[1] || label(l.basis)}{l.is_primary ? " · main home" : ""}</span></span>
                          {l.private_home && l.id && can("manage_information") ? (
                            <Button type="button" variant="secondary" size="small" onClick={() => dialog("Moved out", "Moved out", [], () => call(`/${open.id}/properties/${l.id}/moved-out/`, "POST", {}), true, "The household has moved out of this home. Its owner is told.")}>Moved out</Button>
                          ) : null}
                        </li>
                      ))}
                    </ul>
                  ) : <p className="empty-line">No property linked. Link one so repairs can be passed to property management.</p>}
                  {open.home_asks?.length ? (
                    <>
                      <p className="muted small">Asks to live in a person&apos;s private home (only the person asked can answer):</p>
                      <ul className="plain-list">
                        {open.home_asks.map((a) => <li key={a.id}><span>{formatDate(a.created_at)} · {a.basis_label}</span> <span className="muted small">{a.status_label}</span></li>)}
                      </ul>
                    </>
                  ) : null}
                </section>
              </Part>
            ) : null}

            <Part label="Rules and roles">
              <section aria-label="Household rules">
                <div className="section-head">
                  <h3>Household rules</h3>
                  {can("manage_rules") ? <Button type="button" variant="secondary" size="small" onClick={() => dialog("Draft a household rule", "Save draft", [
                    { name: "category", label: "About", type: "select", required: true, defaultValue: "expectations", options: RULE_CATS.map((c) => ({ value: c, label: label(c) })) },
                    { name: "title", label: "Rule title", type: "text", required: true },
                    { name: "text", label: "The arrangement", type: "textarea", required: true },
                  ], (v) => call(`/${open.id}/rules/`, "POST", { category: text(v, "category"), title: text(v, "title"), text: text(v, "text") }), false, "A rule starts as a draft. It applies once you publish it.")}>Draft a rule</Button> : null}
                </div>
                {open.rules.length ? (
                  <ul className="plain-list">
                    {open.rules.map((r) => (
                      <li key={r.id}>
                        <span>
                          <strong>{r.title}</strong> <span className="muted small">{label(r.category)}</span>
                          <span className="block" style={{ whiteSpace: "pre-wrap" }}>{r.text}</span>
                        </span>
                        <span className="cluster">
                          {r.status !== "in_effect" ? <Status tone={statusTone(r.status)}>{label(r.status)}</Status> : null}
                          {can("manage_rules") && r.status === "draft" ? (
                            <Button type="button" size="small" variant="quiet" onClick={() => void act(() => call(`/${open.id}/rules/${r.id}/`, "POST", { action: "publish" }))}>Publish</Button>
                          ) : null}
                        </span>
                      </li>
                    ))}
                  </ul>
                ) : <p className="empty-line">No rules recorded.</p>}
              </section>

              {open.roles ? (
                <section aria-label="Household roles">
                  <div className="section-head">
                    <h3>Household roles</h3>
                    <Button type="button" variant="secondary" size="small" onClick={() => dialog("Give a household role", "Grant role", [
                      { name: "usernames", label: "People", type: "people", valueKey: "username", required: true, taken: (open.roles || []).filter((r) => !r.revoked_at).map((r) => r.username) },
                      { name: "role", label: "Role", type: "select", required: true, defaultValue: "coordinator", options: ROLES.map((r) => ({ value: r, label: label(r) })) },
                      ...POWERS.map((pw): FieldSpec => ({ name: `p_${pw}`, label: label(pw), type: "checkbox" })),
                    ], (v) => {
                      const powers = POWERS.filter((pw) => v[`p_${pw}`] === true);
                      if (!powers.length) throw new Error("Choose at least one power.");
                      return addEach("usernames", Array.isArray(v.usernames) ? v.usernames : [], usernameName, (username) => call(`/${open.id}/roles/`, "POST", { username, role: text(v, "role"), powers }));
                    }, false, "A role gives only the powers you tick.")}>Give a role</Button>
                  </div>
                  {open.roles.filter((r) => !r.revoked_at).length ? (
                    <ul className="plain-list">
                      {open.roles.filter((r) => !r.revoked_at).map((r) => (
                        <li key={r.id}>
                          <span><strong>{r.username}</strong> <span className="muted small">{r.title || label(r.role)}</span>
                            <span className="muted small block">{r.powers.map(label).join(", ")}</span></span>
                        </li>
                      ))}
                    </ul>
                  ) : <p className="empty-line">No household roles.</p>}
                </section>
              ) : null}
            </Part>
            <Part label="Running the home">
              <Operations key={open.id} householdId={open.id} me={getUsername() || ""}
                residents={occupantsOf(open.members || []).filter((m) => !m.ended_on && m.username).map((m) => ({ value: m.username as string, label: m.name }))}
                hasProperty={!!open.properties?.length} />
            </Part>
                      {/* Documents on this record; hidden when not allowed. */}
                      <Part label="Documents">
                        <RecordDocuments recordType="Household" recordId={open.id} />
                      </Part>
          </Split>
                  </article>
        ) : null}
      />
    </div>
  );
}
