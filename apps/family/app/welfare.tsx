import { useState } from "react";
import { Linking, Pressable, Text, View } from "react-native";
import { router } from "expo-router";
import { HandHeart, LifeBuoy, Phone, Siren, UserPlus } from "lucide-react-native";
import { AreaBar, useAreaPage } from "@/design/AreaBar";
import { Tap } from "@/design/Motion";
import { LocalPages } from "@/design/PagedList";
import { ActionSheet, Body, Chips, Dropdown, Empty, ErrorNote, Meta, PrimaryButton, Row, Rows, Screen, SectionHead, Segmented, Sheet, Skeleton, TextField, useToast } from "@/design/ui";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { TourTarget } from "@/design/Tour";
import { errorText } from "@/lib/api";
import { RELATIONS } from "@/lib/choices";
import { formatDateTime, labelFor, statusTone } from "@/lib/format";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";
import {
  contactProblem,
  KINDS,
  OPEN,
  priorityTone,
  PRIORITIES,
  PURPOSES,
  supportRequestProblem,
  URGENCY,
  type Case,
  type EmergencyContact,
  type Incident,
  type IncidentRow,
} from "@/lib/welfare";

/**
 * D15 as an area: Emergencies, Support and Contacts, with
 * Report an emergency always one tap away in the centre, in the danger colour.
 */
