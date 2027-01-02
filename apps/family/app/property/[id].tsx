import { AskAboutThis } from "@/design/AskAboutThis";
import { useCallback, useEffect, useState } from "react";
import { Text, View } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { Ellipsis, FileText, Files, Hammer, HardHat, KeyRound, Layers, Receipt, Scale, Store, TriangleAlert, UsersRound, Wallet } from "lucide-react-native";
import { AreaMoney } from "@/design/AreaMoney";
import { AreaBar, useAreaPage, type AreaPage } from "@/design/AreaBar";
import { LocalPages } from "@/design/PagedList";
import { ActionSheet, Body, Card, Chips, Empty, ErrorNote, Facts, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, SectionHead, Sheet, Skeleton, StatusDot, TextField, Title, useToast, type SheetAction } from "@/design/ui";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { FormSheet, type FormField } from "@/design/forms";
import { RecordDocuments } from "@/design/RecordDocuments";
import { errorText, loadError } from "@/lib/api";
import { formatDate, formatMoney, formatPercent, labelFor, priorityLabel, statusTone, toDateParam } from "@/lib/format";
import { canDo, canRecordPayment, ownershipWords, INTERESTS, moneyProblem, paymentSteps, PRIORITIES, PROBLEMS, PROPERTY_TYPES, reviewDecisions, shareProblem, workSteps, type Property } from "@/lib/property";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";
import { useRecordNav } from "@/lib/navigation";
import { RecordTop, Step } from "@/design/Trail";
import { EyeButton, useHiddenAmounts } from "@/design/HiddenAmounts";
import { useRefocus } from "@/lib/useRefocus";
import { dateProblem } from "@/lib/households";
import { allowedReview, claimLabel, foldPages, moneyInReach, openPage, placeActionIds, placeCan } from "@/lib/place";
import { MovedOutSheet, PlaceMore } from "@/design/PlaceActions";
import { MorePage, PlaceHeader, PlaceRequestPanel } from "@/design/PlaceParts";
import { BuildingWork } from "@/design/BuildingWork";
import { Operators } from "@/design/Operators";
import { PropertyAccess } from "@/design/PropertyAccess";
import { PropertyItems } from "@/design/PropertyItems";
import { PropertyParts } from "@/design/PropertyParts";

type Section = "more" | "operators" | "building" | "access" | "about" | "maintenance" | "tenancies" | "ownership" | "parts" | "documents" | "money";
type Form = { title: string; intro?: string; fields: FormField[]; submitLabel: string; run: (v: Record<string, string>) => Promise<void> };

