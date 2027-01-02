import { useCallback, useEffect, useState } from "react";
import { RecordDocuments } from "@/design/RecordDocuments";
import { Files } from "lucide-react-native";
import { View } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { BadgeCheck, Building2, Ellipsis, FileSignature, Flag, Landmark, Scale, UserRound, Wallet } from "lucide-react-native";
import { AreaMoney } from "@/design/AreaMoney";
import { Operators } from "@/design/Operators";
import { AreaBar, useAreaPage, type AreaPage } from "@/design/AreaBar";
import { LocalPages } from "@/design/PagedList";
import { ActionSheet, Body, Card, Chips, Empty, ErrorNote, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, SectionHead, Skeleton, StatusDot, Title, useToast, type SheetAction } from "@/design/ui";
import { FormSheet, type FormField } from "@/design/forms";
import { errorText, loadError } from "@/lib/api";
import { formatDate, formatPercent, labelFor, statusTone } from "@/lib/format";
import { canAddMilestone, canFinishMilestone, contractActions, has, percentProblem, reviewDecisions, standingWords, type Business } from "@/lib/business";
import { dateProblem } from "@/lib/households";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";
import { useRecordNav } from "@/lib/navigation";
import { RecordTop, Step } from "@/design/Trail";
import { allowedReview, claimLabel, foldPages, moneyInReach, openPage, placeActionIds, placeCan } from "@/lib/place";
import { PlaceMore } from "@/design/PlaceActions";
import { MorePage, PlaceHeader, PlaceRequestPanel } from "@/design/PlaceParts";

type Section = "more" | "runs" | "people" | "ownership" | "governance" | "compliance" | "contracts" | "projects" | "documents" | "money";
type Form = { title: string; intro?: string; fields: FormField[]; submitLabel: string; destructive?: boolean; run: (v: Record<string, string>) => Promise<void> };

