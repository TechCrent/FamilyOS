import { useState } from "react";
import { Bot } from "lucide-react-native";
import { errorText } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { ON_WEB } from "@/lib/onWeb";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { ActionSheet, Row, Rows, SectionHead, useToast } from "./ui";

type Linked = { id: string; app: string; linked_at: string; last_used_at: string };

/** "Linked apps" on FamilyAI's page (FamilyAI stage 3): the FamilyAI app on this phone, and Unlink. Hidden when none. */
export function LinkedApps() {
  const { call } = useSession();
  const toast = useToast();
  const linked = useApi<Linked[]>(ON_WEB ? null : "/auth/familyai/linked/");
  const [unlinking, setUnlinking] = useState<Linked | null>(null);
  if (!linked.data?.length) return null;

  async function unlink(item: Linked) {
    try {
      await call(`/auth/familyai/linked/?id=${encodeURIComponent(item.id)}`, { method: "DELETE" });
      toast(`${item.app} is unlinked.`);
      void linked.reload();
    } catch (err) {
      toast(errorText(err, "Couldn't unlink it. Try again."));
    }
  }

  return (
    <>
      <SectionHead title="Linked apps" />
      <Rows>
        {linked.data.map((item) => (
          <Row key={item.id} icon={Bot} title={item.app} strong={false}
            meta={`Linked ${formatDateTime(item.linked_at)} · used ${formatDateTime(item.last_used_at)}`}
            onPress={() => setUnlinking(item)} />
        ))}
      </Rows>
      <ActionSheet open={Boolean(unlinking)} title={unlinking ? `Unlink ${unlinking.app}?` : ""}
        actions={unlinking ? [{ label: "Unlink", destructive: true, onPress: () => void unlink(unlinking) }] : []}
        onClose={() => setUnlinking(null)} />
    </>
  );
}
