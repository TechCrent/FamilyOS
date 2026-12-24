import { View } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { Briefcase, FileText, FolderKanban, ShieldCheck } from "lucide-react-native";
import { ErrorNote, Facts, Row, Rows, Screen, SectionHead, Skeleton } from "@/design/ui";
import { formatDate, labelFor } from "@/lib/format";
import { useApi } from "@/lib/useApi";

type Contract = { id: string; title: string; party_name: string | null; kind_label: string; status: string; ends_on: string | null };
type Project = { id: string; name: string; status: string; ends_on: string | null; milestones: { id: string }[] };
type Licence = { id: string; name: string; authority: string; expires_on: string | null; state: string };
type Business = {
  id: string; name: string; industry?: string; status_label?: string;
  registered_name?: string; registration_number?: string; registered_address?: string;
  my_membership: { role_label: string; expires_on: string | null } | null;
  contracts?: Contract[]; projects?: Project[]; licences?: Licence[];
};

/** A business shared with you: your role, and only the parts you can see. */
export default function BusinessScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const b = useApi<Business>(`/businesses/${id}/`);
  const d = b.data;
  return (
    <Screen back title={d?.name || "Business"} onRefresh={b.refresh} refreshing={b.refreshing}>
      {b.loading ? <View style={{ marginTop: 12 }}><Skeleton rows={3} /></View> : b.forbidden ? (
        <View style={{ marginTop: 16 }}><Rows><Row icon={Briefcase} strong={false} title="This is no longer shared with you." /></Rows></View>
      ) : b.error ? <ErrorNote message={b.error} onRetry={b.refresh} /> : d ? (
        <>
          <SectionHead title="Your access" />
          <Facts items={[
            ["Role", d.my_membership?.role_label || null],
            ["Until", d.my_membership?.expires_on ? formatDate(d.my_membership.expires_on) : "No end date"],
            ["Industry", d.industry || null],
          ]} />

          {d.registered_name || d.registration_number ? (
            <>
              <SectionHead title="Details" />
              <Facts items={[
                ["Registered name", d.registered_name || null],
                ["Registration number", d.registration_number || null],
                ["Address", d.registered_address || null],
              ]} />
            </>
          ) : null}

          {d.contracts ? (
            <>
              <SectionHead title="Contracts" aside={d.contracts.length || undefined} />
              {d.contracts.length ? (
                <Rows>
                  {d.contracts.map((c) => (
                    <Row key={c.id} icon={FileText} title={c.title}
                      meta={[c.party_name, c.kind_label, c.ends_on ? `Ends ${formatDate(c.ends_on)}` : null].filter(Boolean).join(" · ")}
                      status={{ label: labelFor(c.status), tone: "neutral" }} />
                  ))}
                </Rows>
              ) : <Rows><Row icon={FileText} strong={false} title="No contracts yet" /></Rows>}
            </>
          ) : null}

          {d.projects ? (
            <>
              <SectionHead title="Projects" aside={d.projects.length || undefined} />
              {d.projects.length ? (
                <Rows>
                  {d.projects.map((p) => (
                    <Row key={p.id} icon={FolderKanban} title={p.name}
                      meta={[p.milestones.length ? `${p.milestones.length} milestone${p.milestones.length === 1 ? "" : "s"}` : null, p.ends_on ? `Ends ${formatDate(p.ends_on)}` : null].filter(Boolean).join(" · ") || null}
                      status={{ label: labelFor(p.status), tone: "neutral" }} />
                  ))}
                </Rows>
              ) : <Rows><Row icon={FolderKanban} strong={false} title="No projects yet" /></Rows>}
            </>
          ) : null}

          {d.licences ? (
            <>
              <SectionHead title="Licences" aside={d.licences.length || undefined} />
              {d.licences.length ? (
                <Rows>
                  {d.licences.map((l) => (
                    <Row key={l.id} icon={ShieldCheck} title={l.name}
                      meta={[l.authority, l.expires_on ? `Expires ${formatDate(l.expires_on)}` : null].filter(Boolean).join(" · ") || null}
                      status={l.state === "ok" ? null : { label: l.state === "expired" ? "Expired" : "Expiring", tone: l.state === "expired" ? "danger" : "warning" }} />
                  ))}
                </Rows>
              ) : <Rows><Row icon={ShieldCheck} strong={false} title="No licences yet" /></Rows>}
            </>
          ) : null}

          {!d.contracts && !d.projects && !d.licences && !d.registered_name ? (
            <View style={{ marginTop: 16 }}><Rows><Row icon={Briefcase} strong={false} title="Nothing to show here yet" /></Rows></View>
          ) : null}
        </>
      ) : null}
    </Screen>
  );
}
