import { useMemo, useState } from "react";
import { Text, View } from "react-native";
import { AppWindow, Building2, CreditCard, Inbox, Plus, Share2 } from "lucide-react-native";
import { Appear, Tap } from "@/design/Motion";
import { ChoiceSheet, type ChoiceField } from "@/design/ChoiceSheet";
import { useOpenDetail, withSplit } from "@/design/Split";
import ListingDetail from "@/app/listing/[id]";
import { useTheme } from "@/design/theme";
import { FONT } from "@/design/fonts";
import { ActionSheet, Empty, ErrorNote, greenText, Row, Rows, Screen, SectionHead, Segmented, Skeleton, TextField, Title, useToast, type SheetAction } from "@/design/ui";
import { formatDate, labelFor, statusTone } from "@/lib/format";
import { useMemberNames } from "@/lib/members";
import { canWithdraw, inDays, nextDate, PROVIDER_TYPES, REQUEST_TYPES, sortSubscriptions, type Category, type DirRequest, type Listing, type Subscription } from "@/lib/services";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

type Part = "apps" | "providers" | "subscriptions" | "requests";
const PARTS: { id: Part; label: string }[] = [
  { id: "apps", label: "Apps" }, { id: "providers", label: "Providers" }, { id: "subscriptions", label: "Subscriptions" }, { id: "requests", label: "Requests" },
];

/** The apps, providers and subscriptions the family keeps track of. */
function ServicesScreen() {
  const { call } = useSession();
  const toast = useToast();
  const { members, me } = useMemberNames();
  const [part, setPart] = useState<Part>("apps");
  const [q, setQ] = useState("");
  const query = q.trim() ? `?q=${encodeURIComponent(q.trim())}` : "";
  const apps = useApi<Listing[]>(part === "apps" ? `/directory/applications/${query}` : null);
  const providers = useApi<Listing[]>(part === "providers" ? `/directory/providers/${query}` : null);
  const subs = useApi<Subscription[]>(part === "subscriptions" ? "/directory/subscriptions/" : null);
  const requests = useApi<DirRequest[]>(part === "requests" ? "/directory/requests/" : null);
  const categories = useApi<Category[]>(part === "apps" || part === "providers" ? `/directory/categories/?kind=${part === "apps" ? "application" : "service"}` : null);
  const current = { apps, providers, subscriptions: subs, requests }[part];
  useRefocus(() => void current.reload());
  const [suggesting, setSuggesting] = useState(false);
  const [asking, setAsking] = useState(false);
  const [sharing, setSharing] = useState<Subscription | null>(null);
  const [menu, setMenu] = useState<{ title: string; actions: SheetAction[] } | null>(null);
  const people = useMemo(() => (members.data || []).filter((m) => m.username && m.username !== me).map((m) => ({ id: m.username as string, label: m.display_name })), [members.data, me]);
  const post = (path: string, body: object) => call(path, { method: "POST", body: JSON.stringify(body) });
  const action = part === "requests" ? { icon: Plus, label: "Ask for something", onPress: () => setAsking(true) }
    : part === "apps" || part === "providers" ? { icon: Plus, label: part === "apps" ? "Suggest an app" : "Suggest a provider", onPress: () => setSuggesting(true) } : undefined;

  const suggestFields: ChoiceField[] = [
    { name: "name", label: "Name", required: true },
    { name: "website", label: "Website" },
    ...((categories.data || []).length ? [{ name: "category_id", label: "Category", kind: "choice" as const, options: [{ id: "", label: "None" }, ...(categories.data || []).map((c) => ({ id: c.id, label: c.name }))] }] : []),
    ...(part === "providers" ? [{ name: "provider_type", label: "Kind of provider", kind: "choice" as const, initial: "other", options: PROVIDER_TYPES.map((p) => ({ id: p, label: labelFor(p) })) }] : []),
    { name: "description", label: "What it is for", multiline: true },
  ];

  return (
    <Screen back title="Services" lead="Apps, providers and subscriptions the family uses." action={action} onRefresh={current.refresh} refreshing={current.refreshing}>
      <Segmented label="Show" value={part} onChange={(p) => { setPart(p); setQ(""); }} options={PARTS} />
      <View style={{ marginTop: 12 }}>
        {part === "apps" || part === "providers" ? <TextField label={part === "apps" ? "Search apps" : "Search providers"} value={q} onChangeText={setQ} returnKeyType="search" /> : null}
        {current.loading && !current.data ? <Skeleton rows={4} /> : current.error ? <ErrorNote message={current.error} onRetry={current.refresh} /> : (
          <>
            {part === "apps" ? <Listings rows={apps.data || []} kind="application" icon={AppWindow} empty={q ? "Nothing matches that." : "No apps listed yet. Suggest one the family uses."} /> : null}
            {part === "providers" ? <Listings rows={providers.data || []} kind="provider" icon={Building2} empty={q ? "Nothing matches that." : "No providers listed yet. Suggest one you trust."} /> : null}
            {part === "subscriptions" ? <Subscriptions rows={subs.data || []} onOpen={(s) => s.can_edit ? setMenu({ title: s.name, actions: [{ label: "Share", icon: Share2, onPress: () => setSharing(s) }] }) : undefined} /> : null}
            {part === "requests" ? <Requests rows={requests.data || []} me={me} onOpen={(r) => canWithdraw(r, me) ? setMenu({ title: labelFor(r.request_type), actions: [{ label: "Withdraw", destructive: true, onPress: () => void post(`/directory/requests/${r.id}/withdraw/`, {}).then(() => { toast("Withdrawn"); void requests.reload(); }) }] }) : undefined} /> : null}
          </>
        )}
      </View>

      <ChoiceSheet open={suggesting} title={part === "apps" ? "Suggest an app" : "Suggest a provider"} intro="It is looked over before it counts as approved." submitLabel="Suggest" fields={suggestFields} onClose={() => setSuggesting(false)}
        onSubmit={async (v) => {
          const body: Record<string, unknown> = { name: v.name, description: v.description, website: v.website || undefined, category_id: v.category_id || undefined, scope: "family", tags: "" };
          if (part === "providers") body.provider_type = v.provider_type || "other";
          await post(`/directory/${part === "apps" ? "applications" : "providers"}/`, body);
          toast("Suggested");
          void current.reload();
        }} />
      <ChoiceSheet open={asking} title="Ask for something" intro="Nothing is bought or installed by asking." submitLabel="Send" onClose={() => setAsking(false)}
        fields={[
          { name: "request_type", label: "What for", kind: "choice", initial: "add_application", options: REQUEST_TYPES.map((r) => ({ id: r, label: labelFor(r) })) },
          { name: "reason", label: "Why", required: true, multiline: true },
        ]}
        onSubmit={async (v) => { await post("/directory/requests/", { request_type: v.request_type, reason: v.reason, scope: "family" }); toast("Sent"); void requests.reload(); }} />
      <ChoiceSheet open={Boolean(sharing)} title={sharing ? `Share ${sharing.name}` : "Share"} submitLabel="Share" onClose={() => setSharing(null)}
        fields={[{ name: "username", label: "With", kind: "choice", required: true, options: people }]}
        onSubmit={async (v) => { if (sharing) await post(`/directory/subscriptions/${sharing.id}/share/`, { username: v.username }); toast("Shared"); }} />
      <ActionSheet open={Boolean(menu)} title={menu?.title || ""} actions={menu?.actions || []} onClose={() => setMenu(null)} />
    </Screen>
  );
}

