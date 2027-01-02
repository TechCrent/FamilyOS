import { useState } from "react";
import { Text, View } from "react-native";
import { router } from "expo-router";
import { Briefcase, Plus } from "lucide-react-native";
import { Body, Card, Chips, Dropdown, Empty, ErrorNote, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, Sheet, Skeleton, TextField, useToast } from "@/design/ui";
import { LocalPages } from "@/design/PagedList";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { errorText } from "@/lib/api";
import { COUNTRIES, HOME_COUNTRY } from "@/lib/choices";
import { labelFor } from "@/lib/format";
import { standingWords, STRUCTURES, type Business, type BusinessRow } from "@/lib/business";
import { placeMeta, registerPayload } from "@/lib/place";
import { MoreOptions } from "@/design/MoreOptions";
import { PlaceChoice } from "@/design/PlaceParts";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

/** D06: the family's businesses. Each runs its own workspace; members see only what their role opens. */
export default function BusinessesScreen() {
  const { colors } = useTheme();
  const { call } = useSession();
  const toast = useToast();
  const list = useApi<BusinessRow[]>("/businesses/");
  useRefocus(() => void list.reload());
  const rows = list.data || [];

  // Register a business: first Private or Family, then the form. A family one is reviewed; the registrant runs its workspace meanwhile.
  const [open, setOpen] = useState(false);
  const [choosing, setChoosing] = useState(false);
  const [choice, setChoice] = useState<"private" | "family">("family");
  // A guardian may register a private one for a child they look after.
  const wards = useApi<{ child: { id: string; name: string } }[]>(open && choice === "private" ? "/finance/children/" : null);
  const [forWhom, setForWhom] = useState("");
  const [name, setName] = useState("");
  const [structure, setStructure] = useState<string>("llc");
  const [industry, setIndustry] = useState("");
  const [regNumber, setRegNumber] = useState("");
  const [country, setCountry] = useState(HOME_COUNTRY);
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [duplicate, setDuplicate] = useState<string | null>(null);

  function start() {
    setName("");
    setStructure("llc");
    setIndustry("");
    setRegNumber("");
    setCountry(HOME_COUNTRY);
    setFormError(null);
    setDuplicate(null);
    setForWhom("");
    setChoosing(true);
  }

  async function submit(confirmDuplicate: boolean) {
    if (!name.trim()) return setFormError("Give the business a name.");
    setBusy(true);
    setFormError(null);
    try {
      const made = await call<Business>("/businesses/", {
        method: "POST",
        body: JSON.stringify(registerPayload(choice, { name: name.trim(), structure, industry: industry.trim(), registration_number: regNumber.trim(), country: country.trim(), confirm_duplicate: confirmDuplicate }, forWhom)),
      });
      setOpen(false);
      toast(choice === "private" ? "Registered. It is private." : "Submitted for review. You run its workspace meanwhile.");
      void list.reload();
      if (made?.id) router.push({ pathname: "/business/[id]", params: { id: made.id } });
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
      title="Business"
      action={{ icon: Plus, label: "Register a business", onPress: start }}
      onRefresh={list.refresh}
      refreshing={list.refreshing}
    >
      <View style={{ height: 16 }} />
      {list.error ? <ErrorNote message={list.error} onRetry={list.refresh} /> : null}
      {list.loading ? (
        <Skeleton rows={3} />
      ) : rows.length ? (
        <LocalPages rows={rows}>{(page) => (
        <Rows>
          {page.map((b) => (
            <Row
              key={b.id}
              icon={Briefcase}
              tour="business.first" title={b.name}
              meta={placeMeta(b, [b.structure_label, b.industry || null, standingWords(b)])}
              status={b.review_status !== "approved" ? { label: labelFor(b.review_status), tone: "warning" } : null}
              onPress={() => router.push({ pathname: "/business/[id]", params: { id: b.id } })}
            />
          ))}
        </Rows>
        )}</LocalPages>
      ) : list.data ? (
        <Empty icon={Briefcase}>No businesses registered.</Empty>
      ) : null}

      <PlaceChoice open={choosing} noun="business" onClose={() => setChoosing(false)} onPick={(c) => { setChoice(c); setChoosing(false); setOpen(true); }} />
      <Sheet open={open} title={choice === "private" ? "Register a private business" : "Register a family business"} onClose={() => setOpen(false)}>
        <Body tone="secondary" style={{ marginBottom: 12 }}>{choice === "private" ? "Only you see it. Nobody has to approve it." : "The registration is reviewed. You run its workspace meanwhile."}</Body>
        <TextField label="Business name" value={name} onChangeText={setName} error={formError} />
        {choice === "private" && (wards.data || []).length ? (
          <>
            <Meta style={{ marginBottom: 6 }}>Who is it for?</Meta>
            <Dropdown label="Who is it for?" value={forWhom} onChange={setForWhom} options={[{ id: "", label: "Me" }, ...(wards.data || []).map((w) => ({ id: w.child.id, label: w.child.name }))]} />
            <View style={{ height: 16 }} />
          </>
        ) : null}
        {duplicate ? (
          <Card style={{ marginBottom: 12 }}>
            <View style={{ padding: 14, gap: 10 }}>
              <Body tone="secondary">{duplicate}</Body>
              <SecondaryButton label="Register it anyway" onPress={() => void submit(true)} />
            </View>
          </Card>
        ) : null}
        <MoreOptions label="More">
          <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 13, marginBottom: 6, marginTop: 8 }}>Legal structure</Text>
          <Chips label="Legal structure" value={structure} options={STRUCTURES.map((s) => ({ id: s, label: labelFor(s) }))} onChange={setStructure} />
          <View style={{ height: 16 }} />
          <TextField label="Industry" value={industry} onChangeText={setIndustry} />
          <Meta style={{ marginBottom: 6 }}>Country</Meta>
          <Dropdown label="Country" value={country} onChange={setCountry} options={COUNTRIES.map((c) => ({ id: c.value, label: c.label }))} />
          <View style={{ height: 16 }} />
          <TextField label="Registration number" value={regNumber} onChangeText={setRegNumber} />
        </MoreOptions>
        <View style={{ height: 12 }} />
        <PrimaryButton label={choice === "private" ? "Register it" : "Submit for review"} busy={busy} onPress={() => void submit(false)} />
      </Sheet>
    </Screen>
  );
}
