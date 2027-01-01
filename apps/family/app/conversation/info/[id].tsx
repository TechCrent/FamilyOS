import { useCallback, useEffect, useState } from "react";
import { View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { Archive, BellOff, LogOut, Pin, Settings, UserRound } from "lucide-react-native";
import { RecordDocuments } from "@/design/RecordDocuments";
import { ActionSheet, ErrorNote, Facts, Meta, Row, Rows, Screen, SecondaryButton, SectionHead, Skeleton, Title, useToast } from "@/design/ui";
import { errorText, loadError } from "@/lib/api";
import { labelFor } from "@/lib/format";
import { useMemberNames } from "@/lib/members";
import type { CircleCard } from "@/lib/messaging";
import { useSession } from "@/lib/session";
import { useRecordNav } from "@/lib/navigation";
import { closePane } from "@/design/Split";
import { useRefocus } from "@/lib/useRefocus";

type Detail = { id: string; title: string; kind: string; status: string; description?: string; muted?: boolean; pinned?: boolean; archived?: boolean; my_role?: string; observer?: boolean; circle?: CircleCard | null };
type Member = { username: string; name: string; role: string; circle?: boolean };

/** A chat's info: who's in it, your settings for it, and its shared photos and files. */
export default function ChatInfoScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const nav = useRecordNav("Conversation", id);
  const { call } = useSession();
  const toast = useToast();
  const { me } = useMemberNames();
  const [d, setD] = useState<Detail | null>(null);
  const [members, setMembers] = useState<Member[]>([]);
  const [error, setError] = useState<string | null>(null);
  // Leaving asks first: it can't be undone from here.
  const [confirmLeave, setConfirmLeave] = useState(false);

  const load = useCallback(async () => {
    try {
      const [detail, people] = await Promise.all([
        call<Detail>(`/messages/conversations/${id}/`),
        call<Member[]>(`/messages/conversations/${id}/members/`).catch(() => [] as Member[]),
      ]);
      setD(detail);
      setMembers(people);
      setError(null);
    } catch (err) {
      setError(loadError(err, "Could not load the chat"));
    }
  }, [call, id]);

  useEffect(() => {
    void load();
  }, [load]);
  // Back from Group settings, the Admin labels and names are current.
  useRefocus(() => void load());

  async function set(path: string, body: object, done: string) {
    try {
      await call(`/messages/conversations/${id}/${path}/`, { method: "POST", body: JSON.stringify(body) });
      toast(done);
      await load();
    } catch (err) {
      toast(errorText(err));
    }
  }

  async function leave() {
    if (!me) return;
    setConfirmLeave(false);
    try {
      await call(`/messages/conversations/${id}/members/${me}/`, { method: "DELETE" });
      toast("You left the group");
      closePane("/conversation/[id]");  // on a tablet, the chat you left stops showing beside the list
      router.replace("/messages");
    } catch (err) {
      // On the screen, not a toast hidden behind the sheet; the only admin is told what to do.
      setError(errorText(err));
    }
  }

  if (!d) return <Screen back pin={nav} title=" ">{error ? <ErrorNote message={error} onRetry={() => void load()} /> : <Skeleton rows={4} />}</Screen>;
  const isGroup = d.kind === "group";

  return (
    <Screen name={d.title} back pin={nav}>
      <Title size={25}>{d.title}</Title>
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}
      {error && /administrator/i.test(error) && isGroup ? (
        <View style={{ marginTop: 8 }}>
          <SecondaryButton label="Choose a new admin" onPress={() => router.push(`/group/${id}`)} />
        </View>
      ) : null}
      {d.description ? <Meta style={{ marginTop: 6 }}>{d.description}</Meta> : null}

      {!d.observer ? <SectionHead title="For you" /> : null}
      {!d.observer ? <Rows>
        <Row icon={BellOff} title={d.muted ? "Unmute" : "Mute"} strong={false} meta={d.muted ? "No alerts from this chat now" : "Stop alerts from this chat"}
          onPress={() => void set("mute", { muted: !d.muted }, d.muted ? "Unmuted" : "Muted")} />
        <Row icon={Pin} title={d.pinned ? "Unpin" : "Pin to the top"} strong={false}
          onPress={() => void set("pin", { pinned: !d.pinned }, d.pinned ? "Unpinned" : "Pinned")} />
        <Row icon={Archive} title={d.archived ? "Unarchive" : "Archive"} strong={false} meta={d.archived ? undefined : "A new message brings it back"}
          onPress={() => void set("archive", { archived: !d.archived }, d.archived ? "Back in your chats" : "Archived")} />
        {isGroup ? <Row icon={Settings} title="Group settings" strong={false} meta="Name, who can post, add people and more"
          onPress={() => router.push({ pathname: "/group/[id]", params: { id } })} /> : null}
      </Rows> : null}

      {d.circle ? (
        <>
          <SectionHead title="Family Circle" />
          <Facts items={[
            ["Member type", d.circle.types.join(", ") || null],
            ["Connected through", d.circle.connected_through.join(", ") || null],
            ["Phone", d.circle.phone || null],
            ["Email", d.circle.email || null],
          ]} />
        </>
      ) : null}

      <SectionHead title={isGroup ? "Members" : "In this chat"} aside={members.length || undefined} />
      <Rows>
        {members.map((m) => (
          <Row key={m.username} icon={UserRound} title={m.username === me ? `${m.name} (you)` : m.name} strong={false}
            meta={[m.circle ? "Family Circle" : null, m.role && m.role !== "member" ? labelFor(m.role) : null].filter(Boolean).join(" · ") || null} />
        ))}
      </Rows>

      {/* The photos and files sent here. */}
      <RecordDocuments recordType="Conversation" recordId={id} title="Photos and files" />

      {isGroup && d.status === "active" ? (
        <View style={{ marginTop: 20 }}>
          <SecondaryButton danger label="Leave the group" onPress={() => setConfirmLeave(true)} />
          <Meta style={{ marginTop: 6 }}>What you wrote stays; you stop seeing new messages.</Meta>
        </View>
      ) : null}
      <ActionSheet
        open={confirmLeave}
        title={`Leave ${d.title}?`}
        actions={[{ label: "Leave the group", icon: LogOut, destructive: true, hint: "You'll stop seeing new messages. What you wrote stays.", onPress: () => void leave() }]}
        onClose={() => setConfirmLeave(false)}
      />
    </Screen>
  );
}
