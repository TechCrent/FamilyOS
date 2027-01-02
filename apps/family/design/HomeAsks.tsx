import { useState } from "react";
import { Home } from "lucide-react-native";
import { ChoiceSheet } from "@/design/ChoiceSheet";
import { ActionSheet, ErrorNote, Row, Rows, SectionHead, useToast, type SheetAction } from "@/design/ui";
import { PagedList } from "@/design/PagedList";
import { errorText } from "@/lib/api";
import { formatDate } from "@/lib/format";
import type { HomeAskRow, LinkedProperty } from "@/lib/households";
import { useSession } from "@/lib/session";
import { usePaged } from "@/lib/usePaged";
import { useRouter } from "expo-router";

type Setup = { people: { username: string; name: string }[]; bases: { value: string; label: string }[] };

/** A household asks a PERSON, never a property, to let it live in their private home. The answer is on that person's own screen. */
export function HomeAsks({ householdId, canAsk, homes, onChanged }: { householdId: string; canAsk: boolean; homes: LinkedProperty[]; onChanged: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const router = useRouter();
  const list = usePaged<HomeAskRow>(canAsk ? `/households/${householdId}/home-asks/` : null);
  const [setup, setSetup] = useState<Setup | null>(null);
  const [menu, setMenu] = useState<{ title: string; actions: SheetAction[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (!canAsk) return null;

  async function openAsk() {
    try {
      setSetup(await call<Setup>(`/households/${householdId}/home-asks/`));
    } catch (err) {
      setError(errorText(err));
    }
  }
  const act = (path: string, body: object, done: string) => () =>
    call(path, { method: "POST", body: JSON.stringify(body) }).then(() => { toast(done); onChanged(); void list.reload(); }).catch((err) => setError(errorText(err)));
  const moved = homes.filter((h) => h.private_home && h.id);

  return (
    <>
      <SectionHead title="A home to live in" />
      {error ? <ErrorNote message={error} /> : null}
      <Rows>
        <Row icon={Home} title="Ask someone" meta="Ask a person to let the household live in their home" onPress={() => void openAsk()} />
        {moved.map((h) => (
          <Row key={h.id} icon={Home} title={h.name || "A private home"} meta={h.part ? `${h.part} · moved in` : "Moved in"}
            onPress={() => setMenu({ title: h.name || "A private home", actions: [{ label: "Moved out", destructive: true, onPress: act(`/households/${householdId}/properties/${h.id}/moved-out/`, {}, "Moved out") }] })} />
        ))}
      </Rows>
      <PagedList load={list} empty="No requests yet." emptyIcon={Home}>
        {(rows) => (
          <Rows>
            {rows.map((r) => (
              <Row key={r.id} title={`Asked ${r.asked || "someone"}`} meta={`${formatDate(r.created_at)} · ${r.basis_label}${r.answer_note ? ` · ${r.answer_note}` : ""}`}
                status={{ label: r.status_label, tone: r.status === "waiting" ? "warning" : r.status === "accepted" ? "success" : "neutral" }}
                onPress={r.can_withdraw ? () => setMenu({ title: "Your request", actions: [{ label: "Take it back", destructive: true, onPress: act(`/households/home-asks/${r.id}/withdraw/`, {}, "Taken back") }] }) : r.asked ? () => router.push({ pathname: "/home-ask/[id]", params: { id: r.id } }) : undefined} />
            ))}
          </Rows>
        )}
      </PagedList>
      <ChoiceSheet open={!!setup} title="Ask someone" intro="They are asked, not told. They can say yes by choosing one of their homes, or no."
        submitLabel="Ask"
        fields={[
          { name: "username", label: "Who", required: true, kind: "choice", options: (setup?.people || []).map((p) => ({ id: p.username, label: p.name })) },
          { name: "basis", label: "How the household lives there", required: true, kind: "choice", options: (setup?.bases || []).map((b) => ({ id: b.value, label: b.label })) },
          { name: "note", label: "A note (optional)", multiline: true },
        ]}
        onSubmit={async (v) => { await call(`/households/${householdId}/home-asks/`, { method: "POST", body: JSON.stringify({ username: v.username, basis: v.basis, note: v.note || "" }) }); toast("Asked"); onChanged(); void list.reload(); }}
        onClose={() => setSetup(null)} />
      <ActionSheet open={!!menu} title={menu?.title || ""} actions={menu?.actions || []} onClose={() => setMenu(null)} />
    </>
  );
}
