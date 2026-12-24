import { useLocalSearchParams } from "expo-router";
import { UpdatePanel } from "@/design/UpdatePanel";
import { Screen } from "@/design/ui";

/** App update: check, then update if there is a newer version. */
export default function UpdateScreen() {
  const { check, go } = useLocalSearchParams<{ check?: string; go?: string }>();
  return <Screen back title="App update"><UpdatePanel checkNow={check === "1"} goNow={go === "1"} /></Screen>;
}
