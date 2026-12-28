import { useState } from "react";
import { View } from "react-native";
import { UserRoundCheck } from "lucide-react-native";
import { ChoiceSheet } from "@/design/ChoiceSheet";
import { PersonSheet } from "@/design/forms";
import { ActionSheet, Empty, ErrorNote, Meta, PrimaryButton, Row, Rows, Screen, SectionHead, Skeleton, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

type Delegation = { id: string; person: string; username: string; starts_at: string; ends_at: string; reason: string; active: boolean; upcoming: boolean };

/**
 * Away? (A9) Someone decides your approvals for a set time. You can still decide them too, and the history
 * reads "decided by them for you". Nobody decides a request they asked for.
 */
export default function ApprovalsAwayScreen() {
  const { call, session } = useSession();
  const toast = useToast();
  const list = useApi<{ given: Delegation[]; held: Delegation[] }>("/approvals/delegations/");
  useRefocus(() => void list.reload());
  const { members } = useMemberNames();
  const [picking, setPicking] = useState(false);
  const [who, setWho] = useState<string | null>(null);
  const [ending, setEnding] = useState<Delegation | null>(null);

  const people = (members.data || [])
    .filter((m) => m.username && m.username !== session?.username)
    .map((m) => ({ username: m.username as string, name: m.display_name }));
  const whoName = people.find((p) => p.username === who)?.name || who || "";

  return (
    <Screen back title="Standing in" lead="Someone you choose decides your approvals while you're away.">
      {list.loading ? <Skeleton rows={2} /> : list.error ? <ErrorNote message={list.error} onRetry={list.refresh} /> : (
        <>
          <SectionHead title="Standing in for you" />
          {list.data?.given.length ? (
            <Rows>
              {list.data.given.map((d) => (
                <Row key={d.id} icon={UserRoundCheck} title={d.person}
                  meta={`${d.upcoming ? `From ${formatDateTime(d.starts_at)} ` : ""}until ${formatDateTime(d.ends_at)}${d.reason ? ` · ${d.reason}` : ""}`}
                  onPress={() => setEnding(d)} />
              ))}
            </Rows>
          ) : <Empty icon={UserRoundCheck}>Nobody. You decide your own approvals.</Empty>}
          <View style={{ marginTop: 12 }}><PrimaryButton label="Choose someone to stand in" onPress={() => setPicking(true)} /></View>

          <SectionHead title="You're standing in for" />
          {list.data?.held.length ? (
            <Rows>
              {list.data.held.map((d) => (
                <Row key={d.id} icon={UserRoundCheck} title={d.person} meta={`Until ${formatDateTime(d.ends_at)}`} onPress={() => setEnding(d)} />
              ))}
            </Rows>
          ) : <Empty icon={UserRoundCheck}>Nobody.</Empty>}
        </>
      )}

      <PersonSheet open={picking} title="Who stands in for you?" people={people} onClose={() => setPicking(false)}
        onPick={(u) => { setPicking(false); setWho(u); }} />
      <ChoiceSheet open={Boolean(who)} title={`${whoName} stands in for you`} submitLabel="Hand over my approvals"
        intro="They can see and decide your waiting requests. You're told each time."
        fields={[
          { name: "ends_at", label: "Until", kind: "date", required: true },
          { name: "reason", label: "Reason (optional)" },
        ]}
        onClose={() => setWho(null)}
        onSubmit={async (v) => {
          await call("/approvals/delegations/", { method: "POST", body: JSON.stringify({ username: who, ends_at: v.ends_at, reason: v.reason }) });
          toast(`${whoName} is standing in for you`);
          void list.reload();
        }} />
      <ActionSheet open={Boolean(ending)} title={ending ? `End: ${ending.person}` : ""} onClose={() => setEnding(null)}
        actions={ending ? [{ label: "End it now", destructive: true, onPress: async () => {
          try {
            await call(`/approvals/delegations/${ending.id}/`, { method: "DELETE" });
            toast("Ended");
            void list.reload();
          } catch (err) {
            toast(errorText(err));
          }
        } }] : []} />
    </Screen>
  );
}
