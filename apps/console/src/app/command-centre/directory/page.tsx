"use client";

/**
 * D18 Directory (Phase 1): the family's catalogue of applications and service
 * providers. A listing is information, not a subscription, an approval or
 * access. Passwords and keys belong in the Vault, never here.
 */
import { PeopleField, usePeopleFilter } from "@/components/ui/PeopleFilter";
import { askForm } from "@/components/ui/ask";
import { useToast } from "@/components/ui/Toast";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { DetailHeader, DetailSection } from "@/components/ui/Detail";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { Button } from "@/components/ui/Button";
import { Status } from "@/components/ui/Status";
import { ListDetail } from "@/components/ui/ListDetail";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { PersonPicker } from "@/components/ui/PersonPicker";
import { RecordList } from "@/components/ui/RecordList";
import { SectionNav } from "@/components/ui/SectionNav";
import { useCallback, useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { DirectoryPhase2, type PhaseSection } from "./phase2";
import { formatDate, labelFor } from "@/lib/format";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { Part, Split } from "@/components/ui/Split";

type Category = { id: string; kind: string; name: string };
type Listing = {
  id: string;
  name: string;
  description: string;
  category: { id: string; name: string } | null;
  tags: string[];
  website: string;
  scope: string;
  catalogue_owner: string;
  catalogue_owner_name?: string;
  can_edit: boolean;
  status: string;
  restrictions?: string;
  platforms?: string[];
  provider_type?: string;
  verification?: string;
  services?: { id: string; name: string; areas_served: string; pricing: string }[];
  verifications?: { level: string; what_was_checked: string; checked_by: string; at: string }[];
};
type Perms = { administer: boolean; approve: boolean; verify: boolean; block: boolean };
type Kind = "applications" | "providers";
type Section = "catalogue" | PhaseSection;

const SECTIONS: { id: Section; label: string }[] = [
  { id: "catalogue", label: "Catalogue" },
  { id: "reviews", label: "Reviews" },
  { id: "requests", label: "Requests" },
  { id: "subscriptions", label: "Subscriptions" },
  { id: "collections", label: "Collections" },
];

const APP_STATUSES = ["under_review", "approved", "approved_with_restrictions", "active", "restricted", "deprecated", "retired"];
const label = (s: string) => labelFor(s);

function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}
function call<T>(path: string, method = "GET", body?: unknown) {
  return apiFetch<T>(`/directory${path}`, { method, ...ctx(), body: body === undefined ? undefined : JSON.stringify(body) });
}

