/** Disputing what one approver decided: the two menu actions and the sheet that asks why. */
import { useState } from "react";
import { ReasonSheet } from "./forms";
import { useToast, type SheetAction } from "./ui";
import { errorText } from "@/lib/api";
import { decisionLine, type DecisionDispute } from "@/lib/disputes";
import { useSession } from "@/lib/session";

type About = { type: "payment" | "claim"; id: string; dispute?: DecisionDispute | null };

export function useDispute(onChanged: () => void) {
  const { call } = useSession();
  const toast = useToast();
  const [about, setAbout] = useState<About | null>(null);

  async function takeBack(id: string) {
    try {
      await call(`/finance/disputes/${id}/`, { method: "POST", body: JSON.stringify({ action: "withdraw" }) });
      toast("Dispute taken back");
      onChanged();
    } catch (e) {
      toast(errorText(e));
    }
  }

  function actions(item: About): SheetAction[] {
    const d = item.dispute;
    const now = d?.current;
    return [
      ...(d?.can ? [{ label: "Dispute this decision", onPress: () => setAbout(item) }] : []),
      ...(now?.can_withdraw ? [{ label: "Take back my dispute", onPress: () => void takeBack(now.id) }] : []),
    ];
  }

  const sheet = (
    <ReasonSheet
      open={Boolean(about)}
      title="Dispute this decision"
      intro={decisionLine(about?.dispute) || undefined}
      prompt="Why was it wrong?"
      submitLabel="Send"
      onClose={() => setAbout(null)}
      onSubmit={async (reason) => {
        if (!about) return;
        await call("/finance/disputes/", { method: "POST", body: JSON.stringify({ source_type: about.type, source_id: about.id, reason }) });
        toast("Dispute sent");
        onChanged();
      }}
    />
  );
  return { actions, sheet };
}
