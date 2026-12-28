import { useEffect, useMemo, useState } from "react";
import { View } from "react-native";
import { router } from "expo-router";
import { Archive, ArchiveRestore, Bell, BellOff, Bookmark, MessageSquare, Pin, PinOff, SquarePen, Users } from "lucide-react-native";
import { NewChat } from "@/design/NewChat";
import { ActionSheet, Chips, Empty, ErrorNote, Meta, Row, Rows, Screen, SectionHead, Skeleton, TextField, useToast, type SheetAction } from "@/design/ui";
import { errorText } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";
import { Avatar, Ringed } from "@/design/Avatar";
import { initials } from "@/lib/people";
import { lastLine, shortWhen, type Conversation } from "@/lib/messaging";
import { useOpenDetail, withSplit } from "@/design/Split";
import ChatDetail from "@/app/conversation/[id]";

type Filter = "all" | "unread" | "groups" | "direct";
type Found = { conversation: { id: string; kind: string; title: string }; message: { id: string; body: string; author: string | null; created_at: string } };

const newestFirst = (a: Conversation, b: Conversation) => (b.last_message?.at || "").localeCompare(a.last_message?.at || "");
const pinnedFirst = (a: Conversation, b: Conversation) => Number(Boolean(b.pinned)) - Number(Boolean(a.pinned)) || newestFirst(a, b);