export default function WelfareScreen() {
  const [page, setPage] = useAreaPage<"emergencies" | "support" | "contacts">("welfare", ["emergencies", "support", "contacts"]);
  const { colors } = useTheme();
  const { call } = useSession();
  const toast = useToast();
  const { nameOf } = useMemberNames();
  const incidents = useApi<{ notice: string; can_respond: boolean; incidents: IncidentRow[] }>("/welfare/incidents/");
  const cases = useApi<Case[]>("/welfare/cases/");
  const categories = useApi<{ id: string; name: string }[]>("/welfare/categories/");
  const contacts = useApi<EmergencyContact[]>("/welfare/emergency-contacts/");
  useRefocus(() => {
    void incidents.reload();
    void cases.reload();
  });
  const [error, setError] = useState<string | null>(null);

  // Report an emergency (same payload as the console).
  const [reporting, setReporting] = useState(false);
  const [kind, setKind] = useState<string>("medical");
  const [priority, setPriority] = useState<string>("high");
  const [where, setWhere] = useState("");
  const [what, setWhat] = useState("");
  const [danger, setDanger] = useState<"no" | "yes">("no");
  const [done, setDone] = useState("");
  const [help, setHelp] = useState("");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  function startReport() {
    setKind("medical");
    setPriority("high");
    setWhere("");
    setWhat("");
    setDanger("no");
    setDone("");
    setHelp("");
    setFormError(null);
    setReporting(true);
  }

  async function report() {
    setBusy(true);
    setFormError(null);
    try {
      const inc = await call<Incident>("/welfare/incidents/", {
        method: "POST",
        body: JSON.stringify({ kind, priority, description: what.trim(), location: where.trim(), immediate_danger: danger === "yes", action_taken: done.trim(), help_needed: help.trim(), affected: [] }),
      });
      setReporting(false);
      toast("Reported. The family's responders have been alerted.");
      void incidents.reload();
      if (inc?.id) router.push({ pathname: "/incident/[id]", params: { id: inc.id } });
    } catch (err) {
      setFormError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  // Ask for support.
  const [asking, setAsking] = useState(false);
  const [forWhom, setForWhom] = useState<"self" | "other">("self");
  const [who, setWho] = useState("");
  const [why, setWhy] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [summary, setSummary] = useState("");
  const [details, setDetails] = useState("");
  const [needs, setNeeds] = useState("");
  const [urgency, setUrgency] = useState<string>("routine");
  const [confidential, setConfidential] = useState<"no" | "yes">("no");

  function startAsk() {
    setForWhom("self");
    setWho("");
    setWhy("");
    setCategoryId(categories.data?.[0]?.id || "");
    setSummary("");
    setDetails("");
    setNeeds("");
    setUrgency("routine");
    setConfidential("no");
    setFormError(null);
    setAsking(true);
  }

  async function ask() {
    const forSelf = forWhom === "self";
    const problem = supportRequestProblem(forSelf, who, why, summary, categoryId);
    if (problem) return setFormError(problem);
    setBusy(true);
    setFormError(null);
    try {
      const made = await call<{ id?: string }>("/welfare/cases/", {
        method: "POST",
        body: JSON.stringify({
          category_id: categoryId,
          summary: summary.trim(),
          details: details.trim(),
          immediate_needs: needs.trim(),
          urgency,
          confidential: confidential === "yes",
          beneficiary_type: forSelf ? "person" : "other",
          beneficiary_description: forSelf ? undefined : who.trim(),
          reporting_basis: forSelf ? undefined : why.trim(),
        }),
      });
      setAsking(false);
      toast("Sent. The welfare team will be in touch.");
      void cases.reload();
      if (made?.id) router.push({ pathname: "/case/[id]", params: { id: made.id } });
    } catch (err) {
      setFormError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  // Emergency contacts.
  const [addingContact, setAddingContact] = useState(false);
  const [cName, setCName] = useState("");
  const [cRel, setCRel] = useState("");
  const [cPhone, setCPhone] = useState("");
  const [cEmail, setCEmail] = useState("");
  const [cPurpose, setCPurpose] = useState<string>("primary");
  const [cTell, setCTell] = useState<"yes" | "no">("yes");
  const [cConsent, setCConsent] = useState<"yes" | "no">("no");
  const [contactMenu, setContactMenu] = useState<EmergencyContact | null>(null);
  // Removing one asks first.
  const [confirmRemove, setConfirmRemove] = useState<EmergencyContact | null>(null);

  async function addContact() {
    const problem = contactProblem(cName, cPhone, cEmail, "");
    if (problem) return setFormError(problem);
    setBusy(true);
    setFormError(null);
    try {
      await call("/welfare/emergency-contacts/", {
        method: "POST",
        body: JSON.stringify({ name: cName.trim(), username: "", relationship: cRel.trim(), phone: cPhone.trim(), email: cEmail.trim(), purpose: cPurpose, may_receive_information: cTell === "yes", may_make_decisions: false, consent_given: cConsent === "yes" }),
      });
      setAddingContact(false);
      toast("Emergency contact added");
      void contacts.reload();
    } catch (err) {
      setFormError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const rows = incidents.data?.incidents || [];
  const active = rows.filter((r) => OPEN.includes(r.status));
  const past = rows.filter((r) => !OPEN.includes(r.status));
  const incidentRow = (r: IncidentRow) => (
    <Row
      key={r.id}
      icon={Siren}
      title={`${labelFor(r.kind)} · ${r.reference}`}
      meta={[formatDateTime(r.created_at), r.affected.length ? r.affected.map((p) => p.name).join(", ") : null, r.acknowledged_by ? `Acknowledged by ${nameOf(r.acknowledged_by)}` : "Not yet acknowledged"].filter(Boolean).join(" · ")}
      metaDanger={r.escalated && !r.acknowledged_by}
      status={{ label: `${labelFor(r.priority)} · ${labelFor(r.status)}`, tone: OPEN.includes(r.status) ? priorityTone(r.priority) : statusTone(r.status) }}
      onPress={() => router.push({ pathname: "/incident/[id]", params: { id: r.id } })}
    />
  );

  const startContact = () => { setCName(""); setCRel(""); setCPhone(""); setCEmail(""); setCPurpose("primary"); setCTell("yes"); setCConsent("no"); setFormError(null); setAddingContact(true); };

  return (
    <Screen
      back
      title="Welfare"
      onRefresh={() => {
        void incidents.refresh();
        void cases.reload();
        void contacts.reload();
      }}
      refreshing={incidents.refreshing}
      footer={
        <AreaBar
          value={page}
          onChange={setPage}
          pages={[
            { id: "emergencies", label: "Emergencies", icon: Siren, badge: active.length || undefined },
            { id: "support", label: "Support", icon: HandHeart },
            { id: "contacts", label: "Contacts", icon: Phone },
          ]}
          action={{ label: "Emergency", icon: Siren, onPress: startReport, danger: true }}
        />
      }
    >
      <Meta style={{ marginTop: 2 }}>Cases are private, even from family leaders.</Meta>
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}

      {page === "emergencies" ? (
      <>
      {/* The emergency button comes first and stands apart. */}
      <View style={{ marginTop: 16, borderRadius: 18, borderWidth: 1, borderColor: active.length ? colors.danger : `${colors.danger}88`, backgroundColor: colors.surface, padding: 16, gap: 10 }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
          <Siren size={22} color={colors.danger} />
          <Text style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 16 }}>{active.length ? `${active.length} emergency open` : "In an emergency"}</Text>
        </View>
        <Body tone="secondary" style={{ fontSize: 14 }}>{incidents.data?.notice || "Call emergency services first if anyone is in danger. Then tell the family here."}</Body>
        <Tap
          accessibilityRole="button"
          accessibilityLabel="Report an emergency"
          onPress={startReport}
          style={{ minHeight: 52, borderRadius: 26, backgroundColor: colors.danger, alignItems: "center", justifyContent: "center" }}
        >
          <Text style={{ color: colors.surface, fontFamily: FONT.bold, fontSize: 15 }}>Report an emergency</Text>
        </Tap>
      </View>

      <SectionHead title="Emergencies" aside={rows.length || undefined} />
      {incidents.loading ? <Skeleton rows={2} /> : incidents.error ? <ErrorNote message={incidents.error} onRetry={incidents.refresh} /> : rows.length ? (
        <LocalPages rows={[...active, ...past]}>{(list) => <Rows>{list.map(incidentRow)}</Rows>}</LocalPages>
      ) : (
        <Empty icon={Siren}>{incidents.data?.can_respond ? "No emergencies reported." : "No emergencies involving you."}</Empty>
      )}
      </>
      ) : page === "support" ? (
      <>
      <SectionHead title="Support cases" aside={(cases.data || []).length || undefined} action={{ label: "Ask for support", onPress: startAsk }} />
      {cases.loading ? <Skeleton rows={2} /> : cases.error ? <ErrorNote message={cases.error} onRetry={cases.refresh} /> : (cases.data || []).length ? (
        <LocalPages rows={cases.data || []}>{(list) => (
        <Rows>
          {list.map((c) => (
            <Row
              key={c.id}
              icon={HandHeart}
              title={c.summary || `${c.category} · ${c.reference}`}
              meta={[c.reference, c.category, labelFor(c.urgency), c.confidential ? "Confidential" : null].filter(Boolean).join(" · ")}
              status={{ label: labelFor(c.status), tone: statusTone(c.status) }}
              onPress={() => router.push({ pathname: "/case/[id]", params: { id: c.id } })}
            />
          ))}
        </Rows>
        )}</LocalPages>
      ) : (
        <Empty icon={LifeBuoy}>No support cases you can see. Tap "Ask for support" if you or someone needs help.</Empty>
      )}
      </>
      ) : (
      <>
      <SectionHead title="Your emergency contacts" aside={(contacts.data || []).length || undefined} action={{ label: "Add", onPress: startContact }} />
      {(contacts.data || []).length ? (
        <LocalPages rows={contacts.data || []}>{(list) => (
        <Rows>
          {list.map((c) => (
            <Row
              key={c.id}
              icon={Phone}
              title={c.name}
              meta={[labelFor(c.purpose), c.relationship || null, c.phone || null, c.email || null, c.may_receive_information ? "Told in an emergency" : null].filter(Boolean).join(" · ")}
              onPress={() => setContactMenu(c)}
            />
          ))}
        </Rows>
        )}</LocalPages>
      ) : (
        <Empty icon={UserPlus}>No emergency contacts yet.</Empty>
      )}
      <Meta style={{ marginTop: 8 }}>Only you see these, and responders while you're in an emergency.</Meta>
      </>
      )}

      <Sheet open={reporting} title="Report an emergency" onClose={() => !busy && setReporting(false)}>
        <Meta style={{ marginBottom: 12 }}>Call emergency services first if anyone is in danger. Give what you know; you can add details later.</Meta>
        <Meta style={{ marginBottom: 2 }}>What happened</Meta>
        <Chips label="What happened" value={kind} onChange={setKind} options={KINDS.map((k) => ({ id: k, label: labelFor(k) }))} />
        <Meta style={{ marginTop: 12, marginBottom: 2 }}>How urgent</Meta>
        <Chips label="How urgent" value={priority} onChange={setPriority} options={PRIORITIES.map((k) => ({ id: k, label: labelFor(k) }))} />
        <View style={{ height: 12 }} />
        <Meta style={{ marginBottom: 6 }}>Is someone in immediate danger?</Meta>
        <Segmented label="Immediate danger" value={danger} onChange={setDanger} options={[{ id: "no", label: "No" }, { id: "yes", label: "Yes" }]} />
        <View style={{ height: 14 }} />
        <TextField label="Where" value={where} onChangeText={setWhere} />
        <TextField label="What's going on" value={what} onChangeText={setWhat} multiline style={{ minHeight: 80, textAlignVertical: "top" }} />
        <TextField label="What's been done" value={done} onChangeText={setDone} placeholder="For example, called 112 at 14:05" />
        <TextField label="Help needed" value={help} onChangeText={setHelp} error={formError} />
        <TourTarget id="sheet.end"><Pressable
          accessibilityRole="button"
          onPress={() => void report()}
          disabled={busy}
          style={({ pressed }) => ({ minHeight: 52, borderRadius: 10, backgroundColor: colors.danger, alignItems: "center", justifyContent: "center", opacity: pressed || busy ? 0.85 : 1 })}
        >
          <Text style={{ color: colors.surface, fontFamily: FONT.bold, fontSize: 15 }}>{busy ? "Sending…" : "Send emergency alert"}</Text>
        </Pressable></TourTarget>
      </Sheet>

      <Sheet open={asking} title="Ask for support" onClose={() => !busy && setAsking(false)}>
        <Meta style={{ marginBottom: 12 }}>In an emergency, report it instead. Only the case team sees the details.</Meta>
        <Segmented label="Who is it for" value={forWhom} onChange={setForWhom} options={[{ id: "self", label: "Me" }, { id: "other", label: "Someone else" }]} />
        <View style={{ height: 14 }} />
        {forWhom === "other" ? (
          <>
            <TextField label="Who is the person?" value={who} onChangeText={setWho} />
            <TextField label="Why are you raising it for them?" value={why} onChangeText={setWhy} />
          </>
        ) : null}
        <Meta style={{ marginBottom: 2 }}>Kind of need</Meta>
        <Chips label="Kind of need" value={categoryId} onChange={setCategoryId} options={(categories.data || []).map((c) => ({ id: c.id, label: c.name }))} />
        <View style={{ height: 12 }} />
        <TextField label="Short summary" value={summary} onChangeText={setSummary} hint="Everyone on the case sees this." error={formError} />
        <TextField label="What is happening (optional)" value={details} onChangeText={setDetails} multiline style={{ minHeight: 80, textAlignVertical: "top" }} hint="Only the case team sees this." />
        <TextField label="Anything needed right now? (optional)" value={needs} onChangeText={setNeeds} />
        <Meta style={{ marginBottom: 2 }}>Urgency</Meta>
        <Chips label="Urgency" value={urgency} onChange={setUrgency} options={URGENCY.map((u) => ({ id: u, label: labelFor(u) }))} />
        <View style={{ height: 12 }} />
        <Meta style={{ marginBottom: 6 }}>Confidential: only the case owner and people they add can see it</Meta>
        <Segmented label="Confidential" value={confidential} onChange={setConfidential} options={[{ id: "no", label: "No" }, { id: "yes", label: "Yes" }]} />
        <View style={{ height: 16 }} />
        <PrimaryButton label="Send" onPress={() => void ask()} busy={busy} />
      </Sheet>

      <Sheet open={addingContact} title="Add an emergency contact" onClose={() => !busy && setAddingContact(false)}>
        <TextField label="Name" value={cName} onChangeText={setCName} autoCapitalize="words" error={formError} />
        <Meta style={{ marginBottom: 6 }}>Relationship (optional)</Meta>
        <Dropdown label="Relationship (optional)" value={cRel} onChange={setCRel} options={RELATIONS.map((c) => ({ id: c.value, label: c.label }))} />
        <View style={{ height: 16 }} />
        <TextField label="Phone" value={cPhone} onChangeText={setCPhone} keyboardType="phone-pad" />
        <TextField label="Email (optional)" value={cEmail} onChangeText={setCEmail} keyboardType="email-address" autoCapitalize="none" />
        <Meta style={{ marginBottom: 2 }}>Purpose</Meta>
        <Chips label="Purpose" value={cPurpose} onChange={setCPurpose} options={PURPOSES.map((p) => ({ id: p, label: labelFor(p) }))} />
        <Meta style={{ marginTop: 12, marginBottom: 6 }}>Tell them in an emergency?</Meta>
        <Segmented label="Tell them in an emergency" value={cTell} onChange={setCTell} options={[{ id: "yes", label: "Yes" }, { id: "no", label: "No" }]} />
        <Meta style={{ marginTop: 12, marginBottom: 6 }}>Have they agreed to be listed?</Meta>
        <Segmented label="They agreed" value={cConsent} onChange={setCConsent} options={[{ id: "yes", label: "Yes" }, { id: "no", label: "Not yet" }]} />
        <View style={{ height: 16 }} />
        <PrimaryButton label="Add contact" onPress={() => void addContact()} busy={busy} />
      </Sheet>

      <ActionSheet
        open={Boolean(contactMenu)}
        title={contactMenu?.name || ""}
        onClose={() => setContactMenu(null)}
        actions={contactMenu ? [
          // Tap to call or message, on the page meant for emergencies.
          ...(contactMenu.phone ? [
            { label: `Call ${contactMenu.phone}`, onPress: () => void Linking.openURL(`tel:${contactMenu.phone.replace(/[^\d+]/g, "")}`) },
            { label: "Send a text message", onPress: () => void Linking.openURL(`sms:${contactMenu.phone.replace(/[^\d+]/g, "")}`) },
          ] : []),
          ...(contactMenu.email ? [{ label: `Email ${contactMenu.email}`, onPress: () => void Linking.openURL(`mailto:${contactMenu.email}`) }] : []),
          { label: "Remove this contact", destructive: true, onPress: () => setConfirmRemove(contactMenu) },
        ] : []}
      />
      <ActionSheet
        open={Boolean(confirmRemove)}
        title={confirmRemove ? `Remove ${confirmRemove.name} from your emergency contacts?` : ""}
        onClose={() => setConfirmRemove(null)}
        actions={confirmRemove ? [{
          label: "Remove",
          destructive: true,
          onPress: async () => {
            setError(null);
            try {
              await call(`/welfare/emergency-contacts/${confirmRemove.id}/`, { method: "DELETE" });
              toast("Removed");
              void contacts.reload();
            } catch (err) {
              setError(errorText(err));
            }
          },
        }] : []}
      />
    </Screen>
  );
}
