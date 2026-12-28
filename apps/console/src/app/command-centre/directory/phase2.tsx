"use client";

/**
 * D18 phases 2–4: reviews, requests, subscriptions and collections.
 * A review is not a guarantee. A decision only records a view.
 * An active subscription is not proof of payment.
 */
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { apiFetch } from "@/lib/api";
import { askForm } from "@/components/ui/ask";
import { ActionMenu, type MenuAction } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { Notice } from "@/components/ui/Notice";
import { Status } from "@/components/ui/Status";
import { getFamilyGroupId, getToken, getUsername } from "@/lib/session";
import { formatDate, labelFor, statusTone } from "@/lib/format";
import { CURRENCIES, HOME_CURRENCY } from "@/lib/choices";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { useToast } from "@/components/ui/Toast";
import { addEach, usePersonNames } from "@/lib/addMany";

export type PhaseSection = "reviews" | "requests" | "subscriptions" | "collections";

type Opt = { id: string; name: string };
type Perms = { administer: boolean; approve: boolean; verify: boolean; block: boolean };
type Review = {
  id: string;
  author: string;
  rating: number | null;
  body: string;
  basis: string;
  moderation: string;
  not_a_guarantee: string;
  advantages: string;
  disadvantages: string;
};
type Guide = { id: string; kind: string; title: string; body: string; version: number; author: string };
type DirRequest = {
  id: string;
  request_type: string;
  requester: string;
  reason: string;
  status: string;
  decision: string | null;
  rationale: string;
  effect: string;
  effect_note: string;
  estimated_cost: string;
};
type Subscription = {
  id: string;
  name: string;
  scope: string;
  status: string;
  tier: string;
  seats: number | null;
  renewal_on: string | null;
  trial_ends_on: string | null;
  currency: string;
  payment_confirmed: boolean;
  payment_note: string;
  account_owner: string;
  can_edit: boolean;
};
type Collection = {
  id: string;
  name: string;
  kind: string;
  owner: string;
  can_edit: boolean;
  items: { id: string; kind: string; target_id: string; name: string }[];
};

const label = (s: string) => labelFor(s);
const NO_PERMS: Perms = { administer: false, approve: false, verify: false, block: false };
const choices = (values: string[]) => values.map((v) => ({ value: v, label: label(v) }));

function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}
function call<T>(path: string, method = "GET", body?: unknown) {
  return apiFetch<T>(`/directory${path}`, { method, ...ctx(), body: body === undefined ? undefined : JSON.stringify(body) });
}
const message = (err: unknown) => (err instanceof Error ? err.message : "Something went wrong");

/** A form dialog that writes, then reloads; errors stay in the dialog. */
function writeForm(title: string, submitLabel: string, fields: FieldSpec[], send: (v: FormValues) => Promise<unknown>, after: () => unknown, opts?: { intro?: string; destructive?: boolean }) {
  void askForm({
    title, submitLabel, fields, intro: opts?.intro, destructive: opts?.destructive,
    onSubmit: async (v) => {
      await send(v);
      void after();
    },
  });
}

function Frame({ note, action, error, onDismiss, info, onInfoDismiss, children }: { note: string; action?: ReactNode; error: string | null; onDismiss: () => void; info?: string | null; onInfoDismiss?: () => void; children: ReactNode }) {
  return (
    <section className="dir-phase">
      <div className="section-head">
        <p className="muted small">{note}</p>
        {action}
      </div>
      {error ? <Notice tone="error" onDismiss={onDismiss}>{error}</Notice> : null}
      {info ? <Notice onDismiss={onInfoDismiss}>{info}</Notice> : null}
      {children}
    </section>
  );
}

export function DirectoryPhase2({ section }: { section: PhaseSection }) {
  if (section === "reviews") return <ReviewsSection />;
  if (section === "requests") return <RequestsSection />;
  if (section === "subscriptions") return <SubscriptionsSection />;
  return <CollectionsSection />;
}

