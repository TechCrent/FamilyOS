"use client";

/**
 * D20 Operations: technical health and infrastructure inventory. Technical
 * staff only, and it shows technical facts only, never family data.
 */
import { Status } from "@/components/ui/Status";
import { PageHeader } from "@/components/ui/PageHeader";
import { useCallback, useEffect, useState } from "react";
import { askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { text } from "@/components/ui/FormDialog";
import { labelFor } from "@/lib/format";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { OperationsRecords } from "./phase2";
import { Part, Split } from "@/components/ui/Split";
import { OperationsOverview } from "./Overview";
import { PhoneApps } from "./PhoneApps";
import { ShutdownControl } from "./ShutdownControl";

type Check = {
  key: string;
  name: string;
  kind: string;
  status: "ok" | "degraded" | "down" | "skipped" | "unknown";
  latency_ms: number | null;
  version: string;
  location: string;
  detail: Record<string, unknown>;
};
type Status = { environment: string; overall: Check["status"]; components: Check[] };
type Component = {
  id: string;
  key: string;
  name: string;
  kind: string;
  discovered: boolean;
  version: string;
  location: string;
  responsible: string;
  notes: string;
  last_status: Check["status"];
  last_checked_at: string | null;
};

const TONES: Record<string, "success" | "warning" | "danger" | "neutral"> = {
  ok: "success",
  degraded: "warning",
  down: "danger",
  skipped: "neutral",
  unknown: "neutral",
};
const WORDS: Record<string, string> = { ok: "Healthy", degraded: "Degraded", down: "Down", skipped: "Skipped", unknown: "Unknown" };
const KINDS = ["network", "storage", "backup", "external", "database", "cache", "worker", "scheduler", "application", "client", "other"];

function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}

function Badge({ status }: { status: string }) {
  return (
    <Status tone={TONES[status] || "neutral"}>{WORDS[status] || status}</Status>
  );
}

export default function OperationsPage() {
  const [allowed, setAllowed] = useState<boolean | null>(null);
  const [status, setStatus] = useState<Status | null>(null);
  const [inventory, setInventory] = useState<Component[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [s, inv] = await Promise.all([
        apiFetch<Status>("/ops/status/", ctx()),
        apiFetch<Component[]>("/ops/inventory/", ctx()),
      ]);
      setStatus(s);
      setInventory(inv);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load");
    }
  }, []);

  useEffect(() => {
    if (!getToken()) return;
    apiFetch<{ is_technical_operator?: boolean }>("/auth/session/", ctx())
      .then((s) => {
        setAllowed(Boolean(s.is_technical_operator));
        if (s.is_technical_operator) void load();
      })
      .catch((err: Error) => setError(err.message));
  }, [load]);

  async function runChecks() {
    setBusy(true);
    setError(null);
    try {
      await apiFetch("/ops/checks/run/", { method: "POST", ...ctx() });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Checks failed to run");
    } finally {
      setBusy(false);
    }
  }

  function addComponent() {
    void askForm({
      title: "Record something the checks can't see",
      intro: "For example a router, a backup disk or a domain. No passwords.",
      submitLabel: "Add",
      fields: [
        { name: "key", label: "Key", type: "text", required: true, placeholder: "home-router" },
        { name: "name", label: "Name", type: "text", required: true },
        { name: "kind", label: "Kind", type: "select", required: true, defaultValue: "network", options: KINDS.map((k) => ({ value: k, label: labelFor(k) })) },
        { name: "location", label: "Location", type: "text", help: "A host or path. No passwords." },
        { name: "responsible", label: "Responsible", type: "text" },
      ],
      onSubmit: async (v) => {
        await apiFetch("/ops/inventory/", { method: "POST", ...ctx(), body: JSON.stringify({
          key: text(v, "key"), name: text(v, "name"), kind: text(v, "kind"), location: text(v, "location"), responsible: text(v, "responsible"),
        }) });
        setError(null);
        void load();
      },
    });
  }

  if (allowed === false) {
    return (
      <div>
        <PageHeader title="Operations" intro="This page is for technical operators only." />
      </div>
    );
  }

  const lead = [
    <Part key="health" label="Health">
      <section className="section-card property-module">
        <div className="section-head">
          <h2>
            Health {status ? <Badge status={status.overall} /> : null}
          </h2>
          <button className="btn" onClick={runChecks} disabled={busy}>
            {busy ? "Checking…" : "Run checks and record"}
          </button>
        </div>
        {status ? <p className="muted">Environment: {status.environment}</p> : <p className="muted">Loading…</p>}
        <ul className="list">
          {status?.components.map((c) => (
            <li key={c.key}>
              <strong>{c.name}</strong> <Badge status={c.status} />
              <span className="muted">
                {c.version ? ` · ${c.version}` : ""}
                {c.latency_ms !== null ? ` · ${c.latency_ms} ms` : ""}
                {c.location ? ` · ${c.location}` : ""}
              </span>
              {Object.keys(c.detail).length ? (
                <div className="muted" style={{ fontSize: 13 }}>
                  {Object.entries(c.detail)
                    .filter(([, v]) => v !== null && !(Array.isArray(v) && v.length === 0))
                    .map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join("; ") : String(v)}`)
                    .join(" · ")}
                </div>
              ) : null}
            </li>
          ))}
        </ul>
      </section>
    </Part>,
    <Part key="inventory" label="Inventory" count={inventory.length}>
      <section className="section-card property-module">
        <div className="section-head">
          <h2>Infrastructure inventory</h2>
          <Button type="button" variant="secondary" size="small" onClick={addComponent}>Record a component</Button>
        </div>
        <ul className="list">
          {inventory.map((c) => (
            <li key={c.id}>
              <strong>{c.name}</strong> <Badge status={c.last_status} /> <span className="badge">{c.kind}</span>
              <span className="muted">
                {c.version ? ` · ${c.version}` : ""}
                {c.location ? ` · ${c.location}` : ""}
                {c.responsible ? ` · responsible: ${c.responsible}` : ""}
                {c.discovered ? " · discovered automatically" : " · recorded by hand"}
              </span>
              {c.notes ? <div className="muted">{c.notes}</div> : null}
            </li>
          ))}
          {inventory.length === 0 ? <li className="muted">Run the checks to discover components.</li> : null}
        </ul>
      </section>
    </Part>,
  ];

  return (
    <div>
      <PageHeader
        title="Operations"
        intro="How the whole system is doing: where it runs, each service, plans and costs, and anything that needs you."
        note="Operator access gives no access to family records, and every visit here is audited."
      />
      {error ? <p className="notice notice-error" role="alert">{error}</p> : null}

      {allowed ? (
        <Split label="Operations views" kind="line" param="view">
          <Part label="Overview"><OperationsOverview /></Part>
          <Part label="Phone apps"><PhoneApps /></Part>
          <Part label="Records"><OperationsRecords lead={lead} /></Part>
        </Split>
      ) : allowed === null ? <p className="muted">Loading…</p> : null}
      {/* On its own: it must be there even when the checks above don't load. It hides itself from anyone not allowed. */}
      <ShutdownControl />
    </div>
  );
}
