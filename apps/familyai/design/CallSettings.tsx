import { PermissionsAndroid } from "react-native";
import { useToast } from "./ui";
import { AccessPage, Fact, fixPermission, usePermission } from "./SettingsKit";
import { allowCalls, callsAvailable, useCallsOn } from "@/lib/callsPhone";

const hasPermission = () => PermissionsAndroid.check(PermissionsAndroid.PERMISSIONS.READ_CALL_LOG);

/** Settings, "Your calls" (stage 7b): off until turned on. */
export function CallSettings() {
  const { on, setOn } = useCallsOn();
  const toast = useToast();
  const perm = usePermission(hasPermission);
  if (on === null || !callsAvailable()) return null;

  async function turn(next: boolean) {
    if (next && !(await allowCalls())) toast("Android hasn't allowed this.");
    await setOn(next);
    perm.look();
  }

  return (
    <AccessPage label="Look in my call history" short="Answers questions from your calls." on={on} onChange={(next) => void turn(next)}
      blocked={!perm.granted} onFix={() => void fixPermission(allowCalls, perm.look)}
      more={<>
        <Fact>Only the calls that match, never your whole history, up to three months back.</Fact>
        <Fact>Calls aren&apos;t kept. Answers show which calls they used.</Fact>
      </>} />
  );
}
