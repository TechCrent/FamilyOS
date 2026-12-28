"use client";

import { useState } from "react";
import { PageHeader } from "@/components/ui/PageHeader";
import { Tabs } from "@/components/ui/Tabs";
import { Devices, Sessions, SignInAlerts, SignInProtection } from "./family";
import { ThisConsole } from "./own";
import { WebVersion } from "./web";

const TABS = [
  { id: "devices", label: "Devices" },
  { id: "sessions", label: "Sessions" },
  { id: "protection", label: "Sign-in protection" },
  { id: "alerts", label: "Sign-in alerts" },
  { id: "web", label: "Web version" },
  { id: "console", label: "This console" },
];

/** Security: every member's sign-in safety, and the console's own. */
export default function SecurityPage() {
  const [tab, setTab] = useState("devices");
  return (
    <div>
      <PageHeader
        title="Security"
        intro="Everyone's devices, sessions and sign-in protection, and sign-in alerts."
        note="Never passwords, codes or vault contents. Ending sessions, approving or revoking devices and clearing lockouts ask for your password. The steward's family-app devices and sessions are listed like anyone's; the console's own are under This console."
      />
      <Tabs label="Security" tabs={TABS} value={tab} onChange={setTab} />
      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="tab-panel">
        {tab === "devices" ? <Devices /> : null}
        {tab === "sessions" ? <Sessions /> : null}
        {tab === "protection" ? <SignInProtection /> : null}
        {tab === "alerts" ? <SignInAlerts /> : null}
        {tab === "web" ? <WebVersion /> : null}
        {tab === "console" ? <ThisConsole /> : null}
      </div>
    </div>
  );
}