/** One property: its record, upkeep and tenancies, with only the actions the server allows this person. */
export default function PropertyScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const nav = useRecordNav("Property", id);
  const { call } = useSession();
  const toast = useToast();
  const { nameOf } = useMemberNames();
  const eye = useHiddenAmounts();
  const [p, setP] = useState<Property | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [section, setSection] = useAreaPage<Section>("property", ["more", "about", "maintenance", "tenancies", "ownership", "parts", "documents", "money", "access", "building", "operators"]);
  const [form, setForm] = useState<Form | null>(null);
  const [menu, setMenu] = useState<{ title: string; actions: SheetAction[] } | null>(null);
  const [reporting, setReporting] = useState(false);
  const [claiming, setClaiming] = useState(false);
  const [where, setWhere] = useState<{ id: string; name: string } | null>(null);
  const [sub, setSub] = useState<Section | null>(null);
  const [movedOut, setMovedOut] = useState(false);

  const load = useCallback(async () => {
    try {
      setP(await call<Property>(`/properties/${id}/`));
      setError(null);
    } catch (err) {
      setError(loadError(err, "Could not load the property"));
    }
  }, [call, id]);
  useEffect(() => {
    void load();
  }, [load]);
  // A decision made in the console shows when you come back.
  useRefocus(() => void load());

  /** Write, then show the record the server sends back (or reload it). */
  const send = useCallback(
    async (path: string, body: object, done: string) => {
      const out = await call<Property | null>(`/properties/${id}/${path}`, { method: "POST", body: JSON.stringify(body) });
      if (out && typeof out === "object" && "public_id" in out) setP(out);
      else await load();
      toast(done);
    },
    [call, id, load, toast],
  );

  if (!p) return <Screen back pin={nav} title=" ">{error ? <ErrorNote message={error} onRetry={() => void load()} /> : <Skeleton rows={4} />}</Screen>;

  const approved = p.review_status === "approved";
  const manager = canDo(p, "maintenance");
  // Buildings, floors and rooms: near the front once there are any, else out of the way under More.
  const partsPage: AreaPage<Section>[] = approved && (p.components?.length || p.my_access.includes("edit")) ? [{ id: "parts", label: "Parts", icon: Layers }] : [];
  const partsFirst = Boolean(p.components?.length) || p.property_type === "hotel";
  // The area's pages.
  const sections: AreaPage<Section>[] = [
    { id: "about", label: "Record", icon: FileText },
    ...(partsFirst ? partsPage : []),
    { id: "maintenance", label: "Upkeep", icon: Hammer },
    ...(p.tenancies ? [{ id: "tenancies" as const, label: "Tenancies", icon: KeyRound }] : []),
    ...(p.interests ? [{ id: "ownership" as const, label: "Ownership", icon: Scale }] : []),
    // Titles, plans, permits and the rest: for people
    // who may see more than the basic details, as the server decides.
    // Its money in Finance: the server shows nothing to people who couldn't know about it.
    ...(["view", "finance", "owner"].some((a) => p.my_access.includes(a)) ? [{ id: "money" as const, label: "Money", icon: Wallet }] : []),
    ...(p.my_access.includes("view") || p.my_access.includes("documents") ? [{ id: "documents" as const, label: "Documents", icon: Files }] : []),
    ...(partsFirst ? [] : partsPage),
    ...(approved && p.my_access.includes("view") ? [{ id: "building" as const, label: "Building work", icon: HardHat }] : []),
    ...(approved && (p.my_access.includes("owner") || p.my_access.includes("parts")) ? [{ id: "operators" as const, label: "Run by a business", icon: Store }] : []),
    ...(p.grants && approved ? [{ id: "access" as const, label: "Access", icon: UsersRound }] : []),
  ];
  // Four pages at most in the bar; what doesn't fit, and what is not needed every day, is under More.
  const MORE: AreaPage<Section> = { id: "more", label: "More", icon: Ellipsis };
  const actionIds = placeActionIds(p, { edit: true, movedOut: true });
  const { bar, rest } = foldPages(moneyInReach(sections), MORE, 4, actionIds.length > 0);
  const { tab: onBar = "about", page: current = "about" } = openPage<Section>(section, sub, bar, rest);
  const decisions = allowedReview(reviewDecisions(p), p.request);
  const mayClaim = p.can ? placeCan(p, "claim") : p.my_access.includes("view");
  const resubmit = p.can_resubmit ?? (p.review_status === "needs_information" && p.my_access.includes("view") && !p.my_access.includes("review"));
  const review = (decision: "approve" | "needs_information" | "reject") => decision === "approve"
    ? void send("actions/review/", { decision }, "Registration approved.")
    : setForm({
      title: decision === "reject" ? "Reject the registration" : "Ask for more information",
      submitLabel: decision === "reject" ? "Reject" : "Ask",
      fields: [{ name: "note", label: decision === "reject" ? "Why?" : "What's needed?", required: true, multiline: true }],
      run: (v) => send("actions/review/", { decision, note: v.note }, decision === "reject" ? "Rejected." : "Asked for more information."),
    });
  const cur = p.currency || "";
  const hide = eye.mask;

  function edit() {
    setForm({
      title: "Edit the property",
      submitLabel: "Save",
      fields: [
        { name: "name", label: "Property name", required: true, initial: p!.name },
        { name: "property_type", label: "Type", required: true, initial: p!.property_type, options: PROPERTY_TYPES.map((t) => ({ id: t, label: t === "hotel" ? "Hotel or guest house" : labelFor(t) })) },
        { name: "address_line", label: "Address", initial: p!.address_line || "" },
        { name: "city", label: "Town or city", initial: p!.city || "" },
        { name: "description", label: "Description", multiline: true, initial: p!.description || "" },
      ],
      run: async (v) => {
        const out = await call<Property | null>(`/properties/${id}/`, { method: "PATCH", body: JSON.stringify({ name: v.name, property_type: v.property_type, address_line: v.address_line, city: v.city, description: v.description }) });
        if (out && typeof out === "object" && "public_id" in out) setP(out);
        else await load();
        toast("Saved.");
      },
    });
  }

  function workMenu(r: NonNullable<Property["maintenance"]>[number]) {
    const steps = workSteps(r, manager);
    if (!steps.length) return undefined;
    const actions: SheetAction[] = steps.map((s) =>
      s === "approve"
        ? { label: "Approve the work", onPress: () => setForm({ title: "Approve the work?", intro: p!.i_own_it_alone ? "It is your own property, so no one else needs to agree." : undefined, submitLabel: "Approve", fields: [], run: () => send(`maintenance/${r.id}/approve/`, {}, "Approved.") }) }
        : s === "reject"
          ? { label: "Reject the work", onPress: () => setForm({ title: "Reject the work", submitLabel: "Reject", fields: [{ name: "note", label: "Why?", required: true, multiline: true }], run: (v) => send(`maintenance/${r.id}/reject/`, { note: v.note }, "Rejected.") }) }
          : s === "verify"
            ? { label: "Check the work and close it", onPress: () => setForm({ title: "Close the work?", intro: p!.i_own_it_alone ? "It is your own property, so no one else needs to check it." : "You are saying the work was done properly.", submitLabel: "Close it", fields: [{ name: "note", label: "Note", hint: "Optional.", multiline: true }], run: (v) => send(`maintenance/${r.id}/verify/`, { note: v.note }, "Checked and closed.") }) }
            : s === "not_fixed"
              ? { label: "It isn't fixed", onPress: () => setForm({ title: "It isn't fixed", submitLabel: "Send", fields: [{ name: "note", label: "What is still wrong?", required: true, multiline: true }], run: (v) => send(`maintenance/${r.id}/not_fixed/`, { note: v.note }, "Sent back for more work.") }) }
              : s === "plan"
        ? {
            label: "Price and send for approval",
            onPress: () =>
              setForm({
                title: "Price the work",
                intro: p!.maintenance_limit ? `Managers approve up to ${formatMoney(p!.maintenance_limit, cur)}; above that needs the owner's authority.` : undefined,
                submitLabel: "Send for approval",
                fields: [
                  { name: "cost", label: `Estimated cost${cur ? ` (${cur})` : ""}`, required: true, money: true, check: (v) => moneyProblem(v) },
                  { name: "contractor", label: "Contractor", hint: "Optional." },
                ],
                run: (v) => send(`maintenance/${r.id}/plan/`, { estimated_cost: v.cost, contractor_name: v.contractor }, "Sent for approval."),
              }),
          }
        : s === "start"
          ? { label: "Mark started", onPress: () => setForm({ title: "Mark the work started?", submitLabel: "Mark started", fields: [], run: () => send(`maintenance/${r.id}/start/`, {}, "Marked started.") }) }
          : {
              label: "Mark complete",
              onPress: () =>
                setForm({
                  title: "Mark the work complete",
                  intro: (p!.decides_alone ?? p!.i_own_it_alone) ? undefined : "Someone else verifies it afterwards.",
                  submitLabel: "Mark complete",
                  fields: [
                    { name: "note", label: "What was done?", required: true, multiline: true },
                    { name: "cost", label: `Actual cost${cur ? ` (${cur})` : ""}`, required: true, money: true, check: (v) => moneyProblem(v) },
                  ],
                  run: (v) => send(`maintenance/${r.id}/complete/`, { note: v.note, actual_cost: v.cost }, (p!.decides_alone ?? p!.i_own_it_alone) ? "Marked complete." : "Marked complete; someone else verifies it."),
                }),
            },
    );
    return () => setMenu({ title: r.description, actions });
  }

  return (
    <Screen name={p.name}
      back
      pin={nav}
      onRefresh={async () => {
        setRefreshing(true);
        await load();
        setRefreshing(false);
      }}
      refreshing={refreshing}
      footer={<AreaBar pages={bar} value={onBar} onChange={(id) => { setSub(null); setSection(id); }} action={approved ? { label: "Report", icon: TriangleAlert, onPress: () => setReporting(true) } : undefined} />}
    >
      <RecordTop>
      <Title size={25}>{p.name}</Title>
      <AskAboutThis area="properties" type="Property" id={String(p.id)} />
      <View style={{ flexDirection: "row", gap: 12, marginTop: 8, flexWrap: "wrap", alignItems: "center" }}>
        <StatusDot label={p.status_label || labelFor(p.status)} tone={statusTone(p.status)} />
        {!approved ? <StatusDot label={labelFor(p.review_status)} tone="warning" /> : null}
      </View>
      <Meta style={{ marginTop: 6 }}>{[labelFor(p.property_type), p.city || null, p.public_id].filter(Boolean).join(" · ")}</Meta>
      <PlaceHeader x={p} />
      {error ? (
        <View style={{ marginTop: 12 }}>
          <ErrorNote message={error} />
        </View>
      ) : null}
      {decisions.length ? (
        <Card style={{ padding: 16, marginTop: 16, gap: 10 }}>
          <Body>{p.review_status === "needs_information" ? "Waiting for the sender to add what you asked for." : "This registration is waiting for review."}</Body>
          {decisions.includes("approve") ? <PrimaryButton label="Approve registration" onPress={() => review("approve")} /> : null}
          {decisions.includes("needs_information") ? <SecondaryButton label="Ask for more information" onPress={() => review("needs_information")} /> : null}
          {decisions.includes("reject") ? <SecondaryButton danger label="Reject" onPress={() => review("reject")} /> : null}
        </Card>
      ) : null}
      <PlaceRequestPanel x={p} reload={load} />
      {resubmit ? (
        <View style={{ marginTop: 16 }}>
          <PrimaryButton
            label="Resubmit for review"
            onPress={() =>
              setForm({
                title: "Resubmit for review",
                intro: p.review_note ? `Asked for: ${p.review_note}` : undefined,
                submitLabel: "Resubmit",
                fields: [{ name: "note", label: "What did you add?", required: true, multiline: true }],
                run: (v) => send("actions/resubmit/", { note: v.note }, "Resubmitted."),
              })
            }
          />
        </View>
      ) : null}
      </RecordTop>

      {onBar === "more" && current !== "more" ? <Step level={1} label={rest.find((r) => r.id === current)?.label || ""} close={() => { setSub(null); setSection("more"); }} /> : null}
      {current === "more" ? (
        <MorePage rest={rest} onOpen={setSub}>
          {mayClaim ? <SecondaryButton label={claimLabel(p)} onPress={() => setClaiming(true)} /> : null}
          <PlaceMore x={p} thing="property" id={p.id} name={p.name} onEdit={edit} onMovedOut={() => setMovedOut(true)} reload={() => void load()} />
        </MorePage>
      ) : null}

      {current === "about" ? (
        <>
          <SectionHead title="The record" aside={p.maintenance_limit ? <EyeButton shown={eye.shown} onToggle={eye.toggle} /> : undefined} />
          {p.description ? <Body style={{ marginBottom: 12 }}>{p.description}</Body> : null}
          <Facts
            items={[
              ["Ownership", ownershipWords(p.ownership)],
              ["Owner", p.owner],
              ["Address", [p.address_line, p.city].filter(Boolean).join(", ") || null],
              ["Title reference", p.title_reference || null],
              ["Registered by", p.proposed_by ? nameOf(p.proposed_by) : null],
              ["Registration", `${labelFor(p.review_status)}${p.review_note ? ` (${p.review_note})` : ""}`],
              ["Maintenance limit", p.maintenance_limit ? hide(formatMoney(p.maintenance_limit, cur)) : null],
            ]}
          />
        </>
      ) : null}

      {current === "maintenance" ? (
        <>
          <SectionHead title="Maintenance" aside={p.maintenance?.some((r) => r.estimated_cost || r.approved_cost || r.actual_cost) ? <EyeButton shown={eye.shown} onToggle={eye.toggle} /> : p.maintenance?.length || undefined} action={approved ? { label: "Report a problem", onPress: () => setReporting(true) } : undefined} />
          {p.maintenance?.length ? (
            <LocalPages rows={p.maintenance}>{(rows) => (
            <Rows>
              {rows.map((r) => (
                <Row
                  key={r.id}
                  icon={Hammer}
                  title={r.description}
                  meta={[
                    r.component || null,
                    r.category_label || labelFor(r.category),
                    priorityLabel(r.priority),
                    r.estimated_cost ? `estimate ${hide(formatMoney(r.estimated_cost, r.currency || cur))}` : null,
                    r.approved_cost ? `approved ${hide(formatMoney(r.approved_cost, r.currency || cur))}` : null,
                    r.actual_cost ? `actual ${hide(formatMoney(r.actual_cost, r.currency || cur))}` : null,
                    r.contractor || null,
                  ].filter(Boolean).join(" · ")}
                  status={{ label: r.status_label || labelFor(r.status), tone: statusTone(r.status) }}
                  onPress={workMenu(r)}
                />
              ))}
            </Rows>
            )}</LocalPages>
          ) : (
            <Empty icon={Hammer}>No problems reported.</Empty>
          )}
        </>
      ) : null}

      {current === "tenancies" && p.tenancies ? (
        <>
          <SectionHead title="Tenancies" aside={p.tenancies.length ? <EyeButton shown={eye.shown} onToggle={eye.toggle} /> : undefined} />
          {p.tenancies.length ? (
            <LocalPages rows={p.tenancies}>{(rows) => rows.map((t) => (
              <Card key={t.id} style={{ marginBottom: 12 }}>
                <View style={{ padding: 16, gap: 6 }}>
                  <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                    <Body style={{ flex: 1, fontFamily: FONT.bold }}>{t.tenant_name}</Body>
                    <StatusDot label={labelFor(t.status)} tone={statusTone(t.status)} />
                  </View>
                  <Meta>{`${hide(formatMoney(t.rent_amount, t.currency))} ${labelFor(t.frequency).toLowerCase()} · from ${formatDate(t.starts_on)}${t.ends_on ? ` to ${formatDate(t.ends_on)}` : ""}`}</Meta>
                  <Statement t={t} />
                  {t.payments.length ? (
                    <View style={{ marginTop: 6, gap: 2 }}>
                      {t.payments.slice(-3).map((pay) => (
                        <View key={pay.id} style={{ gap: 6 }}>
                          <Meta>{`${formatDate(pay.paid_on)} · ${hide(formatMoney(pay.amount, t.currency))} · ${labelFor(pay.status)}${pay.reference ? ` · ${pay.reference}` : ""}`}</Meta>
                          {paymentSteps(pay).includes("accept") ? <SecondaryButton label="Accept this payment" onPress={() => void send(`payments/${pay.id}/verify/`, { accept: true }, "Payment accepted.")} /> : null}
                          {paymentSteps(pay).includes("reject") ? <SecondaryButton danger label="Reject this payment" onPress={() => setForm({ title: "Reject this payment", submitLabel: "Reject", fields: [{ name: "note", label: "Why?", required: true, multiline: true }], run: (v) => send(`payments/${pay.id}/verify/`, { accept: false, note: v.note }, "Payment rejected.") })} /> : null}
                        </View>
                      ))}
                    </View>
                  ) : null}
                  {canRecordPayment(t, p) ? (
                    <View style={{ marginTop: 8 }}>
                      <PrimaryButton
                        label="Record a payment"
                        onPress={() =>
                          setForm({
                            title: `Payment from ${t.tenant_name}`,
                            intro: (p.decides_alone ?? p.i_own_it_alone) ? "You can accept it yourself." : "Someone else verifies it before it counts as paid.",
                            submitLabel: "Record payment",
                            fields: [
                              { name: "amount", label: `Amount received (${t.currency})`, required: true, money: true, check: (v) => moneyProblem(v) },
                              { name: "reference", label: "Reference", hint: "Receipt or transaction number." },
                              // A payment received earlier can be dated.
                              { name: "paid_on", label: "Received on", initial: toDateParam(new Date()), required: true, date: true, check: dateProblem },
                            ],
                            run: (v) => send(`tenancies/${t.id}/payment/`, { amount: v.amount, reference: v.reference, paid_on: v.paid_on || toDateParam(new Date()) }, p.i_own_it_alone ? "Payment recorded." : "Payment recorded; someone else verifies it."),
                          })
                        }
                      />
                    </View>
                  ) : null}
                </View>
              </Card>
            ))}</LocalPages>
          ) : (
            <Empty icon={KeyRound}>No tenancies.</Empty>
          )}
        </>
      ) : null}

      {current === "ownership" && p.interests ? (
        <>
          <SectionHead title="Ownership and other interests" action={mayClaim ? { label: claimLabel(p), onPress: () => setClaiming(true) } : undefined} />
          {p.interests.length ? (
            <Rows>
              {p.interests.map((i) => (
                <Row
                  key={i.id}
                  icon={Scale}
                  title={i.holder_name}
                  meta={[i.interest_label, i.share_percentage ? formatPercent(i.share_percentage) : null, i.recorded_by ? `reported by ${nameOf(i.recorded_by)}` : null, i.verified_by ? `${i.verified_by}: ${i.verification_basis}` : null].filter(Boolean).join(" · ")}
                  status={{ label: labelFor(i.verification_status), tone: statusTone(i.verification_status) }}
                />
              ))}
            </Rows>
          ) : (
            <Empty icon={Scale}>No interests recorded.</Empty>
          )}
          <Meta style={{ marginTop: 8 }}>A claim needs independent verification before it counts.</Meta>
        </>
      ) : null}

      {current === "parts" ? <PropertyParts propertyId={p.id} name={p.name} all={p.components || []} onChanged={() => void load()}
        extra={(part) => (
          <>
            <PropertyItems key={part?.id || "all"} propertyId={p.id} part={part} all={p.components || []} currency={cur} />
            {part ? <View style={{ marginTop: 16 }}><SecondaryButton label="Report a problem here" onPress={() => { setWhere({ id: part.id, name: part.name }); setReporting(true); }} /></View> : null}
          </>
        )} /> : null}

      {current === "building" ? <BuildingWork propertyId={p.id} parts={p.components || []} /> : null}

      {current === "operators" ? <Operators propertyId={p.id} parts={p.components || []} /> : null}

      {current === "access" && p.grants ? <PropertyAccess grants={p.grants} parts={p.components || []} send={send} /> : null}

      {current === "money" ? <AreaMoney kind="property" id={p.id} name={p.name} isPrivate={p.ownership_choice === "private"} /> : null}

      {current === "documents" ? <RecordDocuments recordType="Property" recordId={p.id} /> : null}


      <FormSheet
        open={Boolean(form)}
        title={form?.title || ""}
        intro={form?.intro}
        fields={form?.fields || []}
        submitLabel={form?.submitLabel || ""}
        onSubmit={async (v) => {
          await form?.run(v);
        }}
        onClose={() => setForm(null)}
      />
      <ActionSheet open={Boolean(menu)} title={menu?.title || ""} actions={menu?.actions || []} onClose={() => setMenu(null)} />
      <MovedOutSheet open={movedOut} id={p.id} households={p.households} onClose={() => setMovedOut(false)} onDone={() => void load()} />
      <ProblemSheet open={reporting} where={where?.name} onClose={() => { setReporting(false); setWhere(null); }} onSend={(body) => send("maintenance/", { ...body, ...(where ? { component_id: where.id } : {}) }, "Reported.")} />
      <ClaimSheet title={claimLabel(p)} open={claiming} onClose={() => setClaiming(false)} onSend={(body) => send("interests/", body, "Claim recorded; it needs independent verification.")} />
    </Screen>
  );
}