/** One business workspace, showing only the sections this person's role opens. */
export default function BusinessScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const nav = useRecordNav("Business", id);
  const { call } = useSession();
  const toast = useToast();
  const { nameOf } = useMemberNames();
  const [b, setB] = useState<Business | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [section, setSection] = useAreaPage<Section>("business", ["more", "projects", "contracts", "ownership", "people", "governance", "compliance", "documents", "money", "runs"]);
  const [form, setForm] = useState<Form | null>(null);
  const [menu, setMenu] = useState<{ title: string; actions: SheetAction[] } | null>(null);
  const [sub, setSub] = useState<Section | null>(null);

  const base = `/businesses/${id}`;
  const load = useCallback(async () => {
    try {
      setB(await call<Business>(`${base}/`));
      setError(null);
    } catch (err) {
      setError(loadError(err, "Could not load the business"));
    }
  }, [call, base]);
  useEffect(() => {
    void load();
  }, [load]);

  /** Write, then reload the workspace (the server answers some writes with only the changed record). */
  const send = useCallback(
    async (path: string, method: "POST" | "PATCH", body: object, done: string) => {
      await call(`${base}/${path}`, { method, body: JSON.stringify(body) });
      await load();
      toast(done);
    },
    [call, base, load, toast],
  );

  // A family verifier or administrator reviews a registration, so one made from the console has a
  // second person to approve it. The server refuses the registrant.
  const review = (decision: "approve" | "needs_information" | "reject") => decision === "approve"
    ? void send("actions/review/", "POST", { decision }, "Registration approved.").catch((err) => setError(errorText(err)))
    : setForm({
      title: decision === "reject" ? "Reject the registration" : "Ask for more information",
      submitLabel: decision === "reject" ? "Reject" : "Ask",
      fields: [{ name: "note", label: decision === "reject" ? "Why?" : "What's needed?", required: true, multiline: true }],
      run: (v) => send("actions/review/", "POST", { decision, note: v.note }, decision === "reject" ? "Rejected." : "Asked for more information."),
    });

  if (!b) return <Screen back pin={nav} title=" ">{error ? <ErrorNote message={error} onRetry={() => void load()} /> : <Skeleton rows={4} />}</Screen>;

  // The area's pages: licences and filings sit with the
  // contracts, appointments with the people.
  const sections: AreaPage<Section>[] = [
    ...(b.projects ? [{ id: "projects" as const, label: "Projects", icon: Flag }] : []),
    ...(b.contracts || b.licences ? [{ id: "contracts" as const, label: "Contracts", icon: FileSignature }] : []),
    ...(b.interests ? [{ id: "ownership" as const, label: "Ownership", icon: Scale }] : []),
    ...(b.members || b.appointments ? [{ id: "people" as const, label: "People", icon: UserRound }] : []),
    // Its money in Finance: only for people who manage it or work in its finance module.
    ...(b.my_access?.includes("manage") || b.my_access?.includes("read:finance") ? [{ id: "money" as const, label: "Money", icon: Wallet }] : []),
    // Registration, licences, contracts, accounts.
    ...(b.my_access?.includes("read:documents") ? [{ id: "documents" as const, label: "Documents", icon: Files }] : []),
    ...(b.my_access?.includes("manage") && b.review_status === "approved" ? [{ id: "runs" as const, label: "Places it runs", icon: Building2 }] : []),
  ];
  // Four pages at most in the bar; what doesn't fit, and what is not needed every day, is under More.
  const MORE: AreaPage<Section> = { id: "more", label: "More", icon: Ellipsis };
  const actionIds = placeActionIds(b, { edit: true });
  const { bar, rest } = foldPages(moneyInReach(sections), MORE, 4, actionIds.length > 0);
  const { tab: onBar, page: current } = openPage<Section>(section, sub, bar, rest);
  const decisions = allowedReview(reviewDecisions(b), b.request);
  const mayClaim = b.can ? placeCan(b, "claim") : Boolean(b.interests && has(b, "basic"));

  function edit() {
    setForm({
      title: "Edit the business",
      submitLabel: "Save",
      fields: [
        { name: "name", label: "Business name", required: true, initial: b!.name },
        { name: "industry", label: "Industry", initial: b!.industry || "" },
        { name: "description", label: "Description", multiline: true, initial: b!.description || "" },
      ],
      run: (v) => send("", "PATCH", { name: v.name, industry: v.industry, description: v.description }, "Saved."),
    });
  }

  function reportClaim() {
    setForm({
      title: claimLabel(b),
      intro: "It counts once it is confirmed.",
      submitLabel: "Report claim",
      fields: [
        { name: "holder", label: "Holder", required: true },
        { name: "share", label: "Economic share (%)", hint: "Optional.", keyboard: "decimal-pad", check: percentProblem },
        { name: "voting", label: "Voting share (%)", hint: "Optional.", keyboard: "decimal-pad", check: percentProblem },
      ],
      run: (v) => send("interests/", "POST", { holder_name: v.holder, share_percentage: v.share, voting_percentage: v.voting, kind: "shareholder" }, "Claim recorded; a verifier checks it."),
    });
  }

  return (
    <Screen name={b.name}
      back
      pin={nav}
      onRefresh={async () => {
        setRefreshing(true);
        await load();
        setRefreshing(false);
      }}
      refreshing={refreshing}
      footer={bar.length ? <AreaBar pages={bar} value={onBar || bar[0].id} onChange={(id) => { setSub(null); setSection(id); }} action={mayClaim ? { label: claimLabel(b), icon: Scale, onPress: reportClaim } : undefined} /> : undefined}
    >
      <RecordTop>
      <Title size={25}>{b.name}</Title>
      <View style={{ flexDirection: "row", gap: 12, marginTop: 8, flexWrap: "wrap", alignItems: "center" }}>
        <StatusDot label={b.status_label || labelFor(b.status)} tone={statusTone(b.status)} />
        {b.review_status !== "approved" ? <StatusDot label={labelFor(b.review_status)} tone="warning" /> : null}
      </View>
      <Meta style={{ marginTop: 6 }}>{[b.structure_label, b.industry || null, b.registration_number ? `Reg. ${b.registration_number}` : null, standingWords(b)].filter(Boolean).join(" · ")}</Meta>
      <PlaceHeader x={b} />
      {b.review_status !== "approved" ? (
        <Meta style={{ marginTop: 6 }}>
          {`Registration: ${labelFor(b.review_status)}${b.review_note ? ` (${b.review_note})` : ""}${b.proposed_by ? `, registered by ${nameOf(b.proposed_by)}` : ""}.`}
        </Meta>
      ) : null}
      {error ? (
        <View style={{ marginTop: 12 }}>
          <ErrorNote message={error} />
        </View>
      ) : null}
      {decisions.length ? (
        <Card style={{ padding: 16, marginTop: 16, gap: 10 }}>
          <Body>{b.review_status === "needs_information" ? "Waiting for the sender to add what you asked for." : "This registration is waiting for review."}</Body>
          {decisions.includes("approve") ? <PrimaryButton label="Approve registration" onPress={() => review("approve")} /> : null}
          {decisions.includes("needs_information") ? <SecondaryButton label="Ask for more information" onPress={() => review("needs_information")} /> : null}
          {decisions.includes("reject") ? <SecondaryButton danger label="Reject" onPress={() => review("reject")} /> : null}
        </Card>
      ) : null}
      <PlaceRequestPanel x={b} reload={load} />
      {b.can_resubmit ? (
        <View style={{ marginTop: 16 }}>
          <PrimaryButton
            label="Send it back for review"
            onPress={() =>
              setForm({
                title: "Send it back for review",
                intro: b.review_note ? `Asked for: ${b.review_note}` : undefined,
                submitLabel: "Send",
                fields: [{ name: "note", label: "What did you add?", required: true, multiline: true }],
                run: (v) => send("actions/resubmit/", "POST", { note: v.note }, "Sent back for review."),
              })
            }
          />
        </View>
      ) : null}
      </RecordTop>

      {!sections.length ? <View style={{ marginTop: 16 }}><Empty>Only people its owners add can open this workspace.</Empty></View> : null}

      {current === "more" ? (
        <MorePage rest={rest} onOpen={setSub}>
          <PlaceMore x={b} thing="business" id={b.id} name={b.name} onEdit={edit} reload={() => void load()} />
        </MorePage>
      ) : null}
      {onBar === "more" && current !== "more" ? <Step level={1} label={rest.find((r) => r.id === current)?.label || ""} close={() => { setSub(null); setSection("more"); }} /> : null}

      {current === "projects" && b.projects ? (
        <>
          <SectionHead title="Projects" aside={b.projects.length || undefined} />
          {b.projects.length ? (
            <LocalPages rows={b.projects}>{(rows) => rows.map((p) => (
              <Card key={p.id} style={{ marginBottom: 12 }}>
                <View style={{ padding: 16, paddingBottom: 8, gap: 4 }}>
                  <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                    <Body style={{ flex: 1, fontSize: 16 }}>{p.name}</Body>
                    <StatusDot label={labelFor(p.status)} tone={statusTone(p.status)} />
                  </View>
                  <Meta>{[p.lead ? `lead ${nameOf(p.lead)}` : null, p.members.length ? p.members.map(nameOf).join(", ") : null, p.ends_on ? `ends ${formatDate(p.ends_on)}` : null].filter(Boolean).join(" · ") || " "}</Meta>
                  {p.completion_note || p.cancel_reason ? <Meta>{p.completion_note || p.cancel_reason}</Meta> : null}
                </View>
                {p.milestones.map((m) => (
                  <Row
                    key={m.id}
                    icon={Flag}
                    strong={false}
                    title={m.name}
                    meta={m.due_on ? `due ${formatDate(m.due_on)}` : null}
                    status={{ label: labelFor(m.status), tone: m.status === "done" ? "success" : "neutral" }}
                    onPress={canFinishMilestone(m, b) ? () => setMenu({ title: m.name, actions: [{ label: "Mark done", onPress: () => setForm({
                      title: `Mark "${m.name}" done?`, submitLabel: "Mark done", fields: [],
                      run: () => send(`projects/${p.id}/milestones/${m.id}/`, "PATCH", { status: "done" }, "Milestone done."),
                    }) }] }) : undefined}
                  />
                ))}
                {!p.milestones.length ? <Meta style={{ paddingHorizontal: 16, paddingBottom: 12 }}>No milestones.</Meta> : null}
                {canAddMilestone(p, b) ? (
                  <Row
                    title="Add a milestone"
                    strong={false}
                    onPress={() =>
                      setForm({
                        title: `Add a milestone to ${p.name}`,
                        submitLabel: "Add milestone",
                        fields: [
                          { name: "name", label: "Milestone", required: true },
                          { name: "due", label: "Due", hint: "Optional.", date: true, check: dateProblem },
                        ],
                        run: (v) => send(`projects/${p.id}/milestones/`, "POST", { name: v.name, due_on: v.due }, "Milestone added."),
                      })
                    }
                  />
                ) : null}
              </Card>
            ))}</LocalPages>
          ) : (
            <Empty>No projects yet.</Empty>
          )}
        </>
      ) : null}

      {current === "contracts" && b.contracts ? (
        <>
          <SectionHead title="Contracts" aside={b.contracts.length || undefined} />
          {b.contracts.length ? (
            <LocalPages rows={b.contracts}>{(rows) => (
            <Rows>
              {rows.map((c) => {
                const acts = contractActions(c, b);
                return (
                  <Row
                    key={c.id}
                    icon={FileSignature}
                    title={c.title}
                    meta={[c.kind_label, c.party_name, c.value_reference || null, c.ends_on ? `ends ${formatDate(c.ends_on)}` : null, c.owner ? nameOf(c.owner) : null].filter(Boolean).join(" · ")}
                    status={{ label: labelFor(c.status), tone: statusTone(c.status) }}
                    onPress={
                      acts.length
                        ? () =>
                            setMenu({
                              title: c.title,
                              actions: [
                                { label: "End contract", onPress: () => setForm({
                                  // A one-way change; ask first.
                                  title: `End ${c.title}?`, intro: "It can't be reopened from the phone.", submitLabel: "End contract", fields: [],
                                  run: () => send(`contracts/${c.id}/`, "PATCH", { status: "ended" }, "Contract ended."),
                                }) },
                                ...(acts.includes("dispute")
                                  ? [{
                                      label: "Mark disputed",
                                      destructive: true,
                                      onPress: () =>
                                        setForm({
                                          title: `Dispute ${c.title}`,
                                          submitLabel: "Mark disputed",
                                          destructive: true,
                                          fields: [{ name: "note", label: "What is disputed?", required: true, multiline: true }],
                                          run: (v) => send(`contracts/${c.id}/`, "PATCH", { status: "disputed", note: v.note }, "Marked disputed."),
                                        }),
                                    }]
                                  : []),
                              ],
                            })
                        : undefined
                    }
                  />
                );
              })}
            </Rows>
            )}</LocalPages>
          ) : (
            <Empty icon={FileSignature}>No contracts recorded.</Empty>
          )}
          <Meta style={{ marginTop: 8 }}>{b.commercial_note || "A record, not a signed contract."}</Meta>
        </>
      ) : null}

      {current === "ownership" && b.interests ? (
        <>
          <SectionHead title="Ownership" action={mayClaim ? { label: claimLabel(b), onPress: reportClaim } : undefined} />
          {b.interests.length ? (
            <Rows>
              {b.interests.map((i) => (
                <Row
                  key={i.id}
                  icon={Scale}
                  title={i.holder}
                  meta={[
                    i.kind_label,
                    i.share_percentage ? `${formatPercent(i.share_percentage)} economic` : null,
                    i.voting_percentage ? `${formatPercent(i.voting_percentage)} voting` : null,
                    i.verified_by ? `${nameOf(i.verified_by)}: ${i.verification_basis}` : i.recorded_by ? `reported by ${nameOf(i.recorded_by)}` : null,
                    i.ended_on ? "ended" : null,
                  ].filter(Boolean).join(" · ")}
                  status={{ label: labelFor(i.verification_status), tone: statusTone(i.verification_status) }}
                />
              ))}
            </Rows>
          ) : (
            <Empty icon={Scale}>No interests recorded.</Empty>
          )}
          <Meta style={{ marginTop: 8 }}>A claim counts once a verifier checks it.</Meta>
        </>
      ) : null}

      {current === "documents" ? <RecordDocuments recordType="Business" recordId={b.id} /> : null}

      {current === "people" && b.members ? (
        <>
          <SectionHead title="Workspace people" aside={b.members.length || undefined} />
          <Rows>
            {b.members.map((m) => (
              <Row key={m.id} icon={UserRound} title={nameOf(m.username)} meta={[m.role_label, m.profession || null, m.expires_on ? `until ${formatDate(m.expires_on)}` : null].filter(Boolean).join(" · ")} />
            ))}
          </Rows>
        </>
      ) : null}

      {current === "people" && b.appointments ? (
        <>
          <SectionHead title="Appointments" />
          {b.appointments.length ? (
            <Rows>
              {b.appointments.map((a) => (
                <Row key={a.id} icon={Landmark} title={`${a.who}: ${a.role_label}`} meta={[`from ${formatDate(a.starts_on)}`, a.ends_on ? `to ${formatDate(a.ends_on)}` : null, a.authority || null].filter(Boolean).join(" · ")} />
              ))}
            </Rows>
          ) : (
            <Empty>No appointments recorded.</Empty>
          )}
        </>
      ) : null}

      {current === "contracts" && b.licences ? (
        <>
          <SectionHead title="Licences, permits and filings" />
          {b.licences.length ? (
            <Rows>
              {b.licences.map((l) => (
                <Row
                  key={l.id}
                  icon={BadgeCheck}
                  title={l.name}
                  meta={[labelFor(l.kind), l.authority || null, l.expires_on ? `expires ${formatDate(l.expires_on)}` : null, l.renewed ? "renewed" : null].filter(Boolean).join(" · ")}
                  status={l.state !== "ok" ? { label: labelFor(l.state), tone: "danger" } : { label: "In date", tone: "success" }}
                />
              ))}
            </Rows>
          ) : (
            <Empty>None recorded.</Empty>
          )}
        </>
      ) : null}

      <FormSheet
        open={Boolean(form)}
        title={form?.title || ""}
        intro={form?.intro}
        fields={form?.fields || []}
        submitLabel={form?.submitLabel || ""}
        destructive={form?.destructive}
        onSubmit={async (v) => {
          await form?.run(v);
        }}
        onClose={() => setForm(null)}
      />
      {current === "runs" ? <Operators businessId={b.id} /> : null}
      {current === "money" ? <AreaMoney kind="business" id={b.id} name={b.name} isPrivate={b.ownership_choice === "private"} /> : null}
      <ActionSheet open={Boolean(menu)} title={menu?.title || ""} actions={menu?.actions || []} onClose={() => setMenu(null)} />
    </Screen>
  );
}
