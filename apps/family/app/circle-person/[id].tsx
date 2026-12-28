import { useState } from "react";
import { router, useLocalSearchParams } from "expo-router";
import { Briefcase, Landmark } from "lucide-react-native";
import { Body, Empty, ErrorNote, Facts, Meta, Row, Rows, Screen, SecondaryButton, SectionHead, Skeleton, Tag, useToast } from "@/design/ui";
import { ReasonSheet } from "@/design/forms";
import { formatDate, formatRelative } from "@/lib/format";
import type { CirclePersonDetail } from "@/lib/circle";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

/** One of this member's Circle people: what is shared with them, what they did with it, and asking for a removal. */
export default function CirclePersonScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { call } = useSession();
  const toast = useToast();
  const person = useApi<CirclePersonDetail>(id ? `/circle/mine/${id}/` : null);
  useRefocus(() => void person.reload());
  const [removing, setRemoving] = useState(false);
  const p = person.data;

  const askRemoval = async (reason: string) => {
    await call(`/circle/mine/${id}/remove/`, { method: "POST", body: JSON.stringify({ reason }) });
    setRemoving(false);
    toast("Sent to the console");
    void person.reload();
  };

  return (
    <Screen title={p?.name || "Circle"} back onRefresh={() => void person.reload()} refreshing={person.loading && Boolean(p)}>
      {person.error ? <ErrorNote message={person.error} onRetry={() => void person.reload()} /> : null}
      {!p && person.loading ? <Skeleton /> : null}
      {p ? (
        <>
          <Facts items={[
            ["Member type", p.types.join(", ")],
            ["Last active", p.last_active ? formatRelative(p.last_active) : "Not yet"],
          ]} />
          {p.removal_waiting ? <Tag label="Removal asked" /> : null}

          <SectionHead title="Shared with them" />
          {p.shared.length ? (
            <Rows>
              {p.shared.map((s) => (
                <Row key={`${s.kind}-${s.id}`} icon={s.kind === "fund" ? Landmark : Briefcase} title={s.name}
                  meta={[s.access, s.until ? `Until ${formatDate(s.until)}` : null].filter(Boolean).join(" · ")} />
              ))}
            </Rows>
          ) : (
            <Empty>Nothing shared yet.</Empty>
          )}

          <SectionHead title="What they did" />
          {p.activity.length ? (
            <Rows>
              {p.activity.map((a, i) => <Row key={`${a.at}-${i}`} title={a.summary} meta={formatRelative(a.at)} />)}
            </Rows>
          ) : (
            <Meta>Nothing yet.</Meta>
          )}

          {p.messages ? (
            <>
              <SectionHead title="Messages" />
              <SecondaryButton label="Open messages" onPress={() => router.push("/(tabs)/messages")} />
            </>
          ) : null}

          {!p.removal_waiting ? (
            <>
              <SectionHead title="Removal" />
              <Body tone="secondary">Ask the console to take them out of the Circle.</Body>
              <SecondaryButton label="Ask for removal" danger onPress={() => setRemoving(true)} />
            </>
          ) : null}
          <ReasonSheet open={removing} title={`Remove ${p.name}`} prompt="Why?" submitLabel="Send to the console" destructive
            onSubmit={askRemoval} onClose={() => setRemoving(false)} />
        </>
      ) : null}
    </Screen>
  );
}