/** What is owed and paid on a tenancy, from the server's statement. */
function Statement({ t }: { t: NonNullable<Property["tenancies"]>[number] }) {
  const eye = useHiddenAmounts();
  const { colors } = useTheme();
  const cells: [string, string, boolean?][] = [
    ["Due so far", t.statement.due_to_date],
    ["Paid (verified)", t.statement.paid_verified],
    ["Arrears", t.statement.arrears, Number(t.statement.arrears) > 0],
  ];
  if (t.statement.awaiting_verification !== "0.00") cells.push(["Awaiting verification", t.statement.awaiting_verification]);
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 16, marginTop: 6 }}>
      {cells.map(([label, value, warn]) => (
        <View key={label}>
          <Meta>{label}</Meta>
          <Text style={{ color: warn && eye.shown ? colors.danger : colors.text, fontFamily: FONT.bold, fontSize: 15 }}>{eye.mask(formatMoney(value, t.currency))}</Text>
        </View>
      ))}
    </View>
  );
}

function Label({ children }: { children: string }) {
  const { colors } = useTheme();
  return <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 13, marginBottom: 6 }}>{children}</Text>;
}

/** Report a maintenance problem (same payload as the console). */
function ProblemSheet({ open, where, onClose, onSend }: { open: boolean; where?: string; onClose: () => void; onSend: (body: object) => Promise<void> }) {
  const [category, setCategory] = useState<string>("plumbing");
  const [priority, setPriority] = useState<string>("normal");
  const [what, setWhat] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open) {
      setCategory("plumbing");
      setPriority("normal");
      setWhat("");
      setError(null);
    }
  }, [open]);
  return (
    <Sheet open={open} title={where ? `Report a problem in ${where}` : "Report a problem"} onClose={onClose}>
      <Label>Problem</Label>
      <Chips label="Problem" value={category} options={PROBLEMS.map((c) => ({ id: c, label: labelFor(c) }))} onChange={setCategory} />
      <View style={{ height: 16 }} />
      <Label>Priority</Label>
      <Chips label="Priority" value={priority} options={PRIORITIES.map((c) => ({ id: c, label: priorityLabel(c) }))} onChange={setPriority} />
      <View style={{ height: 16 }} />
      <TextField label="What's wrong" value={what} onChangeText={setWhat} multiline style={{ minHeight: 80, textAlignVertical: "top" }} error={error} />
      <PrimaryButton
        label="Report"
        busy={busy}
        onPress={async () => {
          if (!what.trim()) return setError("Say what's wrong.");
          setBusy(true);
          setError(null);
          try {
            await onSend({ category, description: what.trim(), priority });
            onClose();
          } catch (err) {
            setError(errorText(err));
          } finally {
            setBusy(false);
          }
        }}
      />
    </Sheet>
  );
}

