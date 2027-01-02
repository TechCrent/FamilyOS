/**
 * Who can open a book, for the people who manage it: give someone access to look or to manage, or take it away. The server says who
 * may (`can_manage`); everyone else sees nothing here. A personal book is shared by its owner alone, and the server enforces it.
 */
import { useState } from "react";
import { View } from "react-native";
import { UserRound } from "lucide-react-native";
import { ActionSheet, Body, Chips, Dropdown, Meta, PrimaryButton, Row, Rows, SectionHead, Sheet, useToast } from "./ui";
import { ReasonSheet } from "./forms";
import { errorText } from "@/lib/api";
import { useMemberNames } from "@/lib/members";
import { GRANT_LEVELS, levelWords, mayShare, shareChoices, sharePayload, type Grant, type GrantLevel } from "@/lib/placeBooks";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

export function BookAccess({ bookId }: { bookId: string }) {
  const { call } = useSession();
  const toast = useToast();
  const { members, me } = useMemberNames();
  const load = useApi<{ can_manage?: boolean; grants?: Grant[] }>(`/finance/entities/${bookId}/grants/`);
  const [adding, setAdding] = useState(false);
  const [who, setWho] = useState("");
  const [level, setLevel] = useState<GrantLevel>("view");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [menu, setMenu] = useState<Grant | null>(null);
  const [removing, setRemoving] = useState<Grant | null>(null);
  if (!mayShare(load.data)) return null;
  const grants = load.data?.grants || [];
  const choices = shareChoices(members.data, grants, me);

  function open() {
    setWho("");
    setLevel("view");
    setError(null);
    setAdding(true);
  }
  async function give() {
    if (!who) return setError("Choose who.");
    setBusy(true);
    setError(null);
    try {
      await call(`/finance/entities/${bookId}/grants/`, { method: "POST", body: JSON.stringify(sharePayload(who, level)) });
      toast("Done.");
      setAdding(false);
      await load.reload();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <SectionHead title="Who can open this book" aside={grants.length || undefined} action={{ label: "Give access", onPress: open }} />
      {grants.length ? (
        <Rows>
          {grants.map((g) => (
            <Row key={g.id} icon={UserRound} strong={false} title={g.name} meta={levelWords(g.level)} onPress={() => setMenu(g)} />
          ))}
        </Rows>
      ) : <Meta>Nobody else yet.</Meta>}
      <ActionSheet open={Boolean(menu)} title={menu ? `${menu.name}: ${levelWords(menu.level)}` : ""} onClose={() => setMenu(null)}
        actions={menu ? [{ label: "Take access away", destructive: true, onPress: () => setRemoving(menu) }] : []} />
      <ReasonSheet open={Boolean(removing)} title="Take access away?" prompt="Why?" submitLabel="Take it away" destructive onClose={() => setRemoving(null)}
        onSubmit={async (reason) => {
          if (!removing) return;
          await call(`/finance/entities/${bookId}/grants/${removing.id}/?reason=${encodeURIComponent(reason)}`, { method: "DELETE" });
          toast("Done.");
          await load.reload();
        }} />
      <Sheet open={adding} title="Give access" onClose={() => setAdding(false)}>
        <View style={{ paddingBottom: 8 }}>
          <Meta style={{ marginBottom: 6 }}>Who</Meta>
          <Dropdown label="Who" value={who} placeholder="Choose someone" onChange={setWho} options={choices} />
          <View style={{ height: 12 }} />
          <Meta style={{ marginBottom: 6 }}>What they can do</Meta>
          <Chips label="What they can do" value={level} onChange={setLevel} options={GRANT_LEVELS} />
          <View style={{ height: 12 }} />
          {error ? <Body tone="danger" style={{ marginBottom: 8 }}>{error}</Body> : null}
          <PrimaryButton label="Give access" onPress={() => void give()} busy={busy} />
        </View>
      </Sheet>
    </>
  );
}
