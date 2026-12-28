import { useEffect, useMemo, useState } from "react";
import { View } from "react-native";
import { router, type Href } from "expo-router";
import { CornerDownRight, MessageCircleQuestion, Search as SearchIcon } from "lucide-react-native";
import { ON_WEB } from "@/lib/onWeb";
import { Chips, Empty, ErrorNote, LinkButton, Meta, Row, Rows, Screen, SectionHead, Skeleton, TextField, useToast } from "@/design/ui";
import { LocalPages } from "@/design/PagedList";
import { DEPARTMENTS, departmentIcon } from "@/design/departments";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { routeFor } from "@/lib/navigation";
import { RecentOnHome } from "@/design/PinnedOnHome";
import { QUICK_ACTIONS } from "@/design/QuickActions";
import { useAssistantStatus } from "@/lib/assistant";

type Result = { department: string; object_type: string; object_id: string; title: string; snippet: string };

/** Narrow a search by area and by when the record last changed (Batch 15, G6). */
const AREAS = [{ id: "", label: "Every area" }, ...Object.entries(DEPARTMENTS).map(([id, d]) => ({ id, label: d.label }))];
const CHANGED = [
  { id: "", label: "Any time" },
  { id: "week", label: "This week" },
  { id: "month", label: "This month" },
  { id: "year", label: "This year" },
];

/** Where a result opens in the app: the same routes as pins and recently opened. */
function placeFor(r: Result): Href | null {
  return routeFor({ kind: "record", type: r.object_type, id: r.object_id });
}

/** Places and actions the search box finds as you type (Batch 10.5): it doubles as the command palette. */
const ACTIONS: { label: string; words: string; href: Href }[] = [
  { label: "Tasks", words: "tasks to do", href: "/tasks" }, { label: "Messages", words: "messages chats", href: "/messages" },
  { label: "Finance", words: "finance money funds books", href: "/finance" }, { label: "Calendar", words: "calendar events dates", href: "/calendar" },
  { label: "Documents", words: "documents files papers", href: "/documents" }, { label: "Property", words: "property properties land houses", href: "/properties" },
  { label: "Businesses", words: "businesses business", href: "/businesses" }, { label: "Households", words: "households homes", href: "/households" },
  { label: "Family", words: "family members tree", href: "/family" }, { label: "Contacts", words: "contacts people", href: "/contacts" },
  { label: "Education", words: "education school fees", href: "/education" }, { label: "Welfare", words: "welfare support emergency", href: "/welfare" },
  ...(ON_WEB ? [] : [{ label: "Vault", words: "vault passwords secrets", href: "/vault" }]), { label: "Approvals", words: "approvals decisions requests", href: "/approvals" },
  { label: "Family history", words: "family history stories archive pictures photos", href: "/history" }, { label: "Meetings and votes", words: "meetings elections vote offices rules governance", href: "/governance" },
  { label: "Services", words: "services apps providers subscriptions", href: "/services" }, { label: "Relationships", words: "relationships people organisations follow up", href: "/relationships" },
  { label: "Notifications", words: "notifications alerts", href: "/notifications" }, { label: "Me", words: "me settings devices sign out", href: "/me" },
]

