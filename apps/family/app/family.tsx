import { useEffect, useMemo, useState } from "react";
import { View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { Baby, ClipboardCheck, Flower2, GitFork, Heart, HeartCrack, HeartPulse, History, Sparkles, UserPlus, Users } from "lucide-react-native";
import { ActionSheet, Chips, Empty, ErrorNote, Meta, Row, Rows, Screen, SectionHead, Skeleton, TextField, useToast, type Icon } from "@/design/ui";
import { AreaBar, useAreaPage } from "@/design/AreaBar";
import { Avatar } from "@/design/Avatar";
import { FamilyTreeFocus } from "@/design/FamilyTreeFocus";
import { TourTarget } from "@/design/Tour";
import { clearParams } from "@/lib/usedParams";
import { errorText } from "@/lib/api";
import { eventWhen, type TreeData } from "@/lib/familyTree";
import { labelFor, statusTone } from "@/lib/format";
import { initials, type FamilyOverview, type Member } from "@/lib/people";
import { useSession } from "@/lib/session";
import { takeTreeFocus } from "@/lib/treeFocus";
import { useApi } from "@/lib/useApi";
import { usePaged } from "@/lib/usePaged";
import { LocalPages, PagedList } from "@/design/PagedList";
import { useRefocus } from "@/lib/useRefocus";
import type { LifeReport } from "@/design/LifeStatusPanel";

type Page = "directory" | "tree" | "timeline" | "review";
type Who = "living" | "deceased" | "all";
const WHO: { id: Who; label: string }[] = [
  { id: "living", label: "Living" },
  { id: "deceased", label: "Remembered" },
  { id: "all", label: "Everyone" },
];
type LifeEvent = {
  id: string; event_type: string; custom_label: string; title: string; occurred_on: string | null; date_precision: string;
  is_estimated: boolean; location: string; person_id: string | null; person: string | null; people: { id: string; name: string }[];
};
const EVENT_ICON: Record<string, Icon> = { birth: Baby, marriage: Heart, engagement: Heart, divorce: HeartCrack, separation: HeartCrack, death: Flower2, burial: Flower2, funeral: Flower2 };

/** D02 as an area: the directory, the tree, life events, and what's waiting for review. */
export default function FamilyScreen() {
  const { call } = useSession();
  const toast = useToast();
  const overview = useApi<FamilyOverview>("/families/overview/");
  const ov = overview.data;
  // Deaths and incapacities waiting for a second person, or a vote.
  const reports = useApi<LifeReport[]>("/families/life-status/?status=pending,vote");
  // Added to the tree by one person and waiting for another to confirm them.
  const toConfirm = ov?.to_confirm || [];
  const reviewCount = (reports.data || []).filter((r) => r.can_confirm).length + toConfirm.filter((p) => p.can_confirm).length;
  const waitingItems = Boolean((reports.data || []).length || toConfirm.length);
  // Managers always have the page, so it doesn't vanish under them when they decide the last one.
  const hasReview = waitingItems || Boolean(ov?.can.manage);

  const pages: Page[] = hasReview ? ["directory", "tree", "timeline", "review"] : ["directory", "tree", "timeline"];
  const [page, setPage] = useAreaPage<Page>("family", pages);
  // Opened from a notice about people to confirm.
  const { page: asked } = useLocalSearchParams<{ page?: string }>();
  useEffect(() => {
    if (asked !== "review" || !hasReview) return;
    setPage("review");
    clearParams({ page: undefined });
  }, [asked, hasReview, setPage]);

  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [who, setWho] = useState<Who>("living");
  const [branch, setBranch] = useState("all");
  const [deciding, setDeciding] = useState<NonNullable<FamilyOverview["to_confirm"]>[number] | null>(null);
  const [focus, setFocus] = useState<{ id: string; at: number } | null>(null);

  // Search as the person types, without a request per keystroke.
  useEffect(() => {
    const t = setTimeout(() => setQuery(q.trim()), 300);
    return () => clearTimeout(t);
  }, [q]);

  const params = new URLSearchParams();
  if (query) params.set("q", query);
  if (who !== "all") params.set("deceased", who === "deceased" ? "true" : "false");
  if (branch !== "all") params.set("branch", branch);
  // 10 at a time, by name, with page numbers.
  const list = usePaged<Member>(page === "directory" ? `/families/members/?${params.toString()}` : null);
  const tree = useApi<TreeData>(page === "tree" ? "/families/tree/" : null);
  const timeline = useApi<LifeEvent[]>(page === "timeline" ? "/families/timeline/" : null);
  const newestFirst = useMemo(() => [...(timeline.data || [])].reverse(), [timeline.data]);

  useRefocus(() => {
    void reports.reload();
    void overview.reload();
    if (page === "directory") void list.reload();
    // A person picked in the whole tree.
    const picked = takeTreeFocus();
    if (picked) setFocus({ id: picked, at: Date.now() });
  });

  async function decide(p: NonNullable<typeof deciding>, approve: boolean) {
    setDeciding(null);
    try {
      if (approve) await call("/families/actions/person-confirm/", { method: "POST", body: JSON.stringify({ person_id: p.person_id }) });
      else {
        await call(`/families/members/${p.membership_id}/status/`, {
          method: "POST", body: JSON.stringify({ status: "archived", reason: "Not added after review." }),
        });
      }
      toast(approve ? `${p.name} confirmed.` : `${p.name} taken off the tree.`);
      void overview.reload();
    } catch (e) {
      toast(errorText(e));
    }
  }

  const branches = ov?.branches || [];
  const TITLES: Record<Page, string> = { directory: "Family", tree: "Family tree", timeline: "Life events", review: "Review" };

  return (
    <Screen
      back
      title={TITLES[page]}
      onRefresh={() => {
        void overview.reload();
        void reports.reload();
        if (page === "directory") void list.refresh();
        if (page === "tree") void tree.reload();
        if (page === "timeline") void timeline.reload();
      }}
      refreshing={page === "directory" ? list.refreshing : false}
      footer={
        <AreaBar
          value={page}
          onChange={setPage}
          pages={[
            { id: "directory", label: "Directory", icon: Users },
            { id: "tree", label: "Tree", icon: GitFork },
            { id: "timeline", label: "Timeline", icon: History },
            ...(hasReview ? [{ id: "review" as const, label: "Review", icon: ClipboardCheck, badge: reviewCount || undefined }] : []),
          ]}
          action={ov ? { label: "Add person", icon: UserPlus, onPress: () => router.push("/person/new") } : undefined}
        />
      }
    >
      {page === "directory" ? (
        <>
          {ov?.family.name ? <Meta style={{ marginTop: -4, marginBottom: 12 }}>{ov.family.name}</Meta> : null}
          <TextField label="Search the family" value={q} onChangeText={setQ} placeholder="Name, place or occupation" autoCapitalize="words" returnKeyType="search" />
          <View style={{ marginTop: -6, gap: 6 }}>
            <Chips label="Who" value={who} onChange={setWho} options={WHO} />
            {branches.length > 1 ? (
              <Chips label="Branch" value={branch} onChange={setBranch} options={[{ id: "all", label: "All branches" }, ...branches.map((b) => ({ id: b.id, label: b.name }))]} />
            ) : null}
          </View>
          <SectionHead title={query ? "Results" : who === "deceased" ? "Remembered" : "Members"} aside={list.data?.count} />
          <PagedList load={list} emptyIcon={Users} empty={query ? "No one matches that search." : "No one to show here."}>
            {(members) => (
              <Rows>
                {members.map((m) => (
                  <Row
                    key={m.membership_id}
                    leading={<Avatar letters={initials(m.display_name)} muted={m.is_deceased} photoOf={m.has_photo ? m.person_id : null} />}
                    tour="member.first" title={m.display_name}
                    strong={!m.is_deceased}
                    meta={[m.is_deceased ? "Remembered" : null, m.branch, m.occupation, m.location].filter(Boolean).join(" · ") || labelFor(m.family_role) || null}
                    status={m.unconfirmed ? { label: "To confirm", tone: "warning" } : m.status !== "active" && m.status !== "deceased" ? { label: labelFor(m.status), tone: statusTone(m.status) } : null}
                    onPress={() => router.push({ pathname: "/person/[id]", params: { id: m.person_id } })}
                  />
                ))}
              </Rows>
            )}
          </PagedList>
        </>
      ) : null}

      {page === "tree" ? (
        tree.data ? (
          <TourTarget id="family.tree"><FamilyTreeFocus data={tree.data} me={ov?.me.person_id || null} focus={focus} /></TourTarget>
        ) : tree.error ? (
          <ErrorNote message={tree.error} onRetry={tree.reload} />
        ) : (
          <Skeleton rows={4} />
        )
      ) : null}

      {page === "timeline" ? (
        <>
          {!timeline.data ? (
            timeline.error ? <ErrorNote message={timeline.error} onRetry={timeline.reload} /> : <Skeleton rows={4} />
          ) : !newestFirst.length ? (
            <Empty icon={History}>No life events yet. Add one from a person's ⋯ menu.</Empty>
          ) : (
            <LocalPages rows={newestFirst}>
              {(rows) => (
                <Rows>
                  {rows.map((e) => (
                    <Row
                      key={e.id}
                      icon={EVENT_ICON[e.event_type] || Sparkles}
                      title={e.title || `${e.person ? `${e.person}: ` : ""}${e.custom_label || labelFor(e.event_type)}`}
                      meta={[eventWhen(e.occurred_on, e.date_precision, e.is_estimated), e.title ? e.person : null, e.location].filter(Boolean).join(" · ")}
                      onPress={e.person_id ? () => router.push({ pathname: "/person/[id]", params: { id: e.person_id! } }) : undefined}
                    />
                  ))}
                </Rows>
              )}
            </LocalPages>
          )}
        </>
      ) : null}

      {page === "review" ? (
        <>
          {toConfirm.length ? (
            <>
              <SectionHead title="People to confirm" aside={toConfirm.length} />
              <Rows>
                {toConfirm.map((p) => (
                  <Row
                    key={p.membership_id}
                    icon={UserPlus}
                    title={p.name}
                    meta={`Added by ${p.added_by}. ${p.can_confirm ? "Is this right?" : "Waiting for someone else to confirm."}`}
                    status={{ label: "To confirm", tone: "warning" }}
                    onPress={() => (p.can_confirm ? setDeciding(p) : router.push({ pathname: "/person/[id]", params: { id: p.person_id } }))}
                  />
                ))}
              </Rows>
            </>
          ) : null}

          {(reports.data || []).length ? (
            <>
              <SectionHead title="Waiting for confirmation" aside={(reports.data || []).length} />
              <Rows>
                {(reports.data || []).map((r) => (
                  <Row
                    key={r.id}
                    icon={HeartPulse}
                    title={`${r.person} ${r.kind_label.toLowerCase()}`}
                    meta={`Reported by ${r.reported_by}. ${r.can_confirm ? "Can you confirm?" : "Waiting for someone else to confirm."}`}
                    status={{ label: r.status_label, tone: r.status === "vote" ? "info" : "warning" }}
                    onPress={() => router.push(`/person/${r.person_id}`)}
                  />
                ))}
              </Rows>
            </>
          ) : null}

          {!waitingItems ? <Empty icon={ClipboardCheck}>Nothing is waiting for review.</Empty> : null}
        </>
      ) : null}

      <ActionSheet
        open={Boolean(deciding)}
        title={deciding ? `Is ${deciding.name} right?` : ""}
        onClose={() => setDeciding(null)}
        actions={deciding ? [
          { label: "Approve", onPress: () => void decide(deciding, true) },
          { label: "Look or correct", onPress: () => { const id = deciding.person_id; setDeciding(null); router.push({ pathname: "/person/[id]", params: { id } }); } },
          ...(ov?.can.manage && deciding.person_id !== ov.me.person_id ? [{ label: "Take them off the tree", destructive: true, onPress: () => void decide(deciding, false) }] : []),
        ] : []}
      />
    </Screen>
  );
}
