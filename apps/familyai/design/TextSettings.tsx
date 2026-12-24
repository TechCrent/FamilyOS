import { useState } from "react";
import { PermissionsAndroid, View } from "react-native";
import { LinkButton, Meta, PrimaryButton, Rows, Row, SectionHead, TextField, useToast } from "./ui";
import { AccessPage, Fact, fixPermission, usePermission } from "./SettingsKit";
import { allowTexts, textsAvailable, useTextPrefs } from "@/lib/textsPhone";

const hasPermission = () => PermissionsAndroid.check(PermissionsAndroid.PERMISSIONS.READ_SMS);

/** Settings, "Your texts" (stage 7a): off until turned on; blocked senders are never read. */
export function TextSettings() {
  const { prefs, setPrefs } = useTextPrefs();
  const toast = useToast();
  const [sender, setSender] = useState("");
  const perm = usePermission(hasPermission);
  if (!prefs || !textsAvailable()) return null;

  async function turn(on: boolean) {
    if (on && !(await allowTexts())) toast("Android hasn't allowed this.");
    await setPrefs({ ...prefs!, enabled: on });
    perm.look();
  }

  async function block() {
    const name = sender.trim();
    if (!name || prefs!.blocked.some((b) => b.toLowerCase() === name.toLowerCase())) return;
    await setPrefs({ ...prefs!, blocked: [...prefs!.blocked, name].slice(0, 50) });
    setSender("");
  }

  return (
    <AccessPage label="Read my texts" short="Answers questions from your texts." on={prefs.enabled} onChange={(on) => void turn(on)}
      blocked={!perm.granted} onFix={() => void fixPermission(allowTexts, perm.look)}
      more={<>
        <Fact>Only the dates a question needs, up to three months back.</Fact>
        <Fact>Codes and PINs never leave the phone.</Fact>
        <Fact>Texts aren&apos;t kept. Answers show which texts they used.</Fact>
      </>}>
      <SectionHead title="Never read" />
      <TextField label="Never read texts from" value={sender} onChangeText={setSender} maxLength={60}
        hint="The sender's name or number as it shows in Messages." />
      <PrimaryButton label="Add" disabled={!sender.trim()} onPress={() => void block()} />
      {prefs.blocked.length ? (
        <View style={{ gap: 8 }}>
          <Rows>
            {prefs.blocked.map((b) => (
              <Row key={b} title={b} meta="Tap to read again"
                onPress={() => void setPrefs({ ...prefs, blocked: prefs.blocked.filter((x) => x !== b) }).then(() => toast(`${b} can be read again.`))} />
            ))}
          </Rows>
        </View>
      ) : <Meta>No one blocked.</Meta>}
      <LinkButton label="Turn off" danger onPress={() => void turn(false)} />
    </AccessPage>
  );
}
