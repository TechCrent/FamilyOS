import { useEffect, useMemo, useState } from "react";
import { View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { Contact as ContactIcon, Plus, Siren } from "lucide-react-native";
import { Body, Chips, Empty, ErrorNote, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, SectionHead, Segmented, Sheet, Skeleton, TextField, useToast } from "@/design/ui";
import { Avatar } from "@/design/Avatar";
import { clearParams } from "@/lib/usedParams";
import { errorText } from "@/lib/api";
import { labelFor } from "@/lib/format";
import { primaryChannel, type Contact, type ContactsOverview } from "@/lib/contacts";
import { initials } from "@/lib/people";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { LocalPages } from "@/design/PagedList";
import { useRefocus } from "@/lib/useRefocus";
import { undoAction } from "@/lib/undo";

type Whose = "all" | "personal" | "family";

/** D04: the people and organisations the family deals with. Emergency contacts first. */
export default function ContactsScreen() {
  const { call } = useSession();
  const toast = useToast();
  const overview = useApi<ContactsOverview>("/contacts/overview/");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [whose, setWhose] = useState<Whose>("all");
  useEffect(() => {
    const t = setTimeout(() => setQuery(q.trim()), 300);
    return () => clearTimeout(t);
  }, [q]);
  const params = new URLSearchParams();
  if (query) params.set("q", query);
  if (whose !== "all") params.set("ownership", whose);
  const list = useApi<Contact[]>(`/contacts/?${params.toString()}`);
  useRefocus(() => void list.reload());

  const contacts = useMemo(() => [...(list.data || [])].sort((a, b) => a.display_name.localeCompare(b.display_name)), [list.data]);
  const emergency = contacts.filter((c) => c.is_emergency);
  const rest = contacts.filter((c) => !c.is_emergency);

  const row = (c: Contact) => {
    const main = primaryChannel(c);
    return (
      <Row
        key={c.id}
        leading={<Avatar letters={initials(c.display_name)} size={40} />}
        tour="contact.first" title={c.display_name}
        meta={[c.organisation_name && c.organisation_name !== c.display_name ? c.organisation_name : null, main ? main.value : null].filter(Boolean).join(" · ") || labelFor(c.identity_type)}
        aside={c.ownership_type === "personal" ? "Mine" : null}
        onPress={() => router.push({ pathname: "/contact/[id]", params: { id: c.id } })}
      />
    );
  };

  // Add a contact (same payload as the console).
  const [adding, setAdding] = useState(false);
  const [owner, setOwner] = useState<"personal" | "family">("personal");
  const [kind, setKind] = useState<"person" | "business">("person");
  const [name, setName] = useState("");
  const [org, setOrg] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [duplicate, setDuplicate] = useState<{ body: Record<string, unknown>; message: string } | null>(null);

  // A quick action (Home, search) opens this form straight away (Batch 8.1).
  const { new: askedNew } = useLocalSearchParams<{ new?: string }>();
  useEffect(() => {
    if (!askedNew) return;
    startNew();
    // Used once: a revisit doesn't reopen it, and the next quick action does.
    clearParams({ new: undefined });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [askedNew]);

  function startNew() {
    setOwner("personal");
    setKind("person");
    setName("");
    setOrg("");
    setPhone("");
    setEmail("");
    setFormError(null);
    setAdding(true);
  }

  async function send(body: Record<string, unknown>) {
    const made = await call<{ id?: string; undo?: string }>("/contacts/", { method: "POST", body: JSON.stringify(body) });
    setAdding(false);
    toast("Contact added", undoAction(call, made?.undo, () => { void list.reload(); router.navigate("/contacts"); }, toast));
    void list.reload();
    if (made?.id) router.push({ pathname: "/contact/[id]", params: { id: made.id } });
  }

  async function create() {
    if (!name.trim()) return setFormError("Write a name.");
    const channels = [];
    if (phone.trim()) channels.push({ channel_type: "mobile", value: phone.trim() });
    if (email.trim()) channels.push({ channel_type: "email", value: email.trim() });
    const body: Record<string, unknown> = {
      ownership_type: owner,
      display_name: name.trim(),
      identity_type: kind,
      organisation_name: org.trim(),
      title: "",
      categories: [],
      channels,
      shared_notes: "",
      private_notes: "",
      addresses: [],
    };
    setBusy(true);
    setFormError(null);
    try {
      await send(body);
    } catch (err) {
      if ((err as { code?: string }).code === "possible_duplicate") setDuplicate({ body, message: errorText(err) });
      else setFormError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen back title="Contacts" action={{ icon: Plus, label: "Add a contact", onPress: startNew }} onRefresh={list.refresh} refreshing={list.refreshing}>
      <View style={{ marginTop: 8 }}>
        <TextField label="Search contacts" value={q} onChangeText={setQ} placeholder="Name, organisation or number" returnKeyType="search" />
      </View>
      <View style={{ marginTop: -6 }}>
        <Chips label="Whose" value={whose} onChange={setWhose} options={[{ id: "all", label: "Everything I can see" }, { id: "personal", label: "Mine" }, { id: "family", label: "The family's" }]} />
      </View>

      {list.loading ? <View style={{ marginTop: 16 }}><Skeleton rows={4} /></View> : list.error ? <View style={{ marginTop: 16 }}><ErrorNote message={list.error} onRetry={list.refresh} /></View> : contacts.length ? (
        <>
          {emergency.length ? (
            <>
              <SectionHead title="In an emergency" aside={emergency.length} />
              <Rows>{emergency.map(row)}</Rows>
            </>
          ) : null}
          <SectionHead title={emergency.length ? "Everyone else" : "Contacts"} aside={rest.length || undefined} />
          {rest.length ? <LocalPages rows={rest} resetKey={`${query}|${whose}`}>{(page) => <Rows>{page.map(row)}</Rows>}</LocalPages> : <Empty>No other contacts.</Empty>}
        </>
      ) : (
        <View style={{ marginTop: 16 }}><Empty icon={query ? ContactIcon : Siren}>{query ? "No contact matches that search." : "No contacts yet. Tap + to add one."}</Empty></View>
      )}

      <Sheet open={adding} title="Add a contact" onClose={() => setAdding(false)}>
        <TextField label="Name" value={name} onChangeText={setName} autoCapitalize="words" autoFocus error={formError} />
        {overview.data?.can.manage ? (
          <>
            <Meta style={{ marginBottom: 6 }}>Whose contact</Meta>
            <Segmented label="Whose contact" value={owner} onChange={setOwner} options={[{ id: "personal", label: "Mine (private)" }, { id: "family", label: "The family's" }]} />
            <View style={{ height: 14 }} />
          </>
        ) : (
          <Meta style={{ marginBottom: 12 }}>Your own contacts are private to you.</Meta>
        )}
        <Segmented label="Person or organisation" value={kind} onChange={setKind} options={[{ id: "person", label: "A person" }, { id: "business", label: "An organisation" }]} />
        <View style={{ height: 14 }} />
        <TextField label={kind === "person" ? "Organisation (optional)" : "Department or branch (optional)"} value={org} onChangeText={setOrg} autoCapitalize="words" />
        <TextField label="Mobile (optional)" value={phone} onChangeText={setPhone} keyboardType="phone-pad" autoComplete="tel" />
        <TextField label="Email (optional)" value={email} onChangeText={setEmail} keyboardType="email-address" autoCapitalize="none" autoComplete="email" />
        <PrimaryButton label="Add contact" onPress={create} busy={busy} />
      </Sheet>
      <Sheet open={Boolean(duplicate)} title="Possible duplicate" onClose={() => setDuplicate(null)}>
        <Body tone="secondary" style={{ marginBottom: 16 }}>{duplicate?.message || ""}</Body>
        <View style={{ gap: 10 }}>
          <SecondaryButton label="Go back and check" onPress={() => setDuplicate(null)} />
          <PrimaryButton
            label="Add anyway"
            onPress={async () => {
              if (!duplicate) return;
              const body = { ...duplicate.body, confirm_duplicate: true };
              setDuplicate(null);
              try {
                await send(body);
              } catch (err) {
                setFormError(errorText(err));
              }
            }}
          />
        </View>
      </Sheet>
    </Screen>
  );
}
