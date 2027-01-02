import { useState } from "react";
import { useLocalSearchParams, useRouter } from "expo-router";
import { ChoiceSheet } from "@/design/ChoiceSheet";
import { ReasonSheet } from "@/design/forms";
import { Body, ErrorNote, Facts, Meta, NoAccess, PrimaryButton, Screen, SecondaryButton, Skeleton, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { formatDate } from "@/lib/format";
import type { HomeAskRow } from "@/lib/households";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

/** A household asks to live in a home of yours. They see the household's name, who asks, how and the note: nothing about any home. */
export default function HomeAskScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { call } = useSession();
  const toast = useToast();
  const router = useRouter();
  const q = useApi<HomeAskRow>(id ? `/households/home-asks/${id}/` : null);
  const [choosing, setChoosing] = useState(false);
  const [declining, setDeclining] = useState(false);
  const a = q.data;

  const send = (action: string, body: object, done: string) =>
    call(`/households/home-asks/${id}/${action}/`, { method: "POST", body: JSON.stringify(body) }).then(() => { toast(done); void q.reload(); });
  const homes = a?.homes || [];

  return (
    <Screen back title="A home to live in" onRefresh={() => void q.refresh()} refreshing={q.refreshing}>
      {q.loading ? <Skeleton rows={3} /> : q.forbidden ? <NoAccess /> : q.error ? <ErrorNote message={q.error} onRetry={q.refresh} /> : a ? (
        <>
          <Body>{a.can_answer ? `${a.asked_by} asks if the household “${a.household}” can live in a home of yours.` : `The household “${a.household}”.`}</Body>
          <Facts items={[["Household", a.household], ["Asked by", a.asked_by], ["How they would live there", a.basis_label], ["Note", a.note || null],
            ["Asked on", formatDate(a.created_at)], ["Answer", a.status === "waiting" ? null : a.status_label], ["Their words", a.answer_note || null]]} />
          {a.can_answer ? (
            <>
              <Meta>They are not told which homes you have.</Meta>
              <PrimaryButton label="Choose a home" onPress={() => setChoosing(true)} />
              <SecondaryButton label="No, thank you" onPress={() => setDeclining(true)} />
            </>
          ) : null}
          {a.can_withdraw ? <SecondaryButton danger label="Take it back" onPress={() => void send("withdraw", {}, "Taken back").catch((e) => toast(errorText(e)))} /> : null}
          <ChoiceSheet open={choosing} title="Choose a home"
            intro={homes.length ? "The household will live in the home you choose, or in one part of it." : "You have no home to offer. You can say no instead."}
            submitLabel="Say yes"
            fields={[
              { name: "property_id", label: "Which home", required: true, kind: "choice", options: homes.map((h) => ({ id: h.id, label: h.name })) },
              { name: "component_id", label: "Which part (optional)", kind: "choice", options: homes.flatMap((h) => h.parts.map((p) => ({ id: p.id, label: `${p.name} · ${h.name}` }))) },
            ]}
            onSubmit={async (v) => {
              await send("accept", { property_id: v.property_id, component_id: v.component_id || null }, "They can move in");
              router.back();
            }}
            onClose={() => setChoosing(false)} />
          <ReasonSheet open={declining} title="No, thank you" prompt="Why not (optional)" required={false} submitLabel="Say no"
            onSubmit={async (reason) => { await send("decline", { reason }, "Answered"); }} onClose={() => setDeclining(false)} />
        </>
      ) : null}
    </Screen>
  );
}
