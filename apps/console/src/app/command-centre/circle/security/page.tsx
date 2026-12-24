"use client";

import { useState } from "react";
import { PageHeader } from "@/components/ui/PageHeader";
import { Tabs } from "@/components/ui/Tabs";
import { Devices, Sessions, SignInAlerts } from "../../security/family";

const TABS = [
  { id: "devices", label: "Devices" },
  { id: "sessions", label: "Sessions" },
  { id: "alerts", label: "Sign-in alerts" },
];

/** Circle → Security: Family Circle accounts' phones, sessions and sign-in alerts only. */
export default function CircleSecurityPage() {
  const [tab, setTab] = useState("devices");
  return (
    <div>
      <PageHeader title="Security" intro="Phones, sessions and sign-in alerts for Family Circle accounts only. The family's are under Family mode." />
      <Tabs label="Circle security" tabs={TABS} value={tab} onChange={setTab} />
      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="tab-panel">
        {tab === "devices" ? <Devices app="circle" /> : null}
        {tab === "sessions" ? <Sessions app="circle" /> : null}
        {tab === "alerts" ? <SignInAlerts app="circle" /> : null}
      </div>
    </div>
  );
}