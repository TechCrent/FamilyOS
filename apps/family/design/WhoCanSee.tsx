import { useState } from "react";
import { Eye, User } from "lucide-react-native";
import { useApi } from "@/lib/useApi";
import { Meta, Row, Rows, Sheet } from "./ui";

type Viewer = { username: string; name: string; reason: string; you: boolean };

/**
 * "Who can see this" on a sensitive record (Batch 12.3): a row that opens the exact list, worked out by
 * the server from the same rules that decide access. Only owners and managers get an answer; for everyone
 * else the row isn't shown at all.
 */
export function WhoCanSee({ type, id }: { type: "Document" | "FinancialEntity" | "Vault"; id: string | null | undefined }) {
  const viewers = useApi<Viewer[]>(id ? `/authz/audience/${type}/${id}/` : null);
  const [open, setOpen] = useState(false);
  if (!viewers.data || viewers.forbidden) return null;
  const n = viewers.data.length;
  return (
    <>
      <Rows>
        <Row icon={Eye} title="Who can see this" meta={n === 1 ? "Only you" : `${n} people`} onPress={() => setOpen(true)} />
      </Rows>
      <Sheet open={open} title="Who can see this" onClose={() => setOpen(false)}>
        <Meta>Everyone below can see it. Nobody else can.</Meta>
        <Rows>
          {viewers.data.map((v) => (
            <Row key={v.username} icon={User} title={v.you ? `${v.name} (you)` : v.name} meta={v.reason} strong={false} />
          ))}
        </Rows>
      </Sheet>
    </>
  );
}
