/**
 * What you've muted (Batch 15, G1), in Me: each one can be switched back on. Muted notices still arrive in
 * your notifications, already read; they just don't alert you.
 */
import { BellOff } from "lucide-react-native";
import { ErrorNote, Meta, Row, Rows, Skeleton, useToast } from "./ui";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { DEPARTMENTS } from "./departments";

type Mute = { id: string; scope: "record" | "area"; department?: string; area: string; label: string };

/** The area's name, never a code such as "D02". */
function areaName(m: Mute) {
  return (m.department && DEPARTMENTS[m.department]?.label) || DEPARTMENTS[m.area]?.label || m.area;
}

export function MutedList() {
  const { call } = useSession();
  const toast = useToast();
  const mutes = useApi<Mute[]>("/notifications/mutes/");

  async function unmute(m: Mute) {
    try {
      await call(`/notifications/mutes/${m.id}/`, { method: "DELETE" });
      toast("Alerts back on");
      mutes.refresh();
    } catch (err) {
      toast(errorText(err));
    }
  }

  if (mutes.loading && !mutes.data) return <Skeleton rows={1} />;
  if (mutes.error) return <ErrorNote message={mutes.error} onRetry={mutes.refresh} />;
  if (!mutes.data?.length) return <Meta>Nothing muted. Hold a notification to mute it.</Meta>;
  return (
    <Rows>
      {mutes.data.map((m) => (
        <Row
          key={m.id}
          icon={BellOff}
          // The area as the menu names it, not its code or official title.
          title={m.scope === "area" ? areaName(m) : m.label}
          meta={m.scope === "area" ? "Everything from this area" : areaName(m)}
          status={{ label: "Unmute", tone: "info" }}
          onPress={() => void unmute(m)}
        />
      ))}
    </Rows>
  );
}
