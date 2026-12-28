import { Text, View } from "react-native";
import { FONT } from "./fonts";
import { Meta, moneyColor } from "./ui";
import { useTheme } from "./theme";
import { money } from "@/lib/finance";
import { formatDate } from "@/lib/format";
import type { Progress } from "@/lib/investments";

/** A bar from start to maturity, with the words that say what it means. Solid colours only. */
export function ProgressBar({ progress, height = 8 }: { progress: Progress; height?: number }) {
  const { colors } = useTheme();
  const fill = progress.state === "matured" ? colors.warning : progress.state === "closed" ? colors["text-secondary"] : colors.accent;
  return (
    <View accessible accessibilityRole="progressbar" accessibilityLabel={`${progress.words}. ${progress.left}`}
      accessibilityValue={{ min: 0, max: 100, now: progress.percent }}
      style={{ height, borderRadius: height / 2, backgroundColor: colors.border, overflow: "hidden" }}>
      <View style={{ width: `${Math.max(progress.state === "not_started" ? 0 : 2, progress.percent)}%`, height, backgroundColor: fill }} />
    </View>
  );
}

/** The short version under a row in a list. */
export function ProgressLine({ progress }: { progress: Progress }) {
  return (
    <View style={{ paddingHorizontal: 16, paddingBottom: 12, gap: 6 }}>
      <ProgressBar progress={progress} height={6} />
      <Meta>{`${progress.words} · ${progress.left}`}</Meta>
    </View>
  );
}

/** The full one on an investment: bar, words, what it has earned so far and what it pays at maturity. */
export function InvestmentProgress({ progress, currency, mask }: { progress: Progress; currency: string; mask: (text: string) => string }) {
  const { colors } = useTheme();
  // Interest and what comes back are money in: green, and the label says what it is.
  const fact = (label: string, value: string) => (
    <View style={{ flex: 1 }}>
      <Meta>{label}</Meta>
      <Text style={{ color: moneyColor(colors, "in"), fontFamily: FONT.bold, fontSize: 15 }}>{value}</Text>
    </View>
  );
  return (
    <View style={{ marginTop: 12, gap: 8 }}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "baseline" }}>
        <Text style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 16 }}>{progress.words}</Text>
        <Text style={{ color: colors["text-secondary"], fontFamily: FONT.body, fontSize: 13 }}>{`${progress.percent}%`}</Text>
      </View>
      <ProgressBar progress={progress} />
      <Meta>{progress.left}</Meta>
      {progress.earned_so_far !== null || progress.maturity_amount !== null ? (
        <View style={{ flexDirection: "row", gap: 12 }}>
          {progress.earned_so_far !== null ? fact("Earned so far", `+${mask(money(progress.earned_so_far, currency))}`) : null}
          {progress.maturity_amount !== null ? fact("Pays at maturity", mask(money(progress.maturity_amount, currency))) : null}
        </View>
      ) : null}
      {progress.next_interest ? (
        <Meta>{`Next interest ${formatDate(progress.next_interest.date)}${progress.next_interest.amount !== null ? `, ${mask(money(progress.next_interest.amount, currency))}` : ""}`}</Meta>
      ) : null}
    </View>
  );
}
