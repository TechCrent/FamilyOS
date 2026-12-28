import { useState } from "react";
import { router } from "expo-router";
import { Bookmark, BookmarkX } from "lucide-react-native";
import { ActionSheet, Empty, ErrorNote, Meta, Row, Rows, Screen, Skeleton, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { useMemberNames } from "@/lib/members";
import { shortWhen } from "@/lib/messaging";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

type Saved = {
  id: string;
  conversation_id: string;
  conversation: string;
  author: string | null;
  body: string;
  created_at: string;
  attachments?: { title?: string | null }[];
};

/** The messages you saved, from every chat you're still in, newest saved first. Tapping one opens its chat there. */
export default function SavedMessagesScreen() {
  const { call } = useSession();
  const { nameOf, me } = useMemberNames();
  const toast = useToast();
  const list = useApi<Saved[]>("/messages/bookmarks/");
  const [menu, setMenu] = useState<Saved | null>(null);
  useRefocus(() => void list.reload());

  async function unsave(m: Saved) {
    try {
      await call(`/messages/conversations/${m.conversation_id}/messages/${m.id}/`, { method: "POST", body: JSON.stringify({ action: "bookmark" }) });
      toast("Removed from saved");
      await list.reload();
    } catch (err) {
      toast(errorText(err));
    }
  }

  const words = (m: Saved) => m.body || m.attachments?.map((a) => a.title).filter(Boolean).join(", ") || "Photo or file";

  return (
    <Screen back title="Saved messages" onRefresh={list.refresh} refreshing={list.refreshing}>
      {list.loading && !list.data ? <Skeleton rows={4} /> : list.error ? <ErrorNote message={list.error} onRetry={list.refresh} /> : list.data?.length ? (
        <>
          <Rows>
            {list.data.map((m) => (
              <Row key={m.id} icon={Bookmark} title={words(m)} strong={false}
                meta={`${m.author === me ? "You" : nameOf(m.author)} · ${m.conversation}`} aside={shortWhen(m.created_at) || null}
                onPress={() => router.push({ pathname: "/conversation/[id]", params: { id: m.conversation_id, title: m.conversation, focus: m.id } })}
                onLongPress={() => setMenu(m)} />
            ))}
          </Rows>
          <Meta style={{ marginTop: 6 }}>Hold one to remove it.</Meta>
        </>
      ) : <Empty icon={Bookmark}>Nothing saved. In a chat, hold a message and tap Save.</Empty>}
      <ActionSheet open={Boolean(menu)} title={menu ? words(menu).slice(0, 60) : ""} onClose={() => setMenu(null)}
        actions={menu ? [{ label: "Remove from saved", icon: BookmarkX, onPress: () => void unsave(menu) }] : []} />
    </Screen>
  );
}
