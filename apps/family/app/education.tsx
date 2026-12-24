import { useState } from "react";
import { View } from "react-native";
import { router } from "expo-router";
import { BookOpen, GraduationCap, Plus, ShieldCheck, Sparkles, Users } from "lucide-react-native";
import { AreaBar, useAreaPage } from "@/design/AreaBar";
import { LocalPages } from "@/design/PagedList";
import { ActionSheet, Body, Card, CheckRow, Chips, Empty, ErrorNote, LinkButton, Meta, PrimaryButton, Row, Rows, Screen, SectionHead, Sheet, Skeleton, useToast, type SheetAction } from "@/design/ui";
import { ChoiceSheet, type ChoiceField } from "@/design/ChoiceSheet";
import { PersonSheet } from "@/design/forms";
import { errorText } from "@/lib/api";
import { CURRENT_STATUSES, KINDS, SECTIONS, joined, mentoringActions, sectionLabel } from "@/lib/education";
import type { Family, Person, Profile, Records } from "@/lib/education";
import { formatDate, labelFor } from "@/lib/format";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

type Tab = "mine" | "records" | "shared" | "family";
type Form = { title: string; intro?: string; fields: ChoiceField[]; submitLabel: string; destructive?: boolean; run: (v: Record<string, string>) => Promise<void> };
type Menu = { title: string; actions: SheetAction[] };

// The area's pages.
const TABS = ["mine", "records", "shared", "family"] as const;

