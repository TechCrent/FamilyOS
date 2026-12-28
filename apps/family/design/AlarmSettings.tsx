import { View } from "react-native";
import { errorText } from "@/lib/api";
import { useAlarm } from "@/lib/useAlarm";
import { Appear } from "./Motion";
import { Row, Rows, SectionHead, ToggleRow, useToast } from "./ui";

/** Reminders that ring: on or off on this phone, their sound, and whether they fill the screen over other apps. */
export function AlarmSettings() {
  const { alarm, turn, chooseSound, allowCover } = useAlarm();
  const toast = useToast();
  if (!alarm) return null;
  return (
    <View>
      <SectionHead title="Alarm" />
      <ToggleRow label="Ring for reminders" value={alarm.on} onChange={turn} />
      {alarm.on ? (
        <Appear style={{ marginTop: 12 }}>
          <Rows>
            <Row title="Sound" meta={alarm.sound} onPress={() => void chooseSound().catch((err) => toast(errorText(err)))} />
            <Row title="Fill the screen while I use the phone" meta={alarm.covers ? "On" : "Off"} onPress={allowCover} />
          </Rows>
        </Appear>
      ) : null}
    </View>
  );
}
