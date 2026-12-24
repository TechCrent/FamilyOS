import { useCallback, useState } from "react";
import { AppState } from "react-native";
import { router, useFocusEffect } from "expo-router";
import { MessageSquare, PenSquare, User } from "lucide-react-native";
import { ActionSheet, Empty, ErrorNote, Row, Rows, Screen, Skeleton, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { formatRelative } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { Avatar, Ringed } from "@/design/Avatar";
import { initials } from "@/lib/circle";
import { useOpenDetail, withSplit } from "@/design/Split";
import ChatScreen from "@/app/chat/[id]";

type Chat = { id: string; title: string; unread: number; last_message: { body: string; at: string } | null };
type Contact = { username: string; name: string };

const LIST_CHECK_MS = 15_000;

/** Messages: your chats with the family, and starting one with someone you're connected through. */
function MessagesScreen() {
  const openChat = useOpenDetail("/chat/[id]");
  const { call } = useSession();
  const toast = useToast();
  const chats = useApi<Chat[]>("/messages/conversations/");
  const contacts = useApi<Contact[]>("/circle/me/contacts/");
  const [picking, setPicking] = useState(false);
  const reloadChats = chats.reload;

  // Fresh whenever the tab comes back into view, and quietly every so often while it's open.
  useFocusEffect(useCallback(() => {
    void reloadChats();
    const tick = setInterval(() => { if (AppState.currentState === "active") void reloadChats(); }, LIST_CHECK_MS);
    return () => clearInterval(tick);
  }, [reloadChats]));

  async function start(c: Contact) {
    setPicking(false);
    try {
      const conv = await call<{ id: string }>("/messages/conversations/direct/", { method: "POST", body: JSON.stringify({ username: c.username }) });
      openChat({ id: conv.id });
    } catch (err) {
      toast(errorText(err));
    }
  }

  return (
    <Screen title="Messages" onRefresh={chats.refresh} refreshing={chats.refreshing}
      action={contacts.data?.length ? { icon: PenSquare, label: "New message", onPress: () => setPicking(true) } : undefined}>
      {chats.loading ? <Skeleton rows={3} /> : chats.error ? <ErrorNote message={chats.error} onRetry={chats.refresh} /> : chats.data?.length ? (
        <Rows plain>
          {chats.data.map((c) => (
            <Row key={c.id} leading={<Ringed on={c.unread > 0}><Avatar letters={initials(c.title)} size={46} /></Ringed>} title={c.title} strong={c.unread > 0}
              meta={c.last_message ? `${c.last_message.body} · ${formatRelative(c.last_message.at)}` : null}
              badge={c.unread || null} onPress={() => openChat({ id: c.id })} />
          ))}
        </Rows>
      ) : (
        <Empty icon={MessageSquare}>No messages yet.</Empty>
      )}
      <ActionSheet open={picking} title="New message" onClose={() => setPicking(false)}
        actions={(contacts.data || []).map((c) => ({ label: c.name, icon: User, onPress: () => void start(c) }))} />
    </Screen>
  );
}

export default withSplit(MessagesScreen, ChatScreen, "/chat/[id]", "Choose a chat to read it here.");
