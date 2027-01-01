import { useCallback, useEffect, useState } from "react";
import { DocumentsSheet } from "@/design/DocumentsSheet";
import { View } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { Award, BookOpen, Flag, GraduationCap, Scale } from "lucide-react-native";
import { ActionSheet, Body, Card, Chips, Empty, ErrorNote, Facts, Meta, Row, Rows, Screen, SectionHead, Skeleton, Title, useToast, type SheetAction } from "@/design/ui";
import { ChoiceSheet, type ChoiceField } from "@/design/ChoiceSheet";
import { errorText, loadError } from "@/lib/api";
import { KINDS, START_STATUSES, kindLabel, nextStatuses, recordMeta, scoreProblem, sectionLabel, statusNeeds, verificationTone, verificationWord } from "@/lib/education";
import type { EduRecord, Enrolment, Family, Institution, Kind, Profile, Records } from "@/lib/education";
import { dateProblem } from "@/lib/households";
import { formatDate, labelFor, toDateParam } from "@/lib/format";
import { useSession } from "@/lib/session";

type Section = "enrolments" | Kind;
type Form = { title: string; intro?: string; fields: ChoiceField[]; submitLabel: string; destructive?: boolean; run: (v: Record<string, string>) => Promise<void> };
type Menu = { title: string; actions: SheetAction[] };

const STATUS_OPTIONS: Partial<Record<Kind, string>> = {
  course: "course_status",
  qualification: "qualification_status",
  application: "application_status",
  funding_application: "funding_status",
  goal: "goal_status",
  project: "project_status",
};

