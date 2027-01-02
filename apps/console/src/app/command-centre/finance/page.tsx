"use client";

/**
 * D07 Finance. "Mine" shows what concerns you in any fund (your dues, claims,
 * loans) without access to the fund's books. Each financial entity you can see
 * opens into a workspace; tabs appear only for what your access allows, and
 * the server enforces it regardless.
 */
import { useCallback, useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Lock } from "lucide-react";
import { useCrumb } from "@/components/ui/Crumbs";
import { CRUMB_LEVEL, INNER_PARAMS } from "@/lib/crumbs";
import { askForm } from "@/components/ui/ask";
import { text, type FormValues } from "@/components/ui/FormDialog";
import { LoadState } from "@/components/ui/LoadState";
import { NewButton } from "@/components/ui/NewButton";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { RecordList } from "@/components/ui/RecordList";
import { getToken } from "@/lib/session";
import { CURRENCIES, HOME_CURRENCY } from "@/lib/choices";
import { BanksAndWallets } from "./banks";
import { type Access, type Entity, send } from "./lib";
import { EntityWorkspace } from "./workspace";
import { InvestmentsOverview } from "./investments";
import { PermissionsPage } from "./permissions";
import { FinanceTotals } from "./totals";
import { ChangesPanel } from "./changes";
import { DeletedPlaces } from "@/components/place/PlaceLists";
import { MoneyHistory } from "./MoneyHistory";
import { FamilyDebtPage } from "./familyDebt";
import { groupOfBook } from "./areaMoney";
import { WaitingForYou } from "./waiting";
import { usedByLine } from "@/lib/placeBooks";
import { useRecordOpened } from "@/lib/navigation";
import { SectionNav } from "@/components/ui/SectionNav";

type Run = (fn: () => Promise<unknown>, done?: string, fromDialog?: boolean) => Promise<void>;

const GROUPS = [["funds", "Funds"], ["businesses", "Businesses"], ["properties", "Properties"], ["personal", "Personal"]] as const;
const VIEWS = ["workspaces", "investments", "history", "debt", "permissions", "banks"] as const;
const VIEW_LABELS: Record<(typeof VIEWS)[number], string> = { workspaces: "Workspaces", investments: "Investments", history: "Money history", debt: "Family debt", permissions: "Permissions", banks: "Banks and mobile money" };

const ENTITY_TYPES = [
  { value: "household", label: "Household" },
  { value: "family_fund", label: "Family fund" },
  { value: "purpose_fund", label: "Purpose fund" },
  { value: "branch", label: "Family branch" },
  { value: "trust", label: "Trust" },
];

function accessLabel(a: Access) {
  if (a.owner) return "Owner";
  const parts = [a.manage ? "Manage" : a.view ? "View" : "Totals only", a.approve ? "approve" : ""].filter(Boolean);
  return parts.join(" and ") + (a.via_emergency ? " (emergency, read-only)" : "");
}


