import { Text, View } from "react-native";
import { FONT } from "./fonts";
import { useTheme } from "./theme";
import { Meta } from "./ui";
import { Chart } from "./Chart";

export type ReportRow = { label: string; value: number | null; suppressed?: boolean };
export type Provenance = { kind?: string; assumptions?: string[]; method?: string; records_considered?: number; suppressed_groups?: number; min_group_size?: number | null };

/** One dataset drawn in its chart form (D19). Hidden small groups say so; estimates say so,
 * with their assumptions. */
export function ReportRows({ rows, unit, provenance, chart = "bars", summable, title, tone }: {
  rows: ReportRow[]; unit?: string; provenance?: Provenance; chart?: string; summable?: boolean; title?: string; tone?: string;
}) {
  const { colors } = useTheme();
  const estimate = provenance?.kind === "estimate";
  const drawable = rows.some((r) => !r.suppressed && r.value !== null);
  return (
    <View style={{ gap: 10 }}>
      {estimate ? (
        <View style={{ alignSelf: "flex-start", borderWidth: 1, borderColor: colors.border, borderRadius: 4, paddingHorizontal: 8, paddingVertical: 2 }}>
          <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 12 }}>Estimate</Text>
        </View>
      ) : null}
      {drawable ? <Chart chart={chart} rows={rows} unit={unit} summable={summable} estimate={estimate} title={title}
        partial={Boolean(provenance?.suppressed_groups)} tone={tone} /> : <Meta>Nothing to show.</Meta>}
      {provenance?.suppressed_groups ? <Meta>{`${provenance.suppressed_groups} small group${provenance.suppressed_groups === 1 ? " is" : "s are"} hidden so nobody can be picked out.`}</Meta> : null}
      {estimate && provenance?.assumptions?.length ? <Meta>{`Assumes: ${provenance.assumptions.join(" ")}`}</Meta> : null}
    </View>
  );
}