// D10: only conversations this person is a member of are ever returned.
function MessagesScreen() {
  const openChat = useOpenDetail("/conversation/[id]");
  const list = useApi<Conversation[]>("/messages/conversations/");
  const { nameOf, me } = useMemberNames();
  const { call } = useSession();
  const toast = useToast();
  const { refresh } = list;
  const [starting, setStarting] = useState(false);
  const [filter, setFilter] = useState<Filter>("all");
  const [showArchived, setShowArchived] = useState(false);
  const [menu, setMenu] = useState<Conversation | null>(null);
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<Found[] | null>(null);
  const [searchError, setSearchError] = useState<string | null>(null);

  // Coming back from a thread: unread counts have changed.
  useRefocus(() => void list.reload());

  useEffect(() => {
    const t = setTimeout(() => setQuery(q.trim()), 350);
    return () => clearTimeout(t);
  }, [q]);

  // Messages that match, across every chat (two characters or more).
  useEffect(() => {
    let live = true;
    if (query.length < 2) {
      setFound(null);
      return;
    }
    call<Found[]>(`/messages/search/?q=${encodeURIComponent(query)}`)
      .then((rows) => live && (setFound(rows), setSearchError(null)))
      .catch((e) => live && setSearchError(errorText(e, "Search didn't work")));
    return () => {
      live = false;
    };
  }, [call, query]);

  const all = useMemo(() => list.data || [], [list.data]);
  const matches = (c: Conversation) => {
    if (filter === "unread" && !c.unread) return false;
    if (filter === "groups" && c.kind !== "group") return false;
    if (filter === "direct" && c.kind === "group") return false;
    return true;
  };
  const active = all.filter((c) => !c.archived && matches(c));
  const groups = active.filter((c) => c.kind === "group").sort(pinnedFirst);
  const direct = active.filter((c) => c.kind !== "group").sort(pinnedFirst);
  const archived = all.filter((c) => c.archived).sort(newestFirst);
  const chatHits = query ? all.filter((c) => c.title.toLowerCase().includes(query.toLowerCase())).sort(newestFirst) : [];

  function open(c: { id: string; title: string }, focus?: string) {
    openChat({ id: c.id, title: c.title, ...(focus ? { focus } : {}) });
  }

  async function change(c: Conversation, path: string, body: object, done: string) {
    try {
      await call(`/messages/conversations/${c.id}/${path}/`, { method: "POST", body: JSON.stringify(body) });
      toast(done);
      void list.reload();
    } catch (e) {
      toast(errorText(e));
    }
  }

  function actionsFor(c: Conversation): SheetAction[] {
    return [
      c.pinned
        ? { label: "Unpin", icon: PinOff, onPress: () => void change(c, "pin", { pinned: false }, "Unpinned") }
        : { label: "Pin to the top", icon: Pin, onPress: () => void change(c, "pin", { pinned: true }, "Pinned") },
      c.muted
        ? { label: "Unmute", icon: Bell, onPress: () => void change(c, "mute", { muted: false }, "Unmuted") }
        : { label: "Mute", icon: BellOff, hint: "No alerts from this chat", onPress: () => void change(c, "mute", { muted: true }, "Muted") },
      c.archived
        ? { label: "Unarchive", icon: ArchiveRestore, onPress: () => void change(c, "archive", { archived: false }, "Back in your chats") }
        : { label: "Archive", icon: Archive, hint: "A new message brings it back", onPress: () => void change(c, "archive", { archived: true }, "Archived") },
    ];
  }

  function rowFor(c: Conversation) {
    const marks = [c.muted ? "Muted" : null].filter(Boolean).join(" · ");
    return (
      <Row
        key={c.id}
        leading={<Ringed on={c.unread > 0}><Avatar letters={initials(c.title)} size={46} /></Ringed>}
        asideIcon={c.pinned ? Pin : undefined}
        tour="chat.first" title={c.title}
        strong={c.unread > 0}
        meta={[marks || null, c.circle ? "Family Circle" : null, lastLine(c, nameOf, me)].filter(Boolean).join(" · ")}
        aside={shortWhen(c.last_message?.at) || null}
        badge={c.unread || null}
        accessibilityLabel={`${c.title}${c.unread ? `, ${c.unread} unread` : ""}${c.pinned ? ", pinned" : ""}${marks ? `, ${marks}` : ""}. ${c.observer ? "" : " Press and hold for more."}`}
        onPress={() => open(c)}
        onLongPress={c.observer ? undefined : () => setMenu(c)}
      />
    );
  }

  const searching = query.length > 0;

  return (
    <Screen title="Messages" action={{ icon: SquarePen, label: "New message", onPress: () => setStarting(true) }} onRefresh={refresh} refreshing={list.refreshing}>
      <TextField label="Search chats and messages" value={q} onChangeText={setQ} placeholder="A name or something someone said" returnKeyType="search" />

      {list.loading ? <Skeleton rows={4} /> : list.error ? <ErrorNote message={list.error} onRetry={refresh} /> : searching ? (
        <>
          <SectionHead title="Chats" aside={chatHits.length || undefined} />
          {chatHits.length ? <Rows plain>{chatHits.map(rowFor)}</Rows> : <Meta>No chat by that name.</Meta>}
          <SectionHead title="Messages" aside={found?.length || undefined} />
          {searchError ? <ErrorNote message={searchError} /> : query.length < 2 ? (
            <Meta>Type two letters or more to search messages.</Meta>
          ) : found === null ? <Skeleton rows={2} /> : found.length ? (
            <Rows>
              {found.map((f) => (
                <Row
                  key={f.message.id}
                  icon={f.conversation.kind === "group" ? Users : MessageSquare}
                  title={f.conversation.title}
                  strong={false}
                  meta={`${f.message.author === me ? "You" : nameOf(f.message.author)}: ${f.message.body}`}
                  aside={shortWhen(f.message.created_at) || null}
                  onPress={() => open(f.conversation, f.message.id)}
                />
              ))}
            </Rows>
          ) : <Meta>No message says that.</Meta>}
        </>
      ) : all.length ? (
        <>
          <View style={{ marginTop: -4 }}>
            <Chips
              label="Show"
              value={filter}
              onChange={setFilter}
              options={[
                { id: "all", label: "All" },
                { id: "unread", label: "Unread" },
                { id: "groups", label: "Groups" },
                { id: "direct", label: "Direct" },
              ]}
            />
          </View>
          {filter !== "direct" ? (
            <>
              <SectionHead title="Groups" aside={groups.length || undefined} />
              {groups.length ? <Rows plain>{groups.map(rowFor)}</Rows> : <Meta>{filter === "unread" ? "No unread group messages." : "No groups yet."}</Meta>}
            </>
          ) : null}
          {filter !== "groups" ? (
            <>
              <SectionHead title="Direct messages" aside={direct.length || undefined} />
              {direct.length ? <Rows plain>{direct.map(rowFor)}</Rows> : <Meta>{filter === "unread" ? "No unread direct messages." : "No direct messages yet."}</Meta>}
            </>
          ) : null}
          <View style={{ marginTop: 16 }}>
            <Rows><Row icon={Bookmark} title="Saved messages" strong={false} onPress={() => router.push("/saved-messages")} /></Rows>
          </View>
          {archived.length ? (
            <View style={{ marginTop: 16 }}>
              <Rows>
                <Row
                  icon={Archive}
                  title={showArchived ? "Hide archived chats" : "Archived"}
                  strong={false}
                  meta={`${archived.length} chat${archived.length === 1 ? "" : "s"}`}
                  onPress={() => setShowArchived((v) => !v)}
                />
              </Rows>
              {showArchived ? <View style={{ marginTop: 8 }}><Rows plain>{archived.map(rowFor)}</Rows></View> : null}
            </View>
          ) : null}
        </>
      ) : (
        <Empty icon={MessageSquare}>No conversations yet. Tap the pencil to message someone or start a group.</Empty>
      )}
      <ActionSheet open={Boolean(menu)} title={menu?.title || ""} actions={menu ? actionsFor(menu) : []} onClose={() => setMenu(null)} />
      <NewChat open={starting} onClose={() => setStarting(false)} />
    </Screen>
  );
}

export default withSplit(MessagesScreen, ChatDetail, "/conversation/[id]", "Choose a chat to read it here.");