export default function FinancePage() {
  const [entities, setEntities] = useState<Entity[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const open = params.get("id");
  useRecordOpened("FinancialEntity", open);

  function setOpen(id: string | null) {
    const query = new URLSearchParams(params.toString());
    if (id) query.set("id", id);
    else query.delete("id");
    INNER_PARAMS.forEach((x) => query.delete(x));
    const next = query.toString();
    const url = next ? `${pathname}?${next}` : pathname;
    if (id) router.push(url, { scroll: false });
    else router.replace(url, { scroll: false });
  }

  const load = useCallback(async () => {
    try {
      // The console has no finances of its own, so "your position" isn't loaded.
      setEntities(await send<Entity[]>("/entities/", "GET"));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load finance");
    }
  }, []);

  useEffect(() => {
    if (getToken()) void Promise.resolve().then(load);
  }, [load]);

  const run: Run = async (fn, done, fromDialog = false) => {
    setError(null);
    setNotice(null);
    try {
      await fn();
    } catch (err) {
      if (fromDialog) throw err;
      setError(err instanceof Error ? err.message : "Something went wrong");
      return;
    }
    if (done) setNotice(done);
    await load();
  };

  function newWorkspace() {
    void askForm({
      title: "New financial workspace",
      intro: "Each workspace keeps its own books. Nobody sees a personal one unless you share it.",
      submitLabel: "Create workspace",
      fields: [
        { name: "name", label: "Name", type: "text", required: true, placeholder: "For example, My money" },
        { name: "entity_type", label: "Kind", type: "select", required: true, defaultValue: "family_fund", options: ENTITY_TYPES },
        { name: "primary_currency", label: "Currency", type: "select", required: true, defaultValue: HOME_CURRENCY, options: CURRENCIES },
        { name: "purpose", label: "Purpose", type: "text", help: "For a fund." },
        { name: "restricted", label: "Restricted to its purpose", type: "checkbox", help: "For a fund." },
      ],
      onSubmit: (v: FormValues) => {
        // The console holds no position of its own, so there is no Person kind here.
        return run(async () => {
          const made = await send<{ id: string }>("/entities/", "POST", {
          name: text(v, "name"), entity_type: text(v, "entity_type"), primary_currency: text(v, "primary_currency").toUpperCase(),
          purpose: text(v, "purpose"), restricted: v.restricted === true,
          });
          setOpen(made.id);  // its page says who can use it, and offers to give access
        }, `Created ${text(v, "name")}.`, true);
      },
    });
  }

  const current = entities?.find((e) => e.id === open) || null;
  // Workspaces, or every investment across them.
  // ...and who can do what in each fund (finance plan, Part B).
  const view = VIEWS.find((v) => v === params.get("view")) || "workspaces";
  function setView(next: string) {
    const query = new URLSearchParams(params.toString());
    if (next === "workspaces") query.delete("view");
    else query.set("view", next);
    query.delete("debt");
    query.delete("investment");
    const qs = query.toString();
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  }

  const viewLabel = VIEW_LABELS[view];
  // A book is the first level of the trail. Without one, a view other than Workspaces is.
  useCrumb(CRUMB_LEVEL.record, current?.name, () => setOpen(null), Boolean(current));
  useCrumb(CRUMB_LEVEL.record, viewLabel, () => setView("workspaces"), !current && view !== "workspaces");

  if (current) {
    return (
      <div>
        {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
        <EntityWorkspace key={current.id} entity={current} onChanged={load} />
      </div>
    );
  }


  return (
    <div className="finance">
      <PageHeader
        title="Finance"
        intro="Every family fund and its books: dues, claims, loans and payments for anyone in the family."
        note={<><Lock size={12} aria-hidden="true" /><span>Personal books stay private unless their owner grants you read-only access. Expected amounts never count as money received.</span></>}
        action={
          <div className="cluster">
            <NewButton onClick={newWorkspace}>New workspace</NewButton>
          </div>
        }
      />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {notice ? <Notice onDismiss={() => setNotice(null)}>{notice}</Notice> : null}

      <SectionNav label="Finance views" value={view} onChange={(id) => setView(id as typeof view)}
        sections={[{ id: "workspaces", label: "Workspaces" }, { id: "investments", label: "Investments" }, { id: "history", label: "Money history" }, { id: "debt", label: "Family debt" }, { id: "permissions", label: "Permissions" }, { id: "banks", label: "Banks and mobile money" }]} />
      {view === "permissions" ? <PermissionsPage /> : null}
      {view === "banks" ? <BanksAndWallets /> : null}
      {view === "debt" ? <FamilyDebtPage /> : null}
      {view === "history" ? (
        entities ? <MoneyHistory books={entities.filter((e) => e.access.view)} /> : <LoadState label="Loading money history" />
      ) : null}
      {view === "investments" ? (
        entities ? <InvestmentsOverview books={entities.filter((e) => e.access.view).map((e) => ({ id: e.id, name: e.name, primary_currency: e.primary_currency }))} /> : <LoadState label="Loading investments" />
      ) : null}

      {view === "workspaces" ? <>
      {/* The console has no finances of its own: each fund's
          Contributions, Claims and Loans tabs show everyone's, with a person filter. */}

      {/* Nothing shows unless money was sent to be recorded and the console may answer it. */}
      <WaitingForYou />

      <FinanceTotals onOpenInvestments={() => setView("investments")} onOpenDebt={() => setView("debt")} onOpenHistory={() => setView("history")} />

      {/* Nothing shows here unless something is waiting, or a book was deleted in the last few days. */}
      <ChangesPanel onChanged={() => void load()} />

      <section aria-label="Financial workspaces" className="finance-workspaces">
        {!entities ? <LoadState label="Loading workspaces" /> : (entities.length ? GROUPS : GROUPS.slice(0, 1)).map(([group, label]) => {
          const books = entities.filter((e) => groupOfBook(e) === group);
          if (entities.length && !books.length) return null;
          return <div key={group}>
          <div className="section-head"><h2>{label}</h2></div>
          <RecordList
            label={label}
            onOpen={setOpen}
            empty="No family funds yet."
            items={books.map((e) => ({
              id: e.id,
              title: e.name,
              facts: [e.owner ? `${e.owner}'s` : e.entity_type_label, e.primary_currency, accessLabel(e.access), e.restricted ? "Restricted fund" : null, usedByLine(e.used_by_places) || null],
              status: e.status !== "active" ? e.status : null,
            }))}
          />
          </div>;
        })}
      </section>
      <ChangesPanel deleted onChanged={() => void load()} />
      <DeletedPlaces />
      </> : null}
    </div>
  );
}