function Listings({ rows, kind, icon, empty }: { rows: Listing[]; kind: string; icon: typeof AppWindow; empty: string }) {
  const open = useOpenDetail("/listing/[id]");
  if (!rows.length) return <Empty icon={icon}>{empty}</Empty>;
  return (
    <Rows>
      {rows.map((l) => (
        <Row key={l.id} icon={icon} title={l.name}
          meta={[l.category?.name, l.verification && l.verification !== "unverified" ? labelFor(l.verification) : null, l.description].filter(Boolean).join(" · ") || null}
          status={l.status ? { label: labelFor(l.status), tone: statusTone(l.status) } : null}
          onPress={() => open({ id: l.id, kind })} />
      ))}
    </Rows>
  );
}

function Subscriptions({ rows, onOpen }: { rows: Subscription[]; onOpen: (s: Subscription) => void }) {
  const { colors } = useTheme();
  if (!rows.length) return <Empty icon={CreditCard}>No subscriptions the family keeps track of.</Empty>;
  const sorted = sortSubscriptions(rows);
  const soon = nextDate(sorted[0]);
  return (
    <>
      {soon ? (
        <Appear>
          <View style={{ padding: 18, borderRadius: 22, backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, marginBottom: 6 }}>
            <Text style={{ color: greenText(colors), fontFamily: FONT.bold, fontSize: 11, letterSpacing: 1.2 }}>NEXT UP</Text>
            <Title size={22}>{sorted[0].name}</Title>
            <Text style={{ color: colors["text-secondary"], fontFamily: FONT.body, fontSize: 15, marginTop: 4 }}>{soon.label} {inDays(soon.days)}, {formatDate(soon.date)}</Text>
          </View>
        </Appear>
      ) : null}
      <SectionHead title="All subscriptions" aside={rows.length} />
      <Rows>
        {sorted.map((s) => {
          const next = nextDate(s);
          return (
            <Row key={s.id} icon={CreditCard} title={s.name}
              meta={[s.tier, next ? `${next.label} ${inDays(next.days)}` : null, s.scope === "personal" ? "Just theirs" : null].filter(Boolean).join(" · ") || null}
              status={{ label: labelFor(s.status), tone: statusTone(s.status) }} arrow={s.can_edit} onPress={s.can_edit ? () => onOpen(s) : undefined} />
          );
        })}
      </Rows>
    </>
  );
}

function Requests({ rows, me, onOpen }: { rows: DirRequest[]; me: string | null; onOpen: (r: DirRequest) => void }) {
  if (!rows.length) return <Empty icon={Inbox}>No requests. Ask for an app, a provider or a review.</Empty>;
  return (
    <Rows>
      {rows.map((r) => (
        <Row key={r.id} icon={Inbox} title={labelFor(r.request_type)}
          meta={[r.requester === me ? "You asked" : `From ${r.requester}`, r.reason].filter(Boolean).join(" · ")}
          status={{ label: labelFor(r.decision || r.status), tone: statusTone(r.decision || r.status) }}
          arrow={canWithdraw(r, me)} onPress={canWithdraw(r, me) ? () => onOpen(r) : undefined} />
      ))}
    </Rows>
  );
}

export default withSplit(ServicesScreen, ListingDetail, "/listing/[id]", "Choose an app or provider to see it here.");
