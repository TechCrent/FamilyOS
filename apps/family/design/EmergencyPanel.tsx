import { router } from "expo-router";
import { Siren } from "lucide-react-native";
import { formatRelative, labelFor } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import type { IncidentRow } from "@/lib/welfare";
import { LinkButton, Row, Rows, SectionHead } from "./ui";

const DONE = ["resolved", "closed"];

/**
 * Emergencies on Home (X.1): read only. Shows the open emergencies this person may see, by Welfare's own rules,
 * and links into Welfare where everything is done. Hidden when there are none.
 */
export function EmergencyPanel({ refreshKey }: { refreshKey?: number }) {
  const incidents = useApi<{ incidents: IncidentRow[] }>(`/welfare/incidents/${refreshKey ? `?k=${refreshKey}` : ""}`);
  const open = (incidents.data?.incidents || []).filter((i) => !DONE.includes(i.status));
  if (incidents.forbidden || !open.length) return null;
  return (
    <>
      <SectionHead title="Emergencies" aside={open.length} />
      <Rows>
        {open.slice(0, 3).map((i) => (
          <Row key={i.id} icon={Siren} title={`${i.reference} · ${labelFor(i.kind)}`}
            meta={[i.immediate_danger ? "Immediate danger" : null, labelFor(i.status), formatRelative(i.created_at)].filter(Boolean).join(" · ")}
            status={{ label: labelFor(i.priority), tone: "danger" }}
            onPress={() => router.push({ pathname: "/incident/[id]", params: { id: i.id } })} />
        ))}
      </Rows>
      <LinkButton label="Open Welfare" onPress={() => router.push("/welfare")} />
    </>
  );
}