/** Record an ownership claim or interest; it needs independent verification before it counts. */
function ClaimSheet({ title, open, onClose, onSend }: { title: string; open: boolean; onClose: () => void; onSend: (body: object) => Promise<void> }) {
  const [kind, setKind] = useState<string>("legal_ownership");
  const [holder, setHolder] = useState("");
  const [share, setShare] = useState("");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open) {
      setKind("legal_ownership");
      setHolder("");
      setShare("");
      setNotes("");
      setError(null);
    }
  }, [open]);
  return (
    <Sheet open={open} title={title} onClose={onClose}>
      <Body tone="secondary" style={{ marginBottom: 12 }}>It counts once it is confirmed.</Body>
      <Label>Interest</Label>
      <Chips label="Interest" value={kind} options={INTERESTS.map((c) => ({ id: c, label: labelFor(c) }))} onChange={setKind} />
      <View style={{ height: 16 }} />
      <TextField label="Holder" value={holder} onChangeText={setHolder} />
      <TextField label="Share (%)" hint="Optional." value={share} onChangeText={setShare} keyboardType="decimal-pad" />
      <TextField label="Notes or evidence" value={notes} onChangeText={setNotes} multiline style={{ minHeight: 72, textAlignVertical: "top" }} error={error} />
      <PrimaryButton
        label="Add it"
        busy={busy}
        onPress={async () => {
          if (!holder.trim()) return setError("Say who holds it.");
          const problem = shareProblem(share);
          if (problem) return setError(problem);
          setBusy(true);
          setError(null);
          try {
            await onSend({ interest_type: kind, holder_name: holder.trim(), share_percentage: share.trim(), notes: notes.trim() });
            onClose();
          } catch (err) {
            setError(errorText(err));
          } finally {
            setBusy(false);
          }
        }}
      />
    </Sheet>
  );
}
