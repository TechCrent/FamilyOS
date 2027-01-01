import { useState } from "react";
import { Text, View } from "react-native";
import { router } from "expo-router";
import { Building2, Hammer, Plus } from "lucide-react-native";
import { Body, Card, Chips, Dropdown, Empty, ErrorNote, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, Segmented, Sheet, Skeleton, TextField, useToast } from "@/design/ui";
import { LocalPages } from "@/design/PagedList";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { errorText } from "@/lib/api";
import { COUNTRIES, HOME_COUNTRY } from "@/lib/choices";
import { labelFor } from "@/lib/format";
import { OWNERSHIP, ownershipWords, PROPERTY_TYPES, type Job, type Property, type PropertyRow } from "@/lib/property";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

/** D05: the property this person can see. Individually owned property is private to its owner and the people they choose. */
export default function PropertiesScreen() {
  const { colors } = useTheme();
  const { call } = useSession();
  const toast = useToast();
  const list = useApi<PropertyRow[]>("/properties/");
  // Repairs given to me as a contractor: only those jobs, nothing about the property itself.
  const jobList = useApi<Job[]>("/properties/jobs/");
  useRefocus(() => { void list.reload(); void jobList.reload(); });
  const rows = list.data || [];
  const jobs = jobList.data || [];

  // Register a property (same payload as the console). Registering doesn't establish ownership.
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [type, setType] = useState<string>("residential");
  const [ownership, setOwnership] = useState<string>("collective");
  const [city, setCity] = useState("");
  const [country, setCountry] = useState(HOME_COUNTRY);
  const [address, setAddress] = useState("");
  const [titleRef, setTitleRef] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [duplicate, setDuplicate] = useState<string | null>(null);

  function start() {
    setName("");
    setType("residential");
    setOwnership("collective");
    setCity("");
    setCountry(HOME_COUNTRY);
    setAddress("");
    setTitleRef("");
    setDescription("");
    setFormError(null);
    setDuplicate(null);
    setOpen(true);
  }

  async function submit(confirmDuplicate: boolean) {
    if (!name.trim()) return setFormError("Give the property a name.");
    setBusy(true);
    setFormError(null);
    try {
      const made = await call<Property>("/properties/", {
        method: "POST",
        body: JSON.stringify({
          name: name.trim(), property_type: type, ownership, city: city.trim(), country: country.trim(),
          address_line: address.trim(), title_reference: titleRef.trim(), description: description.trim(), confirm_duplicate: confirmDuplicate,
        }),
      });
      setOpen(false);
      toast("Submitted for review.");
      void list.reload();
      if (made?.id) router.push({ pathname: "/property/[id]", params: { id: made.id } });
    } catch (err) {
      if ((err as { code?: string }).code === "possible_duplicate") setDuplicate(errorText(err));
      else setFormError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen
      back
      title="Property"
      action={{ icon: Plus, label: "Register a property", onPress: start }}
      onRefresh={list.refresh}
      refreshing={list.refreshing}
    >
      {list.error ? <ErrorNote message={list.error} onRetry={list.refresh} /> : null}
      {jobs.length ? (
        <>
          <Meta style={{ marginBottom: 6 }}>Your jobs</Meta>
          <Rows>
            {jobs.map((j) => (
              <Row key={j.id} icon={Hammer} title={`${j.category_label}: ${j.property.name}`} meta={[j.reference, j.property.address || null].filter(Boolean).join(" · ")}
                status={{ label: j.status_label, tone: j.status === "approved" || j.status === "in_progress" ? "warning" : "success" }}
                onPress={() => router.push(`/property/job/${j.id}`)} />
            ))}
          </Rows>
          <View style={{ height: 16 }} />
        </>
      ) : null}
      {list.loading ? (
        <Skeleton rows={3} />
      ) : rows.length ? (
        <LocalPages rows={rows}>{(page) => (
        <Rows>
          {page.map((p) => (
            <Row
              key={p.id}
              icon={Building2}
              tour="property.first" title={p.name}
              meta={[labelFor(p.property_type), p.city || null, p.ownership === "individual" && p.owner ? `owned by ${p.owner}` : ownershipWords(p.ownership)].filter(Boolean).join(" · ")}
              status={p.review_status !== "approved" ? { label: labelFor(p.review_status), tone: "warning" } : null}
              onPress={() => router.push({ pathname: "/property/[id]", params: { id: p.id } })}
            />
          ))}
        </Rows>
        )}</LocalPages>
      ) : list.data && !jobs.length ? (
        <Empty icon={Building2}>No property you can see.</Empty>
      ) : null}

      <Sheet open={open} title="Register a property" onClose={() => setOpen(false)}>
        <Body tone="secondary" style={{ marginBottom: 12 }}>Registering doesn't establish ownership; someone else reviews and verifies it.</Body>
        <TextField label="Property name" value={name} onChangeText={setName} />
        <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 13, marginBottom: 6 }}>Type</Text>
        <Chips label="Type" value={type} options={PROPERTY_TYPES.map((t) => ({ id: t, label: labelFor(t) }))} onChange={setType} />
        <View style={{ height: 16 }} />
        <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 13, marginBottom: 6 }}>Who owns it</Text>
        <Segmented label="Who owns it" value={ownership} onChange={setOwnership} options={OWNERSHIP.map((o) => ({ id: o.id, label: o.label }))} />
        <View style={{ height: 16 }} />
        <TextField label="Town or city" value={city} onChangeText={setCity} />
        <Meta style={{ marginBottom: 6 }}>Country</Meta>
        <Dropdown label="Country" value={country} onChange={setCountry} options={COUNTRIES.map((c) => ({ id: c.value, label: c.label }))} />
        <View style={{ height: 16 }} />
        <TextField label="Address" value={address} onChangeText={setAddress} />
        <TextField label="Title or registry reference" value={titleRef} onChangeText={setTitleRef} />
        <TextField label="Description" value={description} onChangeText={setDescription} multiline style={{ minHeight: 72, textAlignVertical: "top" }} error={formError} />
        {duplicate ? (
          <Card style={{ marginBottom: 12 }}>
            <View style={{ padding: 14, gap: 10 }}>
              <Body tone="secondary">{duplicate}</Body>
              <SecondaryButton label="Register it anyway" onPress={() => void submit(true)} />
            </View>
          </Card>
        ) : null}
        <PrimaryButton label="Submit for review" busy={busy} onPress={() => void submit(false)} />
      </Sheet>
    </Screen>
  );
}