function ReviewsSection() {
  const [apps, setApps] = useState<Opt[]>([]);
  const [providers, setProviders] = useState<Opt[]>([]);
  const [perms, setPerms] = useState<Perms>(NO_PERMS);
  const [targetKind, setTargetKind] = useState<"application" | "provider" | "service">("application");
  const [targetId, setTargetId] = useState("");
  const [reviews, setReviews] = useState<Review[]>([]);
  // A service is picked by its provider, then by name, not typed as an ID.
  const [serviceProvider, setServiceProvider] = useState("");
  const [services, setServices] = useState<Opt[]>([]);
  const [guides, setGuides] = useState<Guide[]>([]);
  // Confirmation after a decision.
  const [info, setInfo] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Every save says so.
  const toast = useToast();
  const me = getUsername();

  useEffect(() => {
    if (!getToken()) return;
    void (async () => {
      try {
        const [a, p, perm] = await Promise.all([call<Opt[]>("/applications/"), call<Opt[]>("/providers/"), call<Perms>("/my-permissions/")]);
        setApps(a);
        setProviders(p);
        setPerms(perm);
      } catch (err) {
        setError(message(err));
      }
    })();
  }, []);

  const reviewPath = targetKind === "application" ? `/applications/${targetId}/reviews/` : targetKind === "provider" ? `/providers/${targetId}/reviews/` : `/services/${targetId}/reviews/`;
  const loadTarget = useCallback(async () => {
    if (!targetId) {
      setReviews([]);
      setGuides([]);
      return;
    }
    const path = targetKind === "application" ? `/applications/${targetId}/reviews/` : targetKind === "provider" ? `/providers/${targetId}/reviews/` : `/services/${targetId}/reviews/`;
    setReviews(await call<Review[]>(path));
    if (targetKind === "application") setGuides(await call<Guide[]>(`/applications/${targetId}/guides/`));
    else setGuides([]);
  }, [targetId, targetKind]);

  useEffect(() => {
    if (!getToken() || !targetId) return;
    void Promise.resolve().then(loadTarget).catch((err) => setError(message(err)));
  }, [loadTarget, targetId]);

  async function moderate(id: string, body: Record<string, unknown>) {
    setError(null);
    try {
      await call(`/reviews/${id}/moderate/`, "POST", body);
      setInfo(body.basis === "family_approved" ? "Marked as a family recommendation." : "Review updated.");
      await loadTarget();
    } catch (err) {
      setError(message(err));
    }
  }

  function writeReview() {
    const bases = ["personal_recommendation", "user_review", ...(perms.approve ? ["family_approved", "department_approved"] : [])];
    writeForm("Write a review", "Save review", [
      { name: "basis", label: "Kind of review", type: "select", required: true, defaultValue: "user_review", options: choices(bases) },
      { name: "rating", label: "Rating", type: "select", placeholder: "No rating", options: ["1", "2", "3", "4", "5"].map((n) => ({ value: n, label: `${n} of 5` })) },
      { name: "body", label: "What you actually think", type: "textarea" },
      { name: "advantages", label: "Advantages", type: "text" },
      { name: "disadvantages", label: "Disadvantages", type: "text" },
      { name: "use_cases", label: "Use cases", type: "text" },
      { name: "alternatives", label: "Alternatives", type: "text" },
      { name: "department_scope_note", label: "Which department this is for", type: "text", help: "Only for a department recommendation." },
    ], (v) => {
      if (!text(v, "body") && !text(v, "rating")) throw new Error("Write something or give a rating.");
      const body: Record<string, unknown> = {
        basis: text(v, "basis"), body: text(v, "body"), advantages: text(v, "advantages"), disadvantages: text(v, "disadvantages"),
        use_cases: text(v, "use_cases"), alternatives: text(v, "alternatives"),
      };
      if (text(v, "rating")) body.rating = Number(text(v, "rating"));
      if (text(v, "basis") === "department_approved") body.department_scope_note = text(v, "department_scope_note");
      return call(reviewPath, "POST", body);
    }, () => { toast("Review saved."); return loadTarget(); }, { intro: "A review is one person's view. It doesn't change the catalogue status." });
  }

  const options = targetKind === "provider" ? providers : apps;
  return (
    <Frame
      note="A review is one person’s view. It is not a guarantee of security, quality or suitability, and it does not change catalogue status."
      action={targetId ? <Button type="button" variant="secondary" size="small" onClick={writeReview}>Write a review</Button> : null}
      error={error} onDismiss={() => setError(null)} info={info} onInfoDismiss={() => setInfo(null)}
    >
      <div className="filters" aria-label="What to review">
        <SearchSelect aria-label="Kind" value={targetKind} onChange={(e) => { setTargetKind(e.target.value as typeof targetKind); setTargetId(""); setServiceProvider(""); setServices([]); setReviews([]); setGuides([]); }}>
          <option value="application">Application</option>
          <option value="provider">Provider</option>
          <option value="service">Service</option>
        </SearchSelect>
        {targetKind === "service" ? (
          <>
            <SearchSelect aria-label="Provider" value={serviceProvider} onChange={(e) => {
              const pid = e.target.value;
              setServiceProvider(pid);
              setTargetId("");
              setServices([]);
              if (pid) call<{ services?: Opt[] }>(`/providers/${pid}/`).then((d) => setServices(d.services || [])).catch((err) => setError(message(err)));
            }}>
              <option value="">Choose a provider</option>
              {providers.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
            </SearchSelect>
            <SearchSelect aria-label="Service" value={targetId} disabled={!serviceProvider} onChange={(e) => setTargetId(e.target.value)}>
              <option value="">{serviceProvider && !services.length ? "No services listed" : "Choose a service"}</option>
              {services.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
            </SearchSelect>
          </>
        ) : (
          <SearchSelect aria-label={targetKind === "provider" ? "Provider" : "Application"} value={targetId} onChange={(e) => setTargetId(e.target.value)}>
            <option value="">Choose one</option>
            {options.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
          </SearchSelect>
        )}
      </div>
      {targetId ? (
        reviews.length ? (
          <ul className="plain-list">
            {reviews.map((r) => {
              const mine = r.author === me;
              const actions: MenuAction[] = [
                { label: "Mark as a family recommendation", hidden: !(perms.approve && !mine && r.basis !== "family_approved"), onSelect: () => void moderate(r.id, { basis: "family_approved" }) },
                { label: "Mark as a department recommendation", hidden: !(perms.approve && !mine), onSelect: () => writeForm("Department recommendation", "Mark", [
                  { name: "note", label: "Department this applies to", type: "text", required: true },
                ], (v) => call(`/reviews/${r.id}/moderate/`, "POST", { basis: "department_approved", department_scope_note: text(v, "note") }), () => { setInfo("Marked as a department recommendation."); return loadTarget(); }) },
                ...(perms.administer ? ["visible", "hidden", "removed"].filter((m) => m !== r.moderation).map((m): MenuAction => ({
                  label: m === "visible" ? "Show" : m === "hidden" ? "Hide" : "Remove", destructive: m === "removed", onSelect: () => void moderate(r.id, { moderation: m }),
                })) : []),
              ];
              return (
                <li key={r.id}>
                  <span>
                    <strong>{r.author}</strong> <span className="muted small">{label(r.basis)}{r.rating ? ` · ${r.rating} of 5` : ""}</span>
                    {r.body ? <span className="block">{r.body}</span> : null}
                    {r.advantages ? <span className="muted small block">Advantages: {r.advantages}</span> : null}
                    {r.disadvantages ? <span className="muted small block">Disadvantages: {r.disadvantages}</span> : null}
                    <span className="muted small block">{r.not_a_guarantee}</span>
                  </span>
                  <span className="cluster">
                    {r.moderation !== "visible" ? <Status tone="warning">{label(r.moderation)}</Status> : null}
                    {actions.some((a) => !a.hidden) ? <ActionMenu label={`Moderate the review by ${r.author}`} actions={actions} /> : null}
                  </span>
                </li>
              );
            })}
          </ul>
        ) : <p className="empty-line">No reviews you can see.</p>
      ) : <p className="empty-line">Choose what to read reviews for.</p>}

      {targetKind === "application" && targetId ? (
        <section aria-label="Guides">
          <div className="section-head">
            <h3>Guides</h3>
            <Button type="button" variant="secondary" size="small" onClick={() => writeForm("Add a guide", "Add guide", [
              { name: "kind", label: "Kind", type: "select", required: true, defaultValue: "getting_started", options: choices(["getting_started", "install", "account_setup", "configuration", "usage"]) },
              { name: "title", label: "Guide title", type: "text", required: true },
              { name: "body", label: "Steps", type: "textarea", required: true, help: "No passwords or keys." },
            ], (v) => call(`/applications/${targetId}/guides/`, "POST", { kind: text(v, "kind"), title: text(v, "title"), body: text(v, "body") }), () => { toast("Guide added."); return loadTarget(); })}>Add a guide</Button>
          </div>
          {guides.length ? (
            <ul className="plain-list">
              {guides.map((g) => (
                <li key={g.id}>
                  <span><strong>{g.title}</strong> <span className="muted small">{label(g.kind)} · v{g.version} · {g.author}</span>
                    <span className="block" style={{ whiteSpace: "pre-wrap" }}>{g.body}</span></span>
                </li>
              ))}
            </ul>
          ) : <p className="empty-line">No guides yet.</p>}
        </section>
      ) : null}
    </Frame>
  );
}

const REQUEST_TYPES = ["add_application", "review_application", "use_restricted", "add_provider", "verify_provider", "new_category", "evaluate_subscription", "replace_listing", "retire_listing"];

function RequestsSection() {
  const [rows, setRows] = useState<DirRequest[]>([]);
  const [perms, setPerms] = useState<Perms>(NO_PERMS);
  const [error, setError] = useState<string | null>(null);
  // Every save says so.
  const toast = useToast();
  const [info, setInfo] = useState<string | null>(null);
  const me = getUsername();

  const load = useCallback(async () => {
    const [list, p] = await Promise.all([call<DirRequest[]>("/requests/"), call<Perms>("/my-permissions/")]);
    setRows(list);
    setPerms(p);
  }, []);
  useEffect(() => {
    if (!getToken()) return;
    void Promise.resolve().then(load).catch((err) => setError(message(err)));
  }, [load]);

  function newRequest() {
    writeForm("New request", "Submit request", [
      { name: "request_type", label: "What you're asking for", type: "select", required: true, defaultValue: "add_application", options: choices(REQUEST_TYPES) },
      { name: "scope", label: "For", type: "select", required: true, defaultValue: "family", options: [{ value: "family", label: "The whole family" }, { value: "personal", label: "Just me" }, { value: "department", label: "A department" }] },
      { name: "reason", label: "Reason", type: "textarea", required: true },
      { name: "intended_users", label: "Intended users", type: "text" },
      { name: "justification", label: "Justification", type: "textarea" },
      { name: "estimated_cost", label: "Estimated cost", type: "text", help: "A note, not a payment." },
      { name: "evidence", label: "Evidence", type: "text" },
      { name: "alternatives", label: "Alternatives", type: "text" },
      { name: "risks", label: "Risks", type: "text" },
    ], (v) => call("/requests/", "POST", {
      request_type: text(v, "request_type"), reason: text(v, "reason"), intended_users: text(v, "intended_users"), scope: text(v, "scope"),
      justification: text(v, "justification"), estimated_cost: text(v, "estimated_cost"), evidence: text(v, "evidence"),
      alternatives: text(v, "alternatives"), risks: text(v, "risks"),
    }), () => { toast("Request submitted."); return load(); }, { intro: "A request records a decision only. Nothing is installed, bought or granted by it." });
  }

  return (
    <Frame
      note="A request records a decision only. It does not install an app, create a subscription, post money, grant access, or change a listing."
      action={<Button type="button" variant="secondary" size="small" onClick={newRequest}>New request</Button>}
      error={error} onDismiss={() => setError(null)} info={info} onInfoDismiss={() => setInfo(null)}
    >
      {rows.length ? (
        <ul className="plain-list">
          {rows.map((r) => {
            const open = r.status === "submitted" || r.status === "under_review";
            const actions: MenuAction[] = [
              { label: "Record a decision", hidden: !(r.requester !== me && open && (perms.approve || perms.verify)), onSelect: () => writeForm("Record a decision", "Record decision", [
                { name: "decision", label: "Decision", type: "select", required: true, defaultValue: "approved", options: choices(["approved", "declined", "deferred"]) },
                { name: "rationale", label: "Rationale", type: "textarea", required: true },
              ], (v) => call(`/requests/${r.id}/decide/`, "POST", { decision: text(v, "decision"), rationale: text(v, "rationale") }), () => { setInfo("Decision recorded."); return load(); }) },
              { label: "Withdraw", destructive: true, hidden: !(r.requester === me && open), onSelect: () => {
                setError(null);
                void call(`/requests/${r.id}/withdraw/`, "POST", {}).then(() => { setInfo("Request withdrawn."); return load(); }).catch((err) => setError(message(err)));
              } },
            ];
            return (
              <li key={r.id}>
                <span>
                  <strong>{label(r.request_type)}</strong> <span className="muted small">{r.requester}</span>
                  <span className="block">{r.reason}</span>
                  {r.effect_note ? <span className="muted small block">{r.effect_note}</span> : null}
                </span>
                <span className="cluster">
                  {r.decision ? <Status tone={statusTone(r.decision)}>{label(r.decision)}</Status> : null}
                  <Status tone={statusTone(r.status)}>{label(r.status)}</Status>
                  {actions.some((a) => !a.hidden) ? <ActionMenu label={`Actions for the request ${label(r.request_type)}`} actions={actions} /> : null}
                </span>
              </li>
            );
          })}
        </ul>
      ) : <p className="empty-line">No requests.</p>}
    </Frame>
  );
}

function shareField(): FieldSpec[] {
  return [{ name: "usernames", label: "Share with", type: "people", valueKey: "username", required: true }];
}

function SubscriptionsSection() {
  const personName = usePersonNames("username");
  const [rows, setRows] = useState<Subscription[]>([]);
  const [error, setError] = useState<string | null>(null);
  // Every save says so.
  const toast = useToast();
  const load = useCallback(async () => {
    setRows(await call<Subscription[]>("/subscriptions/"));
  }, []);
  useEffect(() => {
    if (!getToken()) return;
    void Promise.resolve().then(load).catch((err) => setError(message(err)));
  }, [load]);

  function record() {
    writeForm("Record a subscription", "Save subscription", [
      { name: "name", label: "Name", type: "text", required: true },
      { name: "scope", label: "For", type: "select", required: true, defaultValue: "family", options: [{ value: "family", label: "The whole family" }, { value: "personal", label: "Just me" }] },
      { name: "status", label: "Status", type: "select", required: true, defaultValue: "active", options: choices(["trial", "active", "cancelled", "expired", "lifetime"]) },
      { name: "renewal_frequency", label: "Renews", type: "select", required: true, defaultValue: "monthly", options: choices(["none", "weekly", "monthly", "quarterly", "yearly", "lifetime"]) },
      { name: "tier", label: "Tier", type: "text" },
      { name: "seats", label: "Seats", type: "number", min: 0, step: 1 },
      { name: "currency", label: "Currency", type: "select", defaultValue: HOME_CURRENCY, options: CURRENCIES },
      { name: "renewal_on", label: "Next renewal", type: "date" },
      { name: "trial_ends_on", label: "Trial ends", type: "date" },
      { name: "pricing_reference", label: "Pricing reference", type: "text" },
      { name: "finance_reference", label: "Finance reference", type: "text", help: "A reference only. It doesn't pay anything." },
      { name: "support_url", label: "Support link", type: "url" },
      { name: "catalogue_administrator", label: "Catalogue administrator", type: "person" },
      { name: "renewal_instructions", label: "Renewal instructions", type: "textarea", help: "No passwords." },
      { name: "notes", label: "Notes", type: "textarea", help: "No passwords or keys." },
    ], (v) => call("/subscriptions/", "POST", {
      name: text(v, "name"), scope: text(v, "scope"), status: text(v, "status"), tier: text(v, "tier"), renewal_frequency: text(v, "renewal_frequency"),
      currency: text(v, "currency"), pricing_reference: text(v, "pricing_reference"), renewal_instructions: text(v, "renewal_instructions"),
      notes: text(v, "notes"), finance_reference: text(v, "finance_reference"), support_url: text(v, "support_url") || undefined,
      renewal_on: text(v, "renewal_on") || undefined, trial_ends_on: text(v, "trial_ends_on") || undefined,
      catalogue_administrator: text(v, "catalogue_administrator") || undefined, seats: text(v, "seats") ? Number(text(v, "seats")) : undefined,
    }), () => { toast("Subscription recorded."); return load(); });
  }

  return (
    <Frame
      note="This is catalogue information. Active is not proof of payment, and a reminder is not confirmation that anyone paid or that the provider renewed."
      action={<Button type="button" variant="secondary" size="small" onClick={record}>Record a subscription</Button>}
      error={error} onDismiss={() => setError(null)}
    >
      {rows.length ? (
        <ul className="plain-list">
          {rows.map((s) => (
            <li key={s.id}>
              <span>
                <strong>{s.name}</strong> <span className="muted small">{s.scope === "family" ? "Family" : "Personal"}{s.tier ? ` · ${s.tier}` : ""}</span>
                <span className="muted small block">
                  {[s.seats != null ? `${s.seats} seats` : null, s.currency, s.renewal_on ? `Renews ${formatDate(s.renewal_on)}` : null,
                    s.trial_ends_on ? `Trial ends ${formatDate(s.trial_ends_on)}` : null, `Owner ${s.account_owner}`].filter(Boolean).join(" · ")}
                </span>
                <span className="muted small block">{s.payment_note} Payment confirmed: {s.payment_confirmed ? "yes" : "no"}.</span>
              </span>
              <span className="cluster">
                <Status tone={statusTone(s.status)}>{label(s.status)}</Status>
                {s.can_edit ? <ActionMenu label={`Actions for ${s.name}`} actions={[
                  { label: "Share", onSelect: () => writeForm(`Share ${s.name}`, "Share", shareField(), (v) => addEach("usernames", Array.isArray(v.usernames) ? v.usernames : [], personName, (username) => call(`/subscriptions/${s.id}/share/`, "POST", { username })), () => { toast(`${s.name} shared.`); return load(); }) },
                ]} /> : null}
              </span>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">No subscriptions you can see.</p>}
    </Frame>
  );
}

function CollectionsSection() {
  const personName = usePersonNames("username");
  const [rows, setRows] = useState<Collection[]>([]);
  const [apps, setApps] = useState<Opt[]>([]);
  const [providers, setProviders] = useState<Opt[]>([]);
  const [error, setError] = useState<string | null>(null);
  // Every save says so.
  const toast = useToast();

  const load = useCallback(async () => {
    const [cols, a, p] = await Promise.all([call<Collection[]>("/collections/"), call<Opt[]>("/applications/"), call<Opt[]>("/providers/")]);
    setRows(cols);
    setApps(a);
    setProviders(p);
  }, []);
  useEffect(() => {
    if (!getToken()) return;
    void Promise.resolve().then(load).catch((err) => setError(message(err)));
  }, [load]);

  function addItem(c: Collection) {
    const items = [
      ...apps.map((a) => ({ value: `application:${a.id}`, label: `${a.name} (application)` })),
      ...providers.map((p) => ({ value: `provider:${p.id}`, label: `${p.name} (provider)` })),
    ];
    writeForm(`Add to ${c.name}`, "Add", [
      { name: "item", label: "Application or provider", type: "select", required: true, placeholder: "Choose", options: items },
    ], (v) => {
      const [kind, id] = text(v, "item").split(":");
      return call(`/collections/${c.id}/items/`, "POST", kind === "application" ? { application_id: id } : { provider_id: id });
    }, () => { toast(`Added to ${c.name}.`); return load(); });
  }

  return (
    <Frame
      note="Personal collections stay private unless you share them. A family collection hides any item you are not allowed to see."
      action={<Button type="button" variant="secondary" size="small" onClick={() => writeForm("New collection", "Create", [
        { name: "name", label: "Name", type: "text", required: true },
        { name: "kind", label: "Kind", type: "select", required: true, defaultValue: "personal", options: [{ value: "personal", label: "Personal" }, { value: "family", label: "Family" }] },
      ], (v) => call("/collections/", "POST", { name: text(v, "name"), kind: text(v, "kind") }), () => { toast("Collection created."); return load(); })}>New collection</Button>}
      error={error} onDismiss={() => setError(null)}
    >
      {rows.length ? (
        <div className="tenancies">
          {rows.map((c) => (
            <article key={c.id} className="tenancy" aria-label={`Collection ${c.name}`}>
              <div className="section-head">
                <h4 className="tenancy-name">{c.name} <span className="muted small">{c.kind === "family" ? "Family" : "Personal"} · {c.owner}</span></h4>
                {c.can_edit ? (
                  <ActionMenu label={`Actions for ${c.name}`} actions={[
                    { label: "Add an item", onSelect: () => addItem(c) },
                    { label: "Share", hidden: c.kind !== "personal", onSelect: () => writeForm(`Share ${c.name}`, "Share", shareField(), (v) => addEach("usernames", Array.isArray(v.usernames) ? v.usernames : [], personName, (username) => call(`/collections/${c.id}/share/`, "POST", { username })), () => { toast(`${c.name} shared.`); return load(); }) },
                  ]} />
                ) : null}
              </div>
              {c.items.length ? (
                <ul className="plain-list">
                  {c.items.map((item) => <li key={item.id}><span>{item.name} <span className="muted small">{label(item.kind)}</span></span></li>)}
                </ul>
              ) : <p className="empty-line">Nothing in this collection that you can see.</p>}
            </article>
          ))}
        </div>
      ) : <p className="empty-line">No collections yet.</p>}
    </Frame>
  );
}
