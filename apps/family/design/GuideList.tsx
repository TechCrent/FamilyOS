/**
 * The Tutorial page's list (a copy lives in each phone app): search for something to do, or open an area to see its
 * guides. Each guide runs on the real screens. The open area is remembered, so ending a guide comes back to it.
 */
import { useMemo, useState } from "react";
import { Text, View } from "react-native";
import { ChevronDown, CirclePlay } from "lucide-react-native";
import { searchGuides, visibleTours, type Guide, type Tour } from "@/lib/tour";
import { FONT } from "./fonts";
import { Appear, Tap } from "./Motion";
import { useTheme } from "./theme";
import { useTour } from "./Tour";
import { Empty, greenText, Row, Rows, TextField, type Icon } from "./ui";

let lastOpen: string | null = null;

export function GuideList({ tours, can, path }: { tours: readonly Tour<Icon>[]; can: ReadonlySet<string>; path: string }) {
  const tour = useTour();
  const [open, setOpen] = useState(lastOpen);
  const [query, setQuery] = useState("");
  const areas = useMemo(() => visibleTours(tours, can), [tours, can]);
  const found = useMemo(() => searchGuides(areas, query), [areas, query]);
  const run = (guide: Guide) => tour.start(guide.steps, can, path);
  const toggle = (id: string) => {
    lastOpen = open === id ? null : id;
    setOpen(lastOpen);
  };
  return (
    <View style={{ gap: 10 }}>
      <TextField label="What do you want to do?" value={query} onChangeText={setQuery} placeholder="Try “add a person” or “photo”" autoCorrect={false} returnKeyType="search" />
      {query.trim() ? (
        found.length ? (
          <Rows>
            {found.map(({ tour: area, guide }) => <Row key={`${area.id}.${guide.id}`} icon={area.icon} title={guide.title} meta={area.label} onPress={() => run(guide)} />)}
          </Rows>
        ) : <Empty>Nothing matches. Try another word.</Empty>
      ) : areas.map((area) => <Area key={area.id} area={area} open={open === area.id} onToggle={() => toggle(area.id)} onRun={run} />)}
    </View>
  );
}

function Area({ area, open, onToggle, onRun }: { area: Tour<Icon>; open: boolean; onToggle: () => void; onRun: (guide: Guide) => void }) {
  const { colors } = useTheme();
  const I = area.icon;
  return (
    <View style={{ borderRadius: 18, backgroundColor: colors.surface, borderWidth: 1, borderColor: open ? colors.border : colors.surface, overflow: "hidden" }}>
      <Tap accessibilityRole="button" accessibilityLabel={`${area.label}. ${area.meta}`} accessibilityState={{ expanded: open }} onPress={onToggle} to={0.985}
        style={{ flexDirection: "row", alignItems: "center", gap: 12, minHeight: 62, paddingVertical: 11, paddingHorizontal: 14 }}>
        <View style={{ width: 36, height: 36, borderRadius: 11, backgroundColor: colors["surface-2"], alignItems: "center", justifyContent: "center" }}>
          <I size={19} color={greenText(colors)} strokeWidth={1.75} />
        </View>
        <View style={{ flex: 1 }}>
          <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 15, lineHeight: 21 }}>{area.label}</Text>
          {area.meta ? <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 13, lineHeight: 18 }}>{area.meta}</Text> : null}
        </View>
        <View style={{ transform: [{ rotate: open ? "180deg" : "0deg" }] }}><ChevronDown size={18} color={colors["text-muted"]} strokeWidth={1.75} /></View>
      </Tap>
      {open ? area.guides.map((guide, i) => (
        <Appear key={guide.id} index={i}>
          <Tap accessibilityRole="button" accessibilityLabel={guide.title} onPress={() => onRun(guide)} to={0.985}
            style={{ flexDirection: "row", alignItems: "center", gap: 12, minHeight: 50, paddingVertical: 8, paddingLeft: 23, paddingRight: 14, borderTopWidth: 1, borderTopColor: colors.border }}
            pressedStyle={{ backgroundColor: colors["surface-2"] }}>
            <CirclePlay size={19} color={greenText(colors)} strokeWidth={1.75} />
            <Text style={{ flex: 1, color: colors.text, fontFamily: FONT.body, fontSize: 15, lineHeight: 21 }}>{guide.title}</Text>
          </Tap>
        </Appear>
      )) : null}
    </View>
  );
}
