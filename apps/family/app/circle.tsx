import { router } from "expo-router";
import { UserPlus, Users } from "lucide-react-native";
import { Empty, ErrorNote, FooterButton, Row, Rows, Screen, SectionHead, Skeleton } from "@/design/ui";
import { Avatar } from "@/design/Avatar";
import { formatRelative } from "@/lib/format";
import { inviteStatus, type MyCircle } from "@/lib/circle";
import { initials } from "@/lib/people";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

/** The Circle people this member brought in or is connected through, and their invites. */
export default function CircleScreen() {
  const mine = useApi<MyCircle>("/circle/mine/");
  useRefocus(() => void mine.reload());
  const people = mine.data?.people || [];
  const invites = mine.data?.invites || [];

  return (
    <Screen title="Circle" back onRefresh={() => void mine.reload()} refreshing={mine.loading && Boolean(mine.data)}
      footer={<FooterButton label="Invite someone" onPress={() => router.push("/circle-invite")} />}>
      {mine.error ? <ErrorNote message={mine.error} onRetry={() => void mine.reload()} /> : null}
      {!mine.data && mine.loading ? <Skeleton /> : null}
      {mine.data ? (
        <>
          <SectionHead title="Your Circle people" />
          {people.length ? (
            <Rows>
              {people.map((p) => (
                <Row key={p.account_id}
                  leading={<Avatar letters={initials(p.name)} size={40} />}
                  tour="circle.first" title={p.name}
                  meta={[p.types.join(", "), p.last_active ? `Active ${formatRelative(p.last_active)}` : null].filter(Boolean).join(" · ")}
                  aside={p.removal_waiting ? "Removal asked" : p.shares ? `${p.shares} shared` : null}
                  onPress={() => router.push({ pathname: "/circle-person/[id]", params: { id: p.account_id } })} />
              ))}
            </Rows>
          ) : (
            <Empty icon={Users}>No one yet.</Empty>
          )}
          {invites.length ? (
            <>
              <SectionHead title="Your invites" />
              <Rows>
                {invites.map((i) => (
                  <Row key={i.id} icon={UserPlus} title={i.name} meta={`Asked ${formatRelative(i.created_at)}`} aside={inviteStatus(i)}
                    onPress={i.status === "waiting" && !i.opened && !i.expired
                      ? () => router.push({ pathname: "/circle-invite", params: { id: i.id, name: i.name } }) : undefined} />
                ))}
              </Rows>
            </>
          ) : null}
        </>
      ) : null}
    </Screen>
  );
}