/** Search across everything this person may see. The server applies every department's access rules. */
export default function SearchScreen() {
  const { call } = useSession();
  const toast = useToast();
  const [q, setQ] = useState("");
  const [area, setArea] = useState("");
  const [changed, setChanged] = useState("");
  const [corrected, setCorrected] = useState<string | null>(null);
  const [results, setResults] = useState<Result[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const assistant = useAssistantStatus();

  useEffect(() => {
    const asked = q.trim();
    if (asked.length < 2) {
      setResults(null);
      setError(null);
      return;
    }
    let live = true;
    const t = setTimeout(async () => {
      setLoading(true);
      try {
        const params = [`q=${encodeURIComponent(asked)}`, area ? `department=${area}` : "", changed ? `changed=${changed}` : ""].filter(Boolean).join("&");
        const data = await call<{ results: Result[]; corrected_query?: string | null }>(`/search/?${params}`);
        if (live) {
          setResults(data.results || []);
          setCorrected(data.corrected_query || null);
          setError(null);
        }
      } catch (err) {
        if (live) setError(errorText(err, "Search failed"));
      } finally {
        if (live) setLoading(false);
      }
    }, 350);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [call, q, area, changed]);

  const [cleared, setCleared] = useState(0);
  async function clearHistory() {
    try {
      await call("/search/history/", { method: "DELETE" });
      setCleared((n) => n + 1);
      toast("Search history cleared");
    } catch (err) {
      toast(errorText(err));
    }
  }

  // Results grouped by department, in the order they first appear.
  const groups = useMemo(() => {
    const map = new Map<string, Result[]>();
    for (const r of results || []) map.set(r.department, [...(map.get(r.department) || []), r]);
    return [...map.entries()];
  }, [results]);

  const needle = q.trim().toLowerCase();
  const actions = needle ? [...QUICK_ACTIONS, ...ACTIONS].filter((a) => a.label.toLowerCase().includes(needle) || a.words.includes(needle)).slice(0, 6) : [];

  return (
    <Screen back bell={false} title="Search">
      <View style={{ marginTop: 12 }}>
        <TextField label="Search everything you can see" value={q} onChangeText={setQ} placeholder="People, tasks, documents, or a place to go" autoFocus returnKeyType="search" />
      </View>
      {needle.length >= 2 ? (
        <View style={{ marginTop: 8, gap: 8 }}>
          <Chips sections label="Area" value={area} options={AREAS} onChange={setArea} />
          <Chips sections label="Changed" value={changed} options={CHANGED} onChange={setChanged} />
        </View>
      ) : null}
      <AskRow status={assistant.data?.status} question={q.trim()} />
      {actions.length ? (
        <>
          <SectionHead title="Go to or do" />
          <Rows>
            {actions.map((a) => <Row key={a.label} icon={CornerDownRight} title={a.label} strong={false} onPress={() => router.push(a.href)} />)}
          </Rows>
        </>
      ) : null}
      {!needle ? <RecentOnHome limit={20} refreshKey={cleared} /> : null}
      {!needle ? <View style={{ marginTop: 12, alignItems: "flex-start" }}><LinkButton label="Clear search history" onPress={() => void clearHistory()} /></View> : null}
      {corrected && results?.length ? <Meta style={{ marginTop: 12 }}>{`Showing results for "${corrected}"`}</Meta> : null}
      {error ? <ErrorNote message={error} /> : null}
      {loading && !results ? <Skeleton rows={3} /> : null}
      {results && !results.length && !loading ? <Empty icon={SearchIcon}>{`Nothing found for "${q.trim()}".`}</Empty> : null}
      {!results && !loading && !error && needle ? <Meta>Type at least two letters.</Meta> : null}
      {groups.map(([dept, items]) => (
        <View key={dept}>
          <SectionHead title={DEPARTMENTS[dept]?.label || "Other"} aside={items.length} />
          <LocalPages keepScroll rows={items} resetKey={q}>{(page) => (
          <Rows>
            {page.map((r) => {
              const place = placeFor(r);
              return (
                <Row
                  key={`${r.object_type}-${r.object_id}`}
                  icon={departmentIcon(r.department)}
                  title={r.title}
                  strong={false}
                  meta={r.snippet || null}
                  aside={place ? null : "Not in the app yet"}
                  onPress={place ? () => router.push(place) : undefined}
                />
              );
            })}
          </Rows>
          )}</LocalPages>
        </View>
      ))}
    </Screen>
  );
}

/** "Ask" (Batch 11): shown with a "Coming soon" badge, and not usable, until the assistant is set up. */
function AskRow({ status, question }: { status?: string; question: string }) {
  if (!status) return null;
  const soon = status === "coming_soon";
  const meta = soon ? "Questions about your records, answered from what you can see"
    : status === "available" ? (question ? `Ask: “${question}”` : "Questions about records you can see")
    : status === "off_for_you" ? "Turn it on in Me" : status === "paused_cap" ? "Paused for this month" : status === "blocked" ? "Not available" : "Off for the family";
  return (
    <View style={{ marginTop: 12 }}>
      <Rows>
        <Row icon={MessageCircleQuestion} title="Ask the assistant" meta={meta} aside={soon ? "Coming soon" : null}
          muted={soon} accessibilityLabel={soon ? "Ask the assistant, coming soon" : undefined}
          onPress={soon ? undefined : () => router.push({ pathname: "/assistant", params: question ? { q: question } : {} })} />
      </Rows>
    </View>
  );
}
