/** What you've muted, each one can be switched back on. */
import { BellOff } from "lucide-react-native";
import { ErrorNote, Meta, Row, Rows, Skeleton, useToast } from "./ui";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type Mute = { id: string; scope: "record" | "area"; label: string };

export function MutedList() {
  const { call } = useSession();
  const toast = useToast();
  const mutes = useApi<Mute[]>("/notifications/mutes/");

  async function unmute(m: Mute) {
    try {
      await call(`/notifications/mutes/${m.id}/`, { method: "DELETE" });
      toast("Alerts back on");
      await mutes.refresh();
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
        <Row key={m.id} icon={BellOff} title={m.label} status={{ label: "Unmute", tone: "info" }} onPress={() => void unmute(m)} />
      ))}
    </Rows>
  );
}