export default function EducationPersonScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { call } = useSession();
  const toast = useToast();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [records, setRecords] = useState<Records | null>(null);
  const [family, setFamily] = useState<Family | null>(null);
  const [institutions, setInstitutions] = useState<Institution[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [section, setSection] = useState<Section>("enrolments");
  const [form, setForm] = useState<Form | null>(null);
  const [menu, setMenu] = useState<Menu | null>(null);
  const [docsOf, setDocsOf] = useState<Enrolment | null>(null);

  const load = useCallback(async () => {
    try {
      const [p, fam, inst] = await Promise.all([
        call<Profile>(`/education/profiles/${id}/`),
        call<Family>("/education/family/"),
        call<Institution[]>("/education/institutions/"),
      ]);
      const rec = await call<Records>(`/education/records/${p.person_id}/`);
      setProfile(p);
      setFamily(fam);
      setInstitutions(inst);
      setRecords(rec);
      setError(null);
    } catch (err) {
      setError(loadError(err, "Could not load the education record"));
    }
  }, [call, id]);
  useEffect(() => {
    void load();
  }, [load]);

  async function act(action: string, body: object, done: string) {
    await call(`/education/actions/${action}/`, { method: "POST", body: JSON.stringify(body) });
    toast(done);
    await load();
  }
  const tap = (action: string, body: object, done: string) =>
    void act(action, body, done).catch((err) => setError(errorText(err)));

  if (!profile || !records || !family) {
    return <Screen back title=" ">{error ? <ErrorNote message={error} onRetry={() => void load()} /> : <Skeleton rows={4} />}</Screen>;
  }

  const p = profile;
  const rec = records;
  const fam = family;
  const canEdit = rec.can_edit && p.can_edit;
  const sections: { id: Section; label: string }[] = [
    { id: "enrolments", label: "Schools" },
    // Someone who can add sees every kind, so the first course, goal or skill can be started here.
    ...KINDS.filter((k) => canEdit || rec[k.id]?.length).map((k) => ({ id: k.id as Section, label: k.label })),
  ];
  const current = sections.some((s) => s.id === section) ? section : sections[0].id;
  const statusChoices = (key?: string) => (key ? fam.options[key] || [] : []);
  const choice = (options: string[], initial?: string) => options.map((o) => ({ id: o, label: labelFor(o) }));

  function addEnrolment() {
    if (!institutions.length) {
      setError("There is no school or institution in the family yet. Adding one stays in the console.");
      return;
    }
    setForm({
      title: "Add a school or programme",
      intro: "Registering is self-reported until someone checks it.",
      submitLabel: "Add enrolment",
      fields: [
        { name: "institution", label: "School", kind: "choice", options: institutions.map((i) => ({ id: i.id, label: i.country ? `${i.name} (${i.country})` : i.name })) },
        { name: "programme_name", label: "Programme or course", required: true },
        { name: "status", label: "Status", kind: "choice", initial: "active", options: choice(START_STATUSES) },
        { name: "starts_on", label: "Starts", date: true, check: dateProblem },
        { name: "level", label: "Level", hint: "For example, Year 2." },
      ],
      run: async (v) => {
        await call(`/education/profiles/${p.person_id}/enrolments/`, {
          method: "POST",
          body: JSON.stringify({ institution_id: v.institution, programme_name: v.programme_name, status: v.status, starts_on: v.starts_on || undefined, level: v.level }),
        });
        toast("Enrolment added.");
        await load();
      },
    });
  }

  // Independent verification by someone given the role; never your own record.
  function verifyAction(e: Enrolment): SheetAction[] {
    if (!fam.can?.verify || canEdit || e.verification === "verified") return [];
    return [{
      label: "Verify this record",
      onPress: () => setForm({
        title: "Verify the record",
        submitLabel: "Verify",
        fields: [{ name: "note", label: "How did you check it?", hint: "For example, the original certificate or a letter from the school.", required: true, multiline: true }],
        run: async (v) => {
          await call(`/education/enrolments/${e.id}/verify/`, { method: "POST", body: JSON.stringify({ note: v.note }) });
          toast("Verified.");
          await load();
        },
      }),
    }];
  }

  function enrolmentMenu(e: Enrolment) {
    const next = canEdit ? nextStatuses(e.status) : [];
    // Results, report cards, certificates.
    const docs: SheetAction = { label: "Documents", hint: "Results, report cards, certificates", onPress: () => setDocsOf(e) };
    setMenu({
      title: e.programme_name,
      actions: [docs, ...verifyAction(e), ...next.map((s) => ({
        label: `Mark ${labelFor(s).toLowerCase()}`,
        destructive: statusNeeds(s) === "reason",
        onPress: () => {
          const need = statusNeeds(s);
          setForm({
            title: `Mark ${labelFor(s).toLowerCase()}`,
            submitLabel: "Save",
            destructive: need === "reason",
            fields: need === "reason"
              ? [{ name: "reason", label: "Reason", required: true, multiline: true }]
              : need === "date"
                ? [{ name: "on", label: "Date", initial: toDateParam(new Date()), required: true, date: true, check: dateProblem }]
                : [],
            run: async (v) => {
              await call(`/education/enrolments/${e.id}/status/`, { method: "POST", body: JSON.stringify({ status: s, ...(need === "reason" ? { reason: v.reason } : {}), ...(need === "date" ? { on: v.on } : {}) }) });
              toast("Updated.");
              await load();
            },
          });
        },
      }))],
    });
  }

  function recordFields(kind: Kind): ChoiceField[] {
    const o = fam.options;
    switch (kind) {
      case "course":
        return [
          { name: "title", label: "Course title", required: true },
          { name: "period", label: "Period", hint: "For example, 2025 Semester 1." },
          { name: "credits", label: "Credits", keyboard: "decimal-pad" },
          { name: "grading_system", label: "Grading system", kind: "choice", options: [{ id: "", label: "None" }, ...(fam.grading_systems || []).filter((g) => g.current).map((g) => ({ id: g.id, label: `${g.name} v${g.version}` }))] },
        ];
      case "qualification":
        return [
          { name: "kind", label: "Type", kind: "choice", options: choice(o.qualification_kinds || []) },
          { name: "title", label: "Qualification", required: true },
          { name: "awarding_body", label: "Awarding body" },
          { name: "status", label: "Status", kind: "choice", options: choice(o.qualification_status || []) },
          { name: "completed_on", label: "Completed on", date: true, check: dateProblem },
          { name: "expires_on", label: "Expires on", date: true, check: dateProblem },
        ];
      case "application":
        return [
          { name: "institution_name", label: "Institution", required: true },
          { name: "programme_name", label: "Programme" },
          { name: "status", label: "Status", kind: "choice", options: choice(o.application_status || []) },
          { name: "deadline", label: "Deadline", date: true, check: dateProblem },
        ];
      case "funding_application":
        return [
          { name: "opportunity_id", label: "Opportunity", kind: "choice", options: fam.opportunities.map((x) => ({ id: x.id, label: x.name })) },
          { name: "status", label: "Status", kind: "choice", options: choice(o.funding_status || []) },
        ];
      case "skill":
        return [
          { name: "name", label: "Skill", required: true },
          { name: "category", label: "Category", kind: "choice", options: choice(o.skill_categories || []) },
          { name: "level", label: "Level", kind: "choice", options: choice(o.skill_levels || []) },
          { name: "basis", label: "Assessed by", kind: "choice", options: choice((o.skill_basis || []).filter((b) => b !== "verified")) },
        ];
      case "goal":
        return [
          { name: "title", label: "Goal", required: true },
          { name: "category", label: "Category", kind: "choice", options: choice(o.goal_categories || []) },
          { name: "target_level", label: "Target level" },
          { name: "target_date", label: "Target date", date: true, check: dateProblem },
        ];
      case "project":
        return [
          { name: "title", label: "Project title", required: true },
          { name: "supervisor", label: "Supervisor" },
          { name: "area", label: "Research area" },
          { name: "status", label: "Status", kind: "choice", options: choice(o.project_status || []) },
        ];
      case "achievement":
        return [
          { name: "kind", label: "Type", kind: "choice", options: choice(o.achievement_kinds || []) },
          { name: "title", label: "Achievement", required: true },
          { name: "issuer", label: "Awarded by" },
          { name: "achieved_on", label: "Date", date: true, check: dateProblem },
          { name: "portfolio", label: "Show in my family portfolio", kind: "choice", initial: "no", options: [{ id: "yes", label: "Yes" }, { id: "no", label: "No" }] },
        ];
    }
  }

  function addRecord(kind: Kind) {
    setForm({
      title: `Add to ${kindLabel(kind).toLowerCase()}`,
      intro: "It starts as self-reported.",
      submitLabel: "Add",
      fields: recordFields(kind),
      run: (v) => {
        const data: Record<string, string> = {};
        for (const [key, value] of Object.entries(v)) if (key !== "portfolio" && key !== "grading_system" && value) data[key] = value;
        if (kind === "achievement") data.portfolios = v.portfolio === "yes" ? "family" : "";
        if (kind === "course") {
          data.status = "in_progress";
          if (v.grading_system) data.grading_system_id = v.grading_system;
        }
        return act("record", { person_id: p.person_id, kind, data }, "Recorded; it stays self-reported until checked.");
      },
    });
  }

  function resultForm(course: EduRecord) {
    setForm({
      title: "Add a result",
      submitLabel: "Add result",
      fields: [
        { name: "title", label: "Assessment", required: true, hint: "For example, Final exam." },
        { name: "score", label: "Score", required: true, keyboard: "decimal-pad", check: scoreProblem },
        { name: "max_score", label: "Out of", initial: "100", required: true, keyboard: "decimal-pad", check: scoreProblem },
        { name: "weight", label: "Weight (%)", hint: "Optional.", keyboard: "decimal-pad", check: scoreProblem },
      ],
      run: (v) => act("result", { course_id: course.id, kind: "exam", title: v.title, score: v.score, max_score: v.max_score, weight: v.weight || null }, "Result added."),
    });
  }

  function statusForm(kind: Kind, r: EduRecord) {
    const optionsKey = STATUS_OPTIONS[kind];
    if (!optionsKey) return;
    setForm({
      title: "Change the status",
      submitLabel: "Save",
      fields: [
        { name: "status", label: "Status", kind: "choice", initial: r.status || "", options: choice(statusChoices(optionsKey)) },
        ...(kind === "qualification" ? [{ name: "completed_on", label: "Completed on", date: true, check: dateProblem } as ChoiceField] : []),
      ],
      run: (v) => {
        const data: Record<string, string> = { status: v.status };
        if (kind === "qualification" && v.completed_on) data.completed_on = v.completed_on;
        return act("record-update", { kind, id: r.id, data }, "Status updated.");
      },
    });
  }

  function milestoneForm(kind: Kind, r: EduRecord) {
    setForm({
      title: "Add a milestone",
      submitLabel: "Add milestone",
      fields: [
        { name: "title", label: "Milestone", required: true },
        { name: "due", label: "Due", date: true, check: dateProblem },
      ],
      run: (v) => act("milestone", { kind, id: r.id, title: v.title, due: v.due }, "Milestone added."),
    });
  }

  const showRows = (kind: Kind) => {
    const items = rec[kind] || [];
    if (!items.length) return <Empty icon={BookOpen}>Nothing recorded here yet.</Empty>;
    return (
      <Rows>
        {items.map((r) => {
          const acts: SheetAction[] = [];
          if (canEdit) {
            if (kind === "course") acts.push({ label: "Add a result", onPress: () => resultForm(r) });
            if (STATUS_OPTIONS[kind]) acts.push({ label: "Change status", onPress: () => statusForm(kind, r) });
            if (kind === "goal" || kind === "project") acts.push({ label: "Add a milestone", onPress: () => milestoneForm(kind, r) });
          }
          const milestones = r.milestones || [];
          const results = r.results || [];
          return (
            <View key={r.id}>
              <Row
                icon={kind === "achievement" ? Award : kind === "course" ? GraduationCap : BookOpen}
                title={r.title || sectionLabel(kind)}
                meta={[recordMeta(r), ...results.map((res) => `${res.title || "Assessment"}: ${res.score || "-"}/${res.max_score || "-"}`)].filter(Boolean).join(" · ") || null}
                status={{ label: verificationWord(r.verification), tone: verificationTone(r.verification) }}
                onPress={acts.length ? () => setMenu({ title: r.title || sectionLabel(kind), actions: acts }) : undefined}
              />
              {milestones.length ? milestones.map((m, index) => (
                <Row
                  key={`${m.title}-${index}`}
                  icon={Flag}
                  title={m.title}
                  strong={false}
                  status={{ label: m.done ? "Done" : "Open", tone: m.done ? "success" : "neutral" }}
                  onPress={canEdit && !m.done ? () => tap("milestone", { kind, id: r.id, index, done: true }, "Milestone done.") : undefined}
                />
              )) : null}
            </View>
          );
        })}
      </Rows>
    );
  };

  return (
    <Screen name={p.name}
      back
      onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }}
      refreshing={refreshing}
    >
      <Title size={25}>{p.name}</Title>
      <Meta style={{ marginTop: 6 }}>{[p.current_status ? labelFor(p.current_status) : null, p.full ? "Full record" : `${p.visible_sections.map(sectionLabel).join(", ") || "shared sections"}`].filter(Boolean).join(" · ")}</Meta>
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}

      {sections.length > 1 ? (
        <View style={{ marginTop: 16 }}>
          <Chips sections label="Education sections" value={current} options={sections} onChange={setSection} />
        </View>
      ) : null}

      {current === "enrolments" ? (
        <>
          <SectionHead title="Schools and programmes" aside={p.enrolments.length} action={canEdit ? { label: "Add one", onPress: addEnrolment } : undefined} />
          {p.enrolments.length ? (
            <Rows>
              {p.enrolments.map((e) => (
                <Row
                  key={e.id}
                  icon={GraduationCap}
                  title={e.programme_name}
                  meta={[e.institution?.name || null, e.level || null, e.starts_on ? `from ${formatDate(e.starts_on)}` : null, e.completed_on ? `completed ${formatDate(e.completed_on)}` : null].filter(Boolean).join(" · ")}
                  status={{ label: labelFor(e.status), tone: "neutral" }}
                  onPress={() => enrolmentMenu(e)}
                />
              ))}
            </Rows>
          ) : <Empty icon={GraduationCap}>No schools or programmes recorded.</Empty>}
          <Meta style={{ marginTop: 8 }}>Self-reported until someone checks it.</Meta>
        </>
      ) : null}

      {current !== "enrolments" ? (
        <>
          <SectionHead title={kindLabel(current)} aside={rec[current]?.length || 0} action={canEdit ? { label: "Add one", onPress: () => addRecord(current) } : undefined} />
          {showRows(current)}
          {current === "course" && rec.calculations ? (
            <Card style={{ marginTop: 12 }}>
              <View style={{ padding: 16 }}>
                <Facts items={[
                  ["Grading system", rec.calculations.grading_system ? `${rec.calculations.grading_system} v${rec.calculations.grading_version}` : null],
                  ["Cumulative average", rec.calculations.cumulative_average || null],
                  ["Cumulative GPA", rec.calculations.cumulative_gpa || null],
                  ["Credits earned", rec.calculations.credits_earned || null],
                ]} />
                <Meta style={{ marginTop: 10 }}>{rec.calculations.note || "Only results under this grading system are compared."}{rec.calculations.includes_unverified ? " Some results are self-reported." : ""}</Meta>
              </View>
            </Card>
          ) : null}
          {current === "achievement" ? <Meta style={{ marginTop: 8 }}>Only those in the family portfolio are shared.</Meta> : null}
          {canEdit ? null : <Meta style={{ marginTop: 8 }}>Only its owner can change this record.</Meta>}
        </>
      ) : null}

      {p.learning_interests ? (
        <>
          <SectionHead title="Learning interests" />
          <Body tone="secondary">{p.learning_interests}</Body>
        </>
      ) : null}
      {p.shares?.length && canEdit ? (
        <>
          <SectionHead title="Shared with" />
          <Rows>
            {p.shares.map((s) => (
              <Row key={s.id} icon={Scale} title={s.username} meta={s.sections.map(sectionLabel).join(", ")} />
            ))}
          </Rows>
        </>
      ) : null}

      <ActionSheet open={Boolean(menu)} title={menu?.title || ""} actions={menu?.actions || []} onClose={() => setMenu(null)} />
      <DocumentsSheet record={docsOf ? { type: "Enrolment", id: docsOf.id, title: docsOf.programme_name } : null} onClose={() => setDocsOf(null)} />
      <ChoiceSheet open={Boolean(form)} title={form?.title || ""} intro={form?.intro} fields={form?.fields || []} submitLabel={form?.submitLabel || ""} destructive={form?.destructive} onSubmit={(v) => form?.run(v) ?? Promise.resolve()} onClose={() => setForm(null)} />
    </Screen>
  );
}
