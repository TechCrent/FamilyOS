import { Text } from "react-native";
import { Appear } from "@/design/Motion";
import { useDetailParams } from "@/design/Split";
import { useTheme } from "@/design/theme";
import { FONT } from "@/design/fonts";
import { ErrorNote, Meta, Screen, Skeleton, Title } from "@/design/ui";
import { formatDate, labelFor } from "@/lib/format";
import type { Instrument } from "@/lib/governance";
import { useApi } from "@/lib/useApi";

/** One family rule or document, to read. */
export default function RuleScreen() {
  const { id } = useDetailParams<{ id: string }>();
  const rule = useApi<Instrument>(`/governance/instruments/${id}/`);
  const { colors } = useTheme();
  const r = rule.data;
  if (!r) return <Screen back title="Family rules">{rule.error ? <ErrorNote message={rule.error} onRetry={rule.refresh} /> : <Skeleton rows={4} />}</Screen>;
  const v = r.current_version;
  return (
    <Screen name={r.title} back onRefresh={rule.refresh} refreshing={rule.refreshing}>
      <Appear>
        <Meta>{labelFor(r.kind)}{v ? ` · Version ${v.number}${v.effective_from ? `, from ${formatDate(v.effective_from)}` : ""}` : ""}</Meta>
        <Title size={26}>{r.title}</Title>
      </Appear>
      <Text selectable style={{ color: colors.text, fontFamily: FONT.body, fontSize: 17, lineHeight: 28, marginTop: 16 }}>{v ? v.text : "Nothing in force yet."}</Text>
    </Screen>
  );
}
