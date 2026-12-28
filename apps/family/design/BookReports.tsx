import { useState } from "react";
import { View } from "react-native";
import { router } from "expo-router";
import { BarChart3, BellRing, Calculator } from "lucide-react-native";
import { ChoiceSheet } from "./ChoiceSheet";
import { ReportRows, type Provenance, type ReportRow } from "./ReportRows";
import { Card, Empty, ErrorNote, Meta, Row, Rows, SectionHead, Skeleton, useToast } from "./ui";
import { errorText } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type Source = { code: string; title: string; description: string; scope: string | null; kind: string; enabled: boolean };
type Dataset = { title: string; unit: string; chart?: string; summable?: boolean; tone?: string; status: string; rows: ReportRow[]; provenance: Provenance };

/**
 * A book's own reports (D19 Phase 3): money in and out, balance, contributions, loans and a 3-month estimate.
 * Every figure follows this book's access. Plus what-if plans and, for keepers, the large-payment alert.
 */
export function BookReports({ bookId, currency, canSetAlert }: { bookId: string; currency: string; canSetAlert: boolean }) {
  const { call } = useSession();
  const toast = useToast();
  const sources = useApi<{ sources: Source[] }>("/analytics/sources/");
  const alert = useApi<{ threshold: string | null; can_change: boolean }>(`/finance/entities/${bookId}/large-payment-alert/`);
  const [open, setOpen] = useState<string | null>(null);
  const [data, setData] = useState<Record<string, Dataset | string>>({});
  const [settingAlert, setSettingAlert] = useState(false);

  const mine = (sources.data?.sources || []).filter((s) => s.scope === "book" && s.enabled);

  async function show(code: string) {
    if (open === code) return setOpen(null);
    setOpen(code);
    try {
      const d = await call<Dataset>(`/analytics/datasets/${code}/?book=${bookId}`);
      setData((x) => ({ ...x, [code]: d }));
    } catch (err) {
      setData((x) => ({ ...x, [code]: errorText(err, "Couldn't work it out") }));
    }
  }

  return (
    <>
      <SectionHead title="Reports" />
      {sources.loading ? <Skeleton rows={3} /> : sources.error ? <ErrorNote message={sources.error} onRetry={sources.refresh} /> : mine.length ? (
        <Rows>
          {mine.map((s) => (
            <View key={s.code}>
              <Row icon={BarChart3} title={s.title} meta={s.description} onPress={() => void show(s.code)} />
              {open === s.code ? (
                <Card style={{ marginHorizontal: 12, marginBottom: 12 }}>
                  <View style={{ padding: 14 }}>
                    {!data[s.code] ? <Skeleton rows={2} /> : typeof data[s.code] === "string" ? <ErrorNote message={data[s.code] as string} /> : (
                      <ReportRows rows={(data[s.code] as Dataset).rows} unit={(data[s.code] as Dataset).unit} chart={(data[s.code] as Dataset).chart}
                        summable={(data[s.code] as Dataset).summable} tone={(data[s.code] as Dataset).tone} title={s.title} provenance={(data[s.code] as Dataset).provenance} />
                    )}
                    <Meta style={{ marginTop: 8 }}>{`In ${currency}, settled money only.`}</Meta>
                  </View>
                </Card>
              ) : null}
            </View>
          ))}
        </Rows>
      ) : <Empty icon={BarChart3}>No reports for this book yet.</Empty>}

      <SectionHead title="Plan ahead" />
      <Rows>
        <Row icon={Calculator} title="What-if plans" meta="Try changes privately"
          onPress={() => router.push({ pathname: "/whatif", params: { book: bookId } })} />
        {canSetAlert && alert.data?.can_change ? (
          <Row icon={BellRing} title="Tell people about large payments"
            meta={alert.data.threshold ? `Any payment out over ${formatMoney(alert.data.threshold, currency)}` : "Off"}
            onPress={() => setSettingAlert(true)} />
        ) : null}
      </Rows>

      <ChoiceSheet open={settingAlert} title="Large payments" submitLabel="Save"
        intro="The account's keeper and the fund's managers are told about any payment out over this amount. Leave it empty to switch it off."
        fields={[{ name: "threshold", label: `Amount in ${currency}`, initial: alert.data?.threshold || "" }]}
        onClose={() => setSettingAlert(false)}
        onSubmit={async (v) => {
          await call(`/finance/entities/${bookId}/large-payment-alert/`, { method: "PUT", body: JSON.stringify({ threshold: v.threshold || null }) });
          toast(v.threshold ? "Saved" : "Switched off");
          void alert.reload();
        }} />
    </>
  );
}