export default function EducationScreen() {
  const { call, session } = useSession();
  const toast = useToast();
  const { members } = useMemberNames();
  const profile = useApi<Profile>("/education/profiles/me/");
  const people = useApi<Person[]>("/education/people/");
  const family = useApi<Family>("/education/family/");
  const records = useApi<Records>(profile.data?.person_id ? `/education/records/${profile.data.person_id}/` : null);
  const reload = () => Promise.all([profile.reload(), people.reload(), family.reload(), records.reload()]);
  useRefocus(() => void reload());

  const [tab, setTab] = useAreaPage<Tab>("education", TABS);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState<Form | null>(null);
  const [menu, setMenu] = useState<Menu | null>(null);
  const [privacy, setPrivacy] = useState(false);
  const [statusMenu, setStatusMenu] = useState(false);
  const [shareTo, setShareTo] = useState<string | null>(null);
  const [shareSections, setShareSections] = useState<string[]>([]);
  const [shareBusy, setShareBusy] = useState(false);
  const [shareError, setShareError] = useState<string | null>(null);
  const [screenError, setScreenError] = useState<string | null>(null);

  const p = profile.data;
  const fam = family.data;
  const rec = records.data;

  async function act(action: string, body: object, done: string) {
    await call(`/education/actions/${action}/`, { method: "POST", body: JSON.stringify(body) });
    toast(done);
    await reload();
  }
  const tap = (action: string, body: object, done: string) =>
    void act(action, body, done).catch((err) => setScreenError(errorText(err)));

  async function changeStatus(status: string) {
    try {
      await call("/education/profiles/me/", { method: "PATCH", body: JSON.stringify({ current_status: status }) });
      toast("Updated.");
      await profile.reload();
    } catch (err) {
      setScreenError(errorText(err));
    }
  }

  async function toggleSection(section: string) {
    const next = new Set(p?.family_visible_sections || []);
    if (next.has(section)) next.delete(section);
    else next.add(section);
    try {
      await call("/education/profiles/me/", { method: "PATCH", body: JSON.stringify({ family_visible_sections: [...next] }) });
      await profile.reload();
    } catch (err) {
      setScreenError(errorText(err));
    }
  }

  async function saveShare() {
    if (!shareTo || shareTo === "pick") return;
    if (!shareSections.length) return setShareError("Choose at least one section.");
    setShareBusy(true);
    setShareError(null);
    try {
      await call("/education/profiles/me/shares/", { method: "POST", body: JSON.stringify({ username: shareTo, sections: shareSections }) });
      setShareTo(null);
      toast("Shared with them.");
      await profile.reload();
    } catch (err) {
      setShareError(errorText(err));
    } finally {
      setShareBusy(false);
    }
  }

  async function revokeShare(id: string) {
    try {
      await call(`/education/profiles/me/shares/${id}/`, { method: "DELETE" });
      await profile.reload();
    } catch (err) {
      setScreenError(errorText(err));
    }
  }

  const personOptions = (members.data || [])
    .filter((m) => m.username && m.username !== session?.username)
    .map((m) => ({ username: m.username as string, name: m.display_name }));

  function opportunityForm() {
    setForm({
      title: "Add a scholarship or opportunity",
      intro: "It is recorded as unchecked until someone verifies the details.",
      submitLabel: "Add opportunity",
      fields: [
        { name: "name", label: "Name", required: true },
        { name: "kind", label: "Type", kind: "choice", initial: "scholarship", options: (fam?.options.funding_kinds || ["scholarship", "grant", "bursary"]).map((k) => ({ id: k, label: labelFor(k) })) },
        { name: "sponsor", label: "Sponsor" },
        { name: "deadline", label: "Closes", date: true },
        { name: "source_url", label: "Official link" },
      ],
      run: (v) => act("opportunity", { name: v.name, kind: v.kind, sponsor: v.sponsor, deadline: v.deadline, source_url: v.source_url }, "Added; someone else will check it."),
    });
  }

  function mentorForm() {
    setForm({
      title: "Find a mentor",
      submitLabel: "Propose",
      fields: [
        { name: "username", label: "Mentor's username", hint: "Leave blank for someone without the family app." },
        { name: "name", label: "Mentor's name", hint: "Only for someone without the family app." },
        { name: "purpose", label: "What is the mentoring for?", required: true, multiline: true },
      ],
      run: (v) => {
        if (!v.username && !v.name) throw new Error("Give the mentor's username or name.");
        return act("mentorship", { mentor_username: v.username || undefined, mentor_name: v.name, purpose: v.purpose }, "Proposed; it starts once everyone agrees.");
      },
    });
  }

  function mentorshipMenu(m: NonNullable<Family["mentorships"]>[number]) {
    const can = mentoringActions(m);
    const actions: SheetAction[] = [];
    if (can.respond) {
      actions.push({ label: "Agree", onPress: () => tap("mentorship-respond", { id: m.id, response: "accept" }, "Agreed.") });
      actions.push({
        label: "Decline",
        destructive: true,
        onPress: () => setForm({
          title: "Decline the mentoring",
          submitLabel: "Decline",
          destructive: true,
          fields: [{ name: "note", label: "Note", hint: "Optional.", multiline: true }],
          run: (v) => act("mentorship-respond", { id: m.id, response: "decline", note: v.note }, "Declined."),
        }),
      });
    }
    if (can.note) {
      actions.push({
        label: "Add a note",
        onPress: () => setForm({
          title: "Add a mentoring note",
          submitLabel: "Save note",
          fields: [
            { name: "text", label: "Note", required: true, multiline: true },
            { name: "private", label: "Private", kind: "choice", initial: "no", options: [{ id: "no", label: "No" }, { id: "yes", label: "Yes" }] },
          ],
          run: (v) => act("mentorship-note", { id: m.id, text: v.text, private: v.private === "yes" }, "Note saved."),
        }),
      });
    }
    if (actions.length) setMenu({ title: m.purpose, actions });
  }

  function programmeMenu(id: string, title: string, isMember: boolean) {
    setMenu({
      title,
      actions: isMember
        ? [{ label: "Leave programme", destructive: true, onPress: () => tap("programme-act", { id, step: "leave" }, "You've left the programme.") }]
        : [{ label: "Join", onPress: () => tap("programme-act", { id, step: "join" }, "Joined.") }],
    });
  }

  return (
    <Screen
      back
      title="Education"
      lead="Schools, courses, qualifications and goals."
      onRefresh={() => void reload()}
      refreshing={profile.refreshing || people.refreshing || family.refreshing || records.refreshing}
      footer={
        <AreaBar
          value={tab}
          onChange={setTab}
          pages={[
            { id: "mine", label: "Mine", icon: GraduationCap },
            { id: "records", label: "Records", icon: BookOpen },
            { id: "shared", label: "Shared", icon: Users },
            { id: "family", label: "Family", icon: Sparkles },
          ]}
          action={{ label: "Add", icon: Plus, onPress: () => setAdding(true) }}
        />
      }
    >
      <Meta style={{ marginTop: 8 }}>Nobody sees your record unless you share it.</Meta>
      {screenError ? <ErrorNote message={screenError} onRetry={() => void reload()} /> : null}

      {tab === "mine" || tab === "records" ? (
        <>
          {profile.error ? <ErrorNote message={profile.error} onRetry={() => void profile.refresh()} /> : null}
          {profile.loading ? <Skeleton rows={3} /> : p ? (
            <>
            {tab === "mine" ? (
            <>
              <SectionHead title="My education" />
              <Rows>
                <Row icon={GraduationCap} title={p.current_status ? labelFor(p.current_status) : "My education"} meta={[p.name, `${p.enrolments.length} ${p.enrolments.length === 1 ? "school or programme" : "schools or programmes"}`].filter(Boolean).join(" · ")} onPress={() => setStatusMenu(true)} />
                <Row icon={BookOpen} title="Schools, courses and qualifications" meta="Enrolments, results, qualifications, goals and achievements" onPress={() => p.person_id && router.push({ pathname: "/education/[id]", params: { id: p.person_id } })} />
              </Rows>

              <SectionHead title="Who can see it" />
              <Rows>
                <Row icon={ShieldCheck} title="Share with the whole family" meta={`${(p.family_visible_sections || []).length} sections shared`} onPress={() => setPrivacy(true)} />
                <Row icon={Users} title="Share with one person" meta="Choose the sections they may see" onPress={() => { setShareSections([]); setShareError(null); setShareTo("pick"); }} />
              </Rows>
              {p.shares?.length ? (
                <Card style={{ marginTop: 12 }}>
                  {p.shares.map((s) => (
                    <View key={s.id} style={{ paddingHorizontal: 16, paddingVertical: 10 }}>
                      <Body>{s.username} · {s.sections.map(sectionLabel).join(", ")}</Body>
                      <LinkButton label="Remove access" danger onPress={() => void revokeShare(s.id)} />
                    </View>
                  ))}
                </Card>
              ) : null}
            </>
            ) : rec ? (
                <>
                  {/* Schools and programmes count too, as on the Mine tab. */}
                  <SectionHead title="My records" aside={p.enrolments.length + KINDS.reduce((n, k) => n + (rec[k.id]?.length || 0), 0)} />
                  <Rows>
                    {p.enrolments.length ? (
                      <Row icon={BookOpen} title="Schools and programmes" meta={`${p.enrolments.length} recorded`} strong={false}
                        onPress={() => p.person_id && router.push({ pathname: "/education/[id]", params: { id: p.person_id } })} />
                    ) : null}
                    {KINDS.map((k) => {
                      const count = rec[k.id]?.length || 0;
                      if (!count) return null;
                      return <Row key={k.id} icon={BookOpen} title={k.label} meta={`${count} recorded`} strong={false} onPress={() => p.person_id && router.push({ pathname: "/education/[id]", params: { id: p.person_id } })} />;
                    })}
                  </Rows>
                  {!p.enrolments.length && !KINDS.some((k) => rec[k.id]?.length) ? <Empty icon={BookOpen}>Nothing recorded yet. Open your record to add to it.</Empty> : null}
                </>
              ) : <Skeleton rows={2} />}
            </>
          ) : null}
        </>
      ) : null}

      {tab === "shared" ? (
        <>
          {people.error ? <ErrorNote message={people.error} onRetry={() => void people.refresh()} /> : null}
          {people.loading ? <Skeleton rows={2} /> : people.data?.length ? (
            <>
              <SectionHead title="Shared with me" aside={people.data.length} />
              <LocalPages keepScroll rows={people.data}>{(rows) => (
              <Rows>
                {rows.map((person) => (
                  <Row
                    key={person.person_id}
                    icon={Users}
                    title={person.name}
                    meta={person.full ? "Full record (you represent them)" : person.sections.map(sectionLabel).join(", ") || "Nothing shared"}
                    onPress={() => router.push({ pathname: "/education/[id]", params: { id: person.person_id } })}
                  />
                ))}
              </Rows>
              )}</LocalPages>
            </>
          ) : <Empty icon={Users}>Nobody has shared their education with you.</Empty>}
        </>
      ) : null}

      {tab === "family" ? (
        <>
          {family.error ? <ErrorNote message={family.error} onRetry={() => void family.refresh()} /> : null}
          {family.loading ? <Skeleton rows={3} /> : fam ? (
            <>
              <SectionHead title="Scholarships and funding" aside={fam.opportunities.length} action={{ label: "Add one", onPress: opportunityForm }} />
              {fam.opportunities.length ? (
                <LocalPages keepScroll rows={fam.opportunities}>{(rows) => (
                <Rows>
                  {rows.map((o) => (
                    <Row key={o.id} icon={GraduationCap} title={o.name} meta={[labelFor(o.kind), o.sponsor || null, o.deadline ? `closes ${formatDate(o.deadline)}` : null].filter(Boolean).join(" · ")} status={{ label: o.verification === "verified" ? "Checked" : "Not yet checked", tone: o.verification === "verified" ? "success" : "warning" }} />
                  ))}
                </Rows>
                )}</LocalPages>
              ) : <Empty icon={GraduationCap}>None recorded.</Empty>}

              <SectionHead title="Programmes" aside={fam.programmes.length} />
              {fam.programmes.length ? (
                <LocalPages keepScroll rows={fam.programmes}>{(rows) => (
                <Rows>
                  {rows.map((pr) => (
                    <Row
                      key={pr.id}
                      icon={BookOpen}
                      title={pr.title}
                      meta={[labelFor(pr.kind), `${pr.participant_count || 0} taking part`, joined(pr) ? "You're in" : null, ...(pr.sessions || []).map((s) => `${s.title}${s.on ? ` ${formatDate(s.on)}` : ""}`)].filter(Boolean).join(" · ")}
                      status={{ label: labelFor(pr.status), tone: "neutral" }}
                      onPress={() => programmeMenu(pr.id, pr.title, joined(pr))}
                    />
                  ))}
                </Rows>
                )}</LocalPages>
              ) : <Empty icon={BookOpen}>None yet.</Empty>}

              <SectionHead title="Mentoring" aside={fam.mentorships.length} action={{ label: "Find a mentor", onPress: mentorForm }} />
              {fam.mentorships.length ? (
                <LocalPages keepScroll rows={fam.mentorships}>{(rows) => (
                <Rows>
                  {rows.map((m) => (
                    <Row
                      key={m.id}
                      icon={Users}
                      title={`${m.mentor} mentoring ${m.mentee}`}
                      meta={[m.purpose, m.awaiting?.length ? `waiting for ${m.awaiting.join(", ")}` : null].filter(Boolean).join(" · ")}
                      status={{ label: labelFor(m.status), tone: "neutral" }}
                      onPress={() => mentorshipMenu(m)}
                    />
                  ))}
                </Rows>
                )}</LocalPages>
              ) : <Empty icon={Users}>None.</Empty>}
              {/* Support requests, for whoever was given the role to arrange them. */}
              {(fam.assistance || []).some((a) => a.can_coordinate) ? (
                <>
                  <SectionHead title="Support requests" aside={(fam.assistance || []).filter((a) => a.can_coordinate).length} />
                  <Rows>
                    {(fam.assistance || []).filter((a) => a.can_coordinate).map((a) => (
                      <Row
                        key={a.id}
                        icon={GraduationCap}
                        title={`${a.person}: ${a.description}`}
                        meta={[labelFor(a.category), a.finance_reference || a.arrangement || null].filter(Boolean).join(" · ")}
                        status={{ label: labelFor(a.status), tone: "neutral" }}
                        onPress={["arranged", "declined", "closed"].includes(a.status) ? undefined : () => setMenu({
                          title: a.description,
                          actions: [
                            {
                              label: "Mark arranged",
                              onPress: () => setForm({
                                title: "Mark the support arranged",
                                submitLabel: "Mark arranged",
                                fields: [{ name: "finance_reference", label: "How it's arranged", required: true }],
                                run: (v) => act("assistance-coordinate", { id: a.id, status: "arranged", finance_reference: v.finance_reference }, "Marked arranged."),
                              }),
                            },
                            {
                              label: "Decline",
                              destructive: true,
                              onPress: () => setForm({
                                title: "Decline the request",
                                submitLabel: "Decline",
                                destructive: true,
                                fields: [{ name: "arrangement", label: "Why not?", required: true, multiline: true }],
                                run: (v) => act("assistance-coordinate", { id: a.id, status: "declined", arrangement: v.arrangement }, "Declined."),
                              }),
                            },
                          ],
                        })}
                      />
                    ))}
                  </Rows>
                </>
              ) : null}
            </>
          ) : null}
        </>
      ) : null}

      <ActionSheet open={Boolean(menu)} title={menu?.title || ""} actions={menu?.actions || []} onClose={() => setMenu(null)} />
      <ActionSheet
        open={adding}
        title="Add"
        onClose={() => setAdding(false)}
        actions={[
          ...(p?.person_id ? [{ label: "A school, course or qualification", hint: "On your education record", onPress: () => router.push({ pathname: "/education/[id]", params: { id: p.person_id as string } }) }] : []),
          { label: "A scholarship or funding", hint: "For the whole family to see", onPress: opportunityForm },
          { label: "Find a mentor", onPress: mentorForm },
        ]}
      />
      <ActionSheet open={statusMenu} title="Right now I am" actions={CURRENT_STATUSES.map((s) => ({ label: labelFor(s), onPress: () => void changeStatus(s) }))} onClose={() => setStatusMenu(false)} />
      <ChoiceSheet open={Boolean(form)} title={form?.title || ""} intro={form?.intro} fields={form?.fields || []} submitLabel={form?.submitLabel || ""} destructive={form?.destructive} onSubmit={(v) => form?.run(v) ?? Promise.resolve()} onClose={() => setForm(null)} />

      <Sheet open={privacy} title="Share with the whole family" onClose={() => setPrivacy(false)}>
        <Body tone="secondary" style={{ marginBottom: 8 }}>Everything else stays with you and the people you share it with.</Body>
        {SECTIONS.map((s) => (
          <CheckRow key={s.id} label={s.label} checked={(p?.family_visible_sections || []).includes(s.id)} onToggle={() => void toggleSection(s.id)} />
        ))}
      </Sheet>

      <PersonSheet open={shareTo === "pick"} title="Share with one person" people={personOptions} onPick={(u) => { if (u) { setShareSections([]); setShareError(null); setShareTo(u); } else setShareTo(null); }} onClose={() => setShareTo((cur) => (cur === "pick" ? null : cur))} />
      <Sheet open={Boolean(shareTo) && shareTo !== "pick"} title={`Share with ${shareTo || ""}`} onClose={() => setShareTo(null)}>
        <Body tone="secondary" style={{ marginBottom: 8 }}>Choose the sections this person may see.</Body>
        {SECTIONS.map((s) => (
          <CheckRow key={s.id} label={s.label} checked={shareSections.includes(s.id)} onToggle={() => setShareSections((cur) => cur.includes(s.id) ? cur.filter((x) => x !== s.id) : [...cur, s.id])} />
        ))}
        {shareError ? <Body tone="danger" style={{ marginTop: 8 }}>{shareError}</Body> : null}
        <PrimaryButton label="Share" busy={shareBusy} onPress={() => void saveShare()} />
      </Sheet>
    </Screen>
  );
}
