import { View } from "react-native";
import { useVoice } from "@/lib/voice";
import { useWake, wakeAvailable } from "@/lib/wake";
import { Group } from "./ui";
import { Fact, Setting } from "./SettingsKit";

/** Settings, "Buttons": press power or volume three times to open FamilyAI. */
export function WakeButtons() {
  const v = useVoice();
  const w = useWake();
  if (!wakeAvailable() || !w.prefs || !v.available) return null;
  return (
    <View style={{ gap: 14 }}>
      <Group>
        <Setting label="Press power or volume 3 times to open" value={Boolean(w.status?.buttons)} onChange={w.setButtons}
          short="Three quick presses open FamilyAI."
          more={<>
            <Fact>Works with the power button, volume up or volume down, while the phone is unlocked.</Fact>
            <Fact>Volume works while &ldquo;FamilyAI: use other apps&rdquo; is on in Android&apos;s accessibility settings.</Fact>
            <Fact>If a double press of the side button opens the camera, turn that off in Android&apos;s settings (Advanced features, Side button).</Fact>
          </>} />
      </Group>
    </View>
  );
}
