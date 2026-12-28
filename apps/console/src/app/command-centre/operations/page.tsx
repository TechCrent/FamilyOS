"use client";

/**
 * D20 Operations: how the services are doing, the phone apps' updates, and the technical records. Technical staff
 * only, and it shows technical facts only, never family data.
 */
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/ui/PageHeader";
import { Part, Split } from "@/components/ui/Split";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { OperationsOverview } from "./Overview";
import { PhoneApps } from "./PhoneApps";
import { OperationsRecords } from "./records/Records";
import { ShutdownControl } from "./ShutdownControl";

export default function OperationsPage() {
  const [allowed, setAllowed] = useState<boolean | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!getToken()) return;
    apiFetch<{ is_technical_operator?: boolean }>("/auth/session/", { token: getToken(), familyGroupId: getFamilyGroupId() })
      .then((s) => setAllowed(Boolean(s.is_technical_operator)))
      .catch((err: Error) => setError(err.message));
  }, []);

  if (allowed === false) {
    return (
      <div>
        <PageHeader title="Operations" intro="This page is for technical operators only." />
      </div>
    );
  }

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
          <Part label="Records"><OperationsRecords /></Part>
        </Split>
      ) : allowed === null ? <p className="muted">Loading…</p> : null}
      {/* On its own: it must be there even when the checks above don't load. It hides itself from anyone not allowed. */}
      <ShutdownControl />
    </div>
  );
}
