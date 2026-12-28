/**
 * A group's info: its name and description, its
 * members, adding people, and its permissions, like WhatsApp's group settings. Admins change
 * the settings; everyone else sees what they are. The server enforces every rule.
 */
import { useCallback, useEffect, useState } from "react";
import { View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { Shield, UserPlus, UserRound } from "lucide-react-native";
import { ActionSheet, Body, ErrorNote, LinkButton, Meta, Row, Rows, Screen, SecondaryButton, SectionHead, Segmented, Skeleton, useToast, type SheetAction } from "@/design/ui";
import { FormSheet } from "@/design/forms";
import { PeopleSheet } from "@/design/PeopleSheet";
import { addEach } from "@/lib/addMany";
import { errorText, loadError } from "@/lib/api";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";
import { useRecordNav } from "@/lib/navigation";
import { closePane } from "@/design/Split";

type Group = {
  id: string; title: string; description: string; kind: string; my_role: string;
  posting_policy: "everyone" | "admins";
  mention_everyone_policy: "everyone" | "admins" | "nobody";
  add_members_policy: "everyone" | "admins";
  edit_info_policy: "everyone" | "admins";
  can_add_members: boolean; can_edit_info: boolean;
  /** The admins' rule: may new members see earlier messages (then whoever adds them chooses). */
  history_visible_to_new_members: boolean;
};
type Member = { username: string; name: string; role: string; from_now_on?: boolean };

const WHO: Record<string, string> = { everyone: "Every member", admins: "Admins only", nobody: "No one" };

export default function GroupScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const nav = useRecordNav("Conversation", id);
  const { call } = useSession();
  const toast = useToast();
  const { members: family, me } = useMemberNames();
  const base = `/messages/conversations/${id}`;
  const [group, setGroup] = useState<Group | null>(null);
  const [members, setMembers] = useState<Member[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [adding, setAdding] = useState(false);
  const [addingByName, setAddingByName] = useState(false);
  const [menu, setMenu] = useState<{ title: string; actions: SheetAction[] } | null>(null);
  // Someone picked to add, waiting for "earlier messages or not" when the group allows the choice.
  const [pending, setPending] = useState<{ usernames: string[]; name: string; byName: boolean } | null>(null);

  const load = useCallback(async () => {
    try {
      const [g, m] = await Promise.all([call<Group>(`${base}/`), call<Member[]>(`${base}/members/`)]);
      setGroup(g);
      setMembers(m);
      setError(null);
    } catch (err) {
      setError(loadError(err, "Could not load this group"));
    }
  }, [base, call]);
  useEffect(() => {
    void load();
  }, [load]);

  /** Runs an action; true when it worked, so a follow-up (like leaving the screen) only happens then. */
  async function act(run: () => Promise<unknown>, done: string) {
    setError(null);
    try {
      await run();
      toast(done);
      await load();
      return true;
    } catch (err) {
      setError(errorText(err));
      return false;
    }
  }
  const setPolicy = (field: string, value: string) =>
    act(() => call(`${base}/policy/`, { method: "POST", body: JSON.stringify({ [field]: value }) }), "Setting changed");

  const addMember = (username: string, shareHistory?: boolean) =>
    call(`${base}/members/`, { method: "POST", body: JSON.stringify(shareHistory === undefined ? { username } : { username, share_history: shareHistory }) });

  /** Adds straight away when the group doesn't share earlier messages; otherwise asks first. */
  async function startAdding(usernames: string[], name: string, byName: boolean) {
    if (group?.history_visible_to_new_members) {
      setPending({ usernames, name, byName });
      return;
    }
    await addAll(usernames);
  }

  async function addAfterChoice(usernames: string[], shareHistory: boolean) {
    setPending(null);
    try {
      await addAll(usernames, shareHistory);
    } catch (err) {
      setError(errorText(err));
    }
  }

  /** One request per person; the sheet keeps only the ones that failed (PartialAddError). */
  async function addAll(usernames: string[], shareHistory?: boolean) {
    const names = new Map([...addable, ...members].map((p) => [p.username, p.name]));
    try {
      await addEach(usernames, (k) => names.get(k) || k, (u) => addMember(u, shareHistory), errorText);
    } finally {
      await load();
    }
    toast("Added");
  }

  if (!group) return <Screen back pin={nav} title=" ">{error ? <ErrorNote message={error} onRetry={() => void load()} /> : <Skeleton rows={4} />}</Screen>;
  const admin = group.my_role === "admin";
  const inGroup = new Set(members.map((m) => m.username));
  const allPeople = (family.data || []).filter((p) => p.username && !p.is_deceased).map((p) => ({ username: p.username as string, name: p.display_name }));
  const addable = (family.data || []).filter((p) => p.username && !p.is_deceased && !inGroup.has(p.username)).map((p) => ({ username: p.username as string, name: p.display_name }));

  function memberMenu(m: Member) {
    if (m.username === me) return undefined;
    if (!admin) return undefined;
    const actions: SheetAction[] = [
      m.role === "admin"
        ? { label: "Remove as admin", onPress: () => void act(() => call(`${base}/members/${m.username}/`, { method: "PATCH", body: JSON.stringify({ role: "member" }) }), `${m.name} is no longer an admin`) }
        : { label: "Make admin", onPress: () => void act(() => call(`${base}/members/${m.username}/`, { method: "PATCH", body: JSON.stringify({ role: "admin" }) }), `${m.name} is now an admin`) },
      // Asks first.
      { label: "Remove from the group", destructive: true, onPress: () => setTimeout(() => setMenu({
        title: `Remove ${m.name}?`,
        actions: [{ label: "Remove from the group", destructive: true, hint: "They stop seeing new messages.", onPress: () => void act(() => call(`${base}/members/${m.username}/`, { method: "DELETE" }), `${m.name} removed`) }],
      }), 320) },
    ];
    return () => setMenu({ title: m.name, actions });
  }

  return (
    <Screen back pin={nav} title={group.title} onRefresh={() => void load()} refreshing={false}>
      {group.description ? <Body tone="secondary" style={{ marginTop: 6 }}>{group.description}</Body> : null}
      {group.can_edit_info ? <View style={{ alignItems: "flex-start", marginTop: 6 }}><LinkButton label="Edit name and description" onPress={() => setEditing(true)} /></View> : null}
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}

      <SectionHead title="Members" aside={members.length} action={group.can_add_members ? { label: "Add", onPress: () => setAdding(true) } : undefined} />
      <Rows>
        {members.map((m) => (
          <Row
            key={m.username}
            icon={m.role === "admin" ? Shield : UserRound}
            title={m.username === me ? `${m.name} (you)` : m.name}
            meta={group.history_visible_to_new_members && m.from_now_on ? `@${m.username} · from now on` : `@${m.username}`}
            status={m.role === "admin" ? { label: "Admin", tone: "info" } : null}
            onPress={memberMenu(m)}
          />
        ))}
      </Rows>
      {group.can_add_members ? (
        <View style={{ marginTop: 10 }}>
          <Rows>
            <Row icon={UserPlus} title="Add people" onPress={() => setAdding(true)} />
            {/* Someone outside the family list (e.g. Family Circle), by their exact username. */}
            <Row icon={UserPlus} title="Add by username" strong={false} meta="For someone not in the family list" onPress={() => setAddingByName(true)} />
          </Rows>
        </View>
      ) : null}

      <SectionHead title="Group settings" />
      {admin ? (
        <View style={{ gap: 14 }}>
          <Meta>Send messages</Meta>
          <Segmented label="Who can send messages" value={group.posting_policy} onChange={(v) => void setPolicy("posting_policy", v)} options={[{ id: "everyone", label: "Every member" }, { id: "admins", label: "Admins only" }]} />
          <Meta>Use @everyone</Meta>
          <Segmented label="Who can use @everyone" value={group.mention_everyone_policy} onChange={(v) => void setPolicy("mention_everyone_policy", v)} options={[{ id: "everyone", label: "Everyone" }, { id: "admins", label: "Admins" }, { id: "nobody", label: "No one" }]} />
          <Meta>Add members</Meta>
          <Segmented label="Who can add members" value={group.add_members_policy} onChange={(v) => void setPolicy("add_members_policy", v)} options={[{ id: "everyone", label: "Every member" }, { id: "admins", label: "Admins only" }]} />
          <Meta>Change the name and description</Meta>
          <Segmented label="Who can change the name and description" value={group.edit_info_policy} onChange={(v) => void setPolicy("edit_info_policy", v)} options={[{ id: "everyone", label: "Every member" }, { id: "admins", label: "Admins only" }]} />
          <Meta>New members see earlier messages</Meta>
          <Segmented
            label="New members see earlier messages"
            value={group.history_visible_to_new_members ? "yes" : "no"}
            onChange={(v) => void act(() => call(`${base}/`, { method: "PATCH", body: JSON.stringify({ history_visible_to_new_members: v === "yes" }) }), "Setting changed")}
            options={[{ id: "yes", label: "Yes" }, { id: "no", label: "No" }]}
          />
        </View>
      ) : (
        <Rows>
          <Row strong={false} title="Send messages" meta={WHO[group.posting_policy]} />
          <Row strong={false} title="Use @everyone" meta={WHO[group.mention_everyone_policy]} />
          <Row strong={false} title="Add members" meta={WHO[group.add_members_policy]} />
          <Row strong={false} title="Change the name and description" meta={WHO[group.edit_info_policy]} />
          <Row strong={false} title="New members see earlier messages" meta={group.history_visible_to_new_members ? "Yes" : "No"} />
        </Rows>
      )}

      <View style={{ marginTop: 24 }}>
        <SecondaryButton
          label="Leave the group"
          danger
          onPress={() =>
            setMenu({
              title: `Leave ${group.title}?`,
              actions: [{ label: "Leave", destructive: true, hint: "Your messages stay in the group.", onPress: () => void act(() => call(`${base}/members/${me}/`, { method: "DELETE" }), "You left the group").then((ok) => { if (ok) { closePane("/conversation/[id]"); router.replace("/messages"); } }) }],
            })
          }
        />
      </View>

      <ActionSheet open={Boolean(menu)} title={menu?.title || ""} actions={menu?.actions || []} onClose={() => setMenu(null)} />
      {/* The adder's choice. Someone added by username is usually from outside the family, so
          "from now on" comes first for them. */}
      <ActionSheet
        open={Boolean(pending)}
        title={pending ? `Add ${pending.name}` : ""}
        actions={pending ? (() => {
          const share: SheetAction = { label: "Share earlier messages", onPress: () => void addAfterChoice(pending.usernames, true) };
          const fresh: SheetAction = { label: "Only from now on", onPress: () => void addAfterChoice(pending.usernames, false) };
          return pending.byName ? [fresh, share] : [share, fresh];
        })() : []}
        onClose={() => setPending(null)}
      />
      <PeopleSheet
        open={adding}
        title="Add people"
        people={allPeople}
        taken={[...inGroup]}
        submitLabel={(n) => (n > 1 ? `Add ${n} people` : "Add")}
        onSubmit={async (usernames) => {
          const first = allPeople.find((p) => p.username === usernames[0])?.name || usernames[0];
          await startAdding(usernames, usernames.length > 1 ? `${usernames.length} people` : first, false);
        }}
        onClose={() => setAdding(false)}
      />
      <FormSheet
        open={addingByName}
        title="Add by username"
        fields={[{ name: "username", label: "Username", required: true }]}
        submitLabel="Add"
        onClose={() => setAddingByName(false)}
        onSubmit={async (v) => {
          const username = String(v.username || "").trim();
          if (group.history_visible_to_new_members) {
            setPending({ usernames: [username], name: username, byName: true });
            return;
          }
          await addMember(username);
          toast("Added");
          await load();
        }}
      />
      <FormSheet
        open={editing}
        title="Edit the group"
        fields={[
          { name: "title", label: "Name", initial: group.title, required: true },
          { name: "description", label: "Description (optional)", initial: group.description, multiline: true },
        ]}
        submitLabel="Save"
        onSubmit={async (v) => {
          await call(`${base}/`, { method: "PATCH", body: JSON.stringify({ title: v.title, description: v.description }) });
          toast("Saved");
          await load();
        }}
        onClose={() => setEditing(false)}
      />
    </Screen>
  );
}