export default function DirectoryPage() {
  const [kind, setKind] = useState<Kind>("applications");
  const toast = useToast();
  const [items, setItems] = useState<Listing[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [perms, setPerms] = useState<Perms>({ administer: false, approve: false, verify: false, block: false });
  const [query, setQuery] = useState("");
  const [appliedQuery, setAppliedQuery] = useState("");
  // The administrator view's filters.
  const [people, setPeople] = usePeopleFilter();
  const [category, setCategory] = useState("");
  const [lstatus, setLstatus] = useState("");
  const [open, setOpen] = useState<Listing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const requested = params.get("section") as Section | null;
  const section: Section = SECTIONS.some((x) => x.id === requested) ? (requested as Section) : "catalogue";
  const setSection = (id: Section) => router.replace(id === "catalogue" ? pathname : `${pathname}?section=${id}`, { scroll: false });

  const load = useCallback(async () => {
    try {
      const f = new URLSearchParams();
      if (appliedQuery) f.set("q", appliedQuery);
      if (people.length) f.set("person", people.join(","));
      if (category) f.set("category", category);
      if (lstatus) f.set("status", lstatus);
      const q = f.toString() ? `?${f}` : "";
      const [list, cats, p] = await Promise.all([
        call<Listing[]>(`/${kind}/${q}`),
        call<Category[]>(`/categories/?kind=${kind === "applications" ? "application" : "service"}`),
        call<Perms>("/my-permissions/"),
      ]);
      setItems(list);
      setCategories(cats);
      setPerms(p);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load");
    }
  }, [kind, appliedQuery, people, category, lstatus]);

  useEffect(() => {
    const t = window.setTimeout(() => setAppliedQuery(query), 300);
    return () => window.clearTimeout(t);
  }, [query]);

  useEffect(() => {
    if (getToken()) void Promise.resolve().then(load);
  }, [load]);

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      await load();
      if (open) setOpen(await call<Listing>(`/${kind}/${open.id}/`));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    }
  }

  /** A dialog that writes, then refreshes; errors stay in the dialog. */
  function dialog(title: string, submitLabel: string, fields: FieldSpec[], sendFn: (v: FormValues) => Promise<unknown>, intro?: string, done?: string) {
    void askForm({
      title, submitLabel, fields, intro,
      onSubmit: async (v) => {
        await sendFn(v);
        // Each save says so.
        if (done) toast(done);
        void act(async () => undefined);
      },
    });
  }

  function newListing() {
    const apps = kind === "applications";
    dialog(apps ? "List an application" : "List a service provider", "Add", [
      { name: "name", label: "Name", type: "text", required: true },
      { name: "website", label: "Website", type: "url", placeholder: "https://" },
      { name: "category_id", label: "Category", type: "select", placeholder: "None", options: categories.map((c) => ({ value: c.id, label: c.name })) },
      ...(apps ? [] : [{ name: "provider_type", label: "Kind of provider", type: "select", required: true, defaultValue: "other", options: ["utility", "telecom", "healthcare", "legal", "financial", "education", "contractor", "government", "transport", "retail", "professional", "other"].map((t) => ({ value: t, label: label(t) })) } as FieldSpec]),
      { name: "scope", label: "For", type: "select", required: true, defaultValue: "family", options: [{ value: "family", label: "The whole family" }, { value: "personal", label: "Just me" }] },
      { name: "tags", label: "Tags", type: "text", help: "Separate tags with commas." },
      { name: "description", label: "What it is and what it's for", type: "textarea" },
    ], (v) => {
      const body: Record<string, unknown> = {
        name: text(v, "name"), description: text(v, "description"), website: text(v, "website") || undefined,
        category_id: text(v, "category_id") || undefined, tags: text(v, "tags"), scope: text(v, "scope"),
      };
      if (!apps) body.provider_type = text(v, "provider_type");
      return call(`/${kind}/`, "POST", body);
    }, "Being listed isn't approval. A catalogue administrator reviews it.",
    apps ? "Application listed. A catalogue administrator reviews it." : "Provider listed. A catalogue administrator reviews it.");
  }

  function changeStatus(listing: Listing, next: string) {
    const needsRestrictions = ["approved_with_restrictions", "restricted"].includes(next);
    const needsReason = ["blocked", "retired"].includes(next);
    if (!needsRestrictions && !needsReason) {
      void act(() => call(`/applications/${listing.id}/status/`, "POST", { status: next }));
      return;
    }
    void askForm({
      title: `Mark ${label(next)}`,
      submitLabel: `Mark ${label(next)}`,
      destructive: next === "blocked",
      fields: [{ name: "value", label: needsRestrictions ? "Restrictions" : "Reason", type: "textarea", required: true }],
      onSubmit: async (v) => {
        const body: Record<string, string> = { status: next, [needsRestrictions ? "restrictions" : "reason"]: text(v, "value") };
        await call(`/applications/${listing.id}/status/`, "POST", body);
        await act(async () => undefined);
      },
    });
  }

  const statusChoices = open && kind === "applications"
    ? [...(perms.approve ? APP_STATUSES : []), ...(perms.block ? ["blocked"] : [])].filter((st) => st !== open.status)
    : [];

  return (
    <div>
      <PageHeader
        title="Services"
        intro="Apps and service providers the family uses or recommends."
        note="Being listed isn't approval, a subscription or access. Keep passwords and keys in the Vault."
      />
      <SectionNav crumb={1} label="Services sections" sections={SECTIONS.map((x) => ({ id: x.id, label: x.label }))} value={section} onChange={(id) => setSection(id as Section)} />
      {section !== "catalogue" ? <div className="property-module"><DirectoryPhase2 section={section} /></div> : null}
      {section === "catalogue" ? (
        <>
          {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
          <div className="filters">
            <div className="segmented" role="radiogroup" aria-label="Kind of listing">
              {(["applications", "providers"] as Kind[]).map((k) => (
                <button key={k} type="button" role="radio" aria-checked={kind === k} onClick={() => { setKind(k); setOpen(null); }}>
                  {k === "applications" ? "Applications" : "Service providers"}
                </button>
              ))}
            </div>
            <div className="filters-people">
              <PeopleField label="Added or looked after by" value={people} onChange={setPeople} />
            </div>
            <input aria-label="Search listings" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search" />
            <SearchSelect aria-label="Category" value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="">Any category</option>
              {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </SearchSelect>
            <SearchSelect aria-label="Status" value={lstatus} onChange={(e) => setLstatus(e.target.value)}>
              <option value="">Any status</option>
              {Array.from(new Set(items.map((i) => i.status))).map((st) => <option key={st} value={st}>{labelFor(st)}</option>)}
            </SearchSelect>
            <Button type="button" variant="secondary" size="small" onClick={newListing}>{kind === "applications" ? "List an application" : "List a provider"}</Button>
          </div>
          <ListDetail
            crumbLevel={2}
            open={Boolean(open)}
            onBack={() => setOpen(null)}
            crumb={open?.name}
            placeholder={kind === "applications" ? "Choose an application to see its status and restrictions." : "Choose a provider to see their services and verification."}
            list={
              <>
                <RecordList
                  label={kind === "applications" ? "Applications" : "Service providers"}
                  selectedId={open?.id}
                  onOpen={(id) => void call<Listing>(`/${kind}/${id}/`).then(setOpen).catch((e: Error) => setError(e.message))}
                  empty="Nothing listed yet."
                  items={items.map((x) => ({
                    id: x.id,
                    title: x.name,
                    facts: [x.category?.name, x.scope !== "family" ? label(x.scope) : null,
                      x.catalogue_owner_name ? `Added by ${x.catalogue_owner_name}` : null, x.tags.length ? x.tags.join(", ") : null],
                    status: x.status,
                    flag: x.verification && x.verification !== "unverified" ? { label: label(x.verification), tone: "info" } : null,
                  }))}
                />
              </>
            }
            detail={open ? (
              <article className="property-module">
                <DetailHeader
                  title={open.name}
                  subtitle={[`Listed by ${open.catalogue_owner}`, label(open.scope), open.platforms?.length ? open.platforms.join(", ") : null].filter(Boolean).join(" · ")}
                  status={open.status}
                  menu={statusChoices.length ? (
                    <ActionMenu
                      label="Change status"
                      actions={statusChoices.map((st) => ({ label: `Mark ${label(st)}`, destructive: st === "blocked", onSelect: () => changeStatus(open, st) }))}
                    />
                  ) : null}
                />
                <Split label="Provider" key={open.id}>
                  {open.description || open.website || open.restrictions ? <Part label="About">
                    {open.description ? <p className="prose">{open.description}</p> : null}
                    {open.website ? (
                      <p><a className="link" href={open.website} target="_blank" rel="noreferrer noopener">{open.website}</a></p>
                    ) : null}
                    {open.restrictions ? <p className="notice">Restrictions: {open.restrictions}</p> : null}
                  </Part> : null}
                  {kind === "providers" ? (
                    <Part label="Services">
                      <DetailSection title="Services" isEmpty={!(open.services || []).length} empty="No services listed."
                        action={open.can_edit ? <Button type="button" variant="secondary" size="small" onClick={() => dialog("Add a service", "Add service", [
                          { name: "name", label: "Service", type: "text", required: true },
                          { name: "areas_served", label: "Areas served", type: "text" },
                          { name: "pricing", label: "Pricing", type: "text" },
                        ], (v) => call(`/providers/${open.id}/services/`, "POST", { name: text(v, "name"), areas_served: text(v, "areas_served"), pricing: text(v, "pricing") }))}>Add a service</Button> : undefined}>
                        <ul className="plain-list">
                          {(open.services || []).map((sv) => (
                            <li key={sv.id}>
                              <span>{sv.name}</span>
                              <span className="muted small">{[sv.areas_served, sv.pricing].filter(Boolean).join(" · ")}</span>
                            </li>
                          ))}
                        </ul>
                      </DetailSection>
                    </Part>
                  ) : null}
                  {kind === "providers" ? (
                    <Part label="Verification">
                      <DetailSection title="Verification" isEmpty={!(open.verifications || []).length} empty="Not verified. Using a provider isn't verifying it."
                        action={perms.verify ? <Button type="button" variant="secondary" size="small" onClick={() => dialog("Record a verification", "Record verification", [
                          { name: "level", label: "What was verified", type: "select", required: true, defaultValue: "contact_checked", options: ["identity_checked", "contact_checked", "registration_checked", "credentials_checked", "licence_checked", "family_referenced", "independently_verified", "verification_disputed"].map((l) => ({ value: l, label: label(l) })) },
                          { name: "what_was_checked", label: "What was checked", type: "textarea", required: true },
                          { name: "evidence", label: "Evidence or source", type: "text", required: true },
                        ], (v) => call(`/providers/${open.id}/verify/`, "POST", { level: text(v, "level"), what_was_checked: text(v, "what_was_checked"), evidence: text(v, "evidence") }))}>Record a verification</Button> : undefined}>
                        <ul className="plain-list">
                          {(open.verifications || []).map((v, i) => (
                            <li key={i}>
                              <span>{v.what_was_checked}<span className="muted small block">{v.checked_by} · {formatDate(v.at)}</span></span>
                              <Status tone={v.level === "verification_disputed" ? "danger" : "success"}>{label(v.level)}</Status>
                            </li>
                          ))}
                        </ul>
                      </DetailSection>
                    </Part>
                  ) : null}
                </Split>
              </article>
            ) : null}
          />
        </>
      ) : null}
    </div>
  );
}
