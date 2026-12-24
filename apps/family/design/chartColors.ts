import { themes, type ThemeTokens } from "./tokens";

/**
 * Chart series colours, the same as the console's --series-N. Each set was checked for colour-blind
 * separation and 3:1 contrast on its own surface: light and gray share the darker set, dark has its own steps.
 */
const LIGHT = ["#2E7D4F", "#2F6DB5", "#D0582E", "#109778", "#8256CC", "#C23E7F"];
const DARK = ["#46A673", "#4A8BE0", "#E06C3A", "#1FAE8A", "#9B7CEB", "#E0609B"];

export function chartColors(colors: ThemeTokens) {
  const dark = colors.surface === themes.dark.surface;
  return {
    series: dark ? DARK : LIGHT,
    grid: dark ? "#2A2A2A" : "#E7E7E4",
    wash: dark ? "rgba(255,255,255,0.08)" : "rgba(11,11,11,0.06)",
    other: colors["text-muted"],
    // Money in green, money out red; checked against each surface (the legend and labels name them too).
    moneyIn: dark ? "#127B3B" : "#0F6B35",
    moneyOut: dark ? "#EC7062" : "#EE6A5C",
  };
}
