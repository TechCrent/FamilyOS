import { useState, type ReactNode } from "react";
import { Pressable, View } from "react-native";
import { ChevronDown, ChevronRight } from "lucide-react-native";
import { Body } from "./ui";
import { useTheme } from "./theme";
import { TourTarget } from "./Tour";

/**
 * "More options" (Batch 10.4): detailed filters, history and admin controls stay folded until asked for,
 * so each screen leads with what people use every day. Closed by default.
 */
export function MoreOptions({ children, label = "More options" }: { children: ReactNode; label?: string }) {
  const { colors } = useTheme();
  const [open, setOpen] = useState(false);
  const Chevron = open ? ChevronDown : ChevronRight;
  return (
    <View style={{ marginTop: 18 }}>
      <TourTarget id={`tap:${label}`} press={() => setOpen(!open)}>
        <Pressable accessibilityRole="button" accessibilityState={{ expanded: open }} onPress={() => setOpen(!open)}
          style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: 8, minHeight: 48, opacity: pressed ? 0.7 : 1 })}>
          <Chevron size={18} color={colors["text-muted"]} />
          <Body style={{ fontSize: 14 }}>{label}</Body>
        </Pressable>
      </TourTarget>
      {open ? <View>{children}</View> : null}
    </View>
  );
}
