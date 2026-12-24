/**
 * Starting a conversation from the phone: message
 * one person (search by name or @username), or make a group and pick its members. Anyone in the
 * family with the app can be messaged, whatever their age.
 */
import { useEffect, useMemo, useState } from "react";
import { View } from "react-native";
import { router } from "expo-router";
import { ActionSheet, CheckRow, Meta, PrimaryButton, Sheet, TextField, useToast } from "./ui";
import { PersonSheet } from "./forms";
import { errorText } from "@/lib/api";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";

export function useMessageSomeone() {
  const { call } = useSession();
  return async (username: string) => {
    const conv = await call<{ id: string; title: string }>("/messages/conversations/direct/", { method: "POST", body: JSON.stringify({ username }) });
    router.push({ pathname: "/conversation/[id]", params: { id: conv.id, title: conv.title } });
  };
}

export function NewChat({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { members, me } = useMemberNames();
  const { call } = useSession();
  const messageSomeone = useMessageSomeone();
  const toast = useToast();
  const [step, setStep] = useState<"choose" | "person" | "group" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const people = useMemo(
    () => (members.data || []).filter((m) => m.username && m.username !== me && !m.is_deceased).map((m) => ({ username: m.username as string, name: m.display_name })),
    [members.data, me],
  );

  // Group form.
  const [name, setName] = useState("");
  const [about, setAbout] = useState("");
  const [q, setQ] = useState("");
  const [chosen, setChosen] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase().replace(/^@/, "");
    return people.filter((p) => !needle || p.name.toLowerCase().includes(needle) || p.username.toLowerCase().includes(needle));
  }, [people, q]);

  // The steps run on their own: choosing closes the first sheet (and tells the screen), and the
  // next sheet still opens.
  useEffect(() => {
    if (open) setStep("choose");
  }, [open]);
  const current = step;
  const close = () => {
    setStep(null);
    setError(null);
    onClose();
  };

  async function createGroup() {
    if (!name.trim()) return setError("Give the group a name.");
    if (!chosen.length) return setError("Choose at least one person.");
    setBusy(true);
    setError(null);
    try {
      const conv = await call<{ id: string; title: string }>("/messages/conversations/", {
        method: "POST",
        body: JSON.stringify({ title: name.trim(), description: about.trim(), members: chosen }),
      });
      setName("");
      setAbout("");
      setChosen([]);
      close();
      router.push({ pathname: "/conversation/[id]", params: { id: conv.id, title: conv.title } });
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <ActionSheet
        open={current === "choose"}
        title="New message"
        onClose={close}
        actions={[
          { label: "Message someone", hint: "Search by name or @username", onPress: () => setStep("person") },
          { label: "New group", hint: "Name it and choose who's in it", onPress: () => { setError(null); setStep("group"); } },
        ]}
      />
      <PersonSheet
        open={current === "person"}
        title="Message someone"
        people={people}
        onPick={(username) => {
          // The picker closes straight away, so a failure is shown as a message, not under a field.
          if (username) void messageSomeone(username).catch((err) => toast(errorText(err, "Could not open the conversation")));
        }}
        onClose={close}
      />
      <Sheet open={current === "group"} title="New group" onClose={close}>
        <TextField label="Group name" value={name} onChangeText={setName} placeholder="e.g. Reunion planning" error={error} />
        <TextField label="Description (optional)" value={about} onChangeText={setAbout} />
        <Meta style={{ marginBottom: 6 }}>{chosen.length ? `${chosen.length} chosen. You'll be its admin.` : "Choose who's in it. You'll be its admin."}</Meta>
        <TextField label="Find people" value={q} onChangeText={setQ} placeholder="Name or @username" autoCapitalize="none" />
        <View style={{ marginBottom: 14 }}>
          {shown.map((p) => (
            <CheckRow
              key={p.username}
              label={p.name}
              meta={`@${p.username}`}
              checked={chosen.includes(p.username)}
              onToggle={() => setChosen((c) => (c.includes(p.username) ? c.filter((x) => x !== p.username) : [...c, p.username]))}
            />
          ))}
          {!shown.length ? <Meta>No one matches.</Meta> : null}
        </View>
        <PrimaryButton label="Create group" onPress={() => void createGroup()} busy={busy} />
      </Sheet>
    </>
  );
}
