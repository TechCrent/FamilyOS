import { useEffect, useMemo, useState } from "react";
import { View } from "react-native";
import { groupApps } from "@/lib/notifications";
import { notificationsAvailable, useNotificationPrefs } from "@/lib/notificationsPhone";
import { PhoneActions } from "@/modules/phone-actions";
import { Group, LinkButton, Meta, SectionHead, Skeleton, TextField, ToggleRow, useToast } from "./ui";
import { AccessPage, Fact } from "./SettingsKit";

/** Settings, "Your notifications" (stage 7a, part 2): off until turned on here and in Android; the person picks the apps. */
export function NotificationSettings() {
  const { prefs, access, installed, loadApps, save, turn } = useNotificationPrefs();
  const toast = useToast();
  const [find, setFind] = useState("");
  const [others, setOthers] = useState(false);
  const on = Boolean(prefs?.enabled);
  useEffect(() => {
    if (on && !installed) void loadApps();
  }, [installed, loadApps, on]);
  const word = find.trim().toLowerCase();
  const groups = useMemo(() => groupApps((installed || []).filter((a) => a.name.toLowerCase().includes(word))), [installed, word]);
  if (!prefs || !notificationsAvailable()) return null;
  const picked = prefs.apps;

  async function openAndroid() {
    try {
      await PhoneActions!.openNotificationAccess();
    } catch {
      toast("Android's notification access settings didn't open.");
    }
  }
  const set = (pkgs: string[], yes: boolean) => {
    const next = new Set(picked);
    pkgs.forEach((p) => (yes ? next.add(p) : next.delete(p)));
    void save(true, [...next]);
  };

  return (
    <AccessPage label="Read my notifications" short="Answers questions from your notifications." on={on} onChange={(v) => void turn(v)}
      blocked={!access} onFix={() => void openAndroid()} fixLabel="Open Android's settings"
      more={<>
        <Fact>Notifications from the apps you pick are kept on this phone for 24 hours and used only when you ask.</Fact>
        <Fact>Codes and passwords are never kept.</Fact>
        <Fact>Allowing it here also lets FamilyAI answer a message from its notification when you ask.</Fact>
      </>}>
      <View style={{ gap: 8 }}>
          <SectionHead title="Apps it may read" aside={picked.length} />
          {!installed ? <Skeleton rows={4} /> : (
            <>
              <TextField label="Find an app" value={find} onChangeText={setFind} maxLength={40} autoCorrect={false} />
              {groups.length ? null : <Meta style={{ paddingHorizontal: 16 }}>No app by that name.</Meta>}
              {groups.map((g) => {
                // The long tail of other apps stays folded until asked for; those already on always show.
                const folded = g.id === "other" && !others && !word;
                const apps = folded ? g.apps.filter((a) => picked.includes(a.pkg)) : g.apps;
                const all = g.apps.every((a) => picked.includes(a.pkg));
                return (
                  <View key={g.id}>
                    <SectionHead title={g.title}
                      action={folded || word || g.apps.length < 2 ? undefined : { label: all ? "None" : "All", onPress: () => set(g.apps.map((a) => a.pkg), !all) }} />
                    {apps.length ? (
                      <Group>
                        {apps.map((a) => <ToggleRow key={a.pkg} label={a.name} value={picked.includes(a.pkg)} onChange={(v) => set([a.pkg], v)} />)}
                      </Group>
                    ) : null}
                    {folded && apps.length < g.apps.length ? <LinkButton label={`Show ${g.apps.length - apps.length} more`} onPress={() => setOthers(true)} /> : null}
                  </View>
                );
              })}
            </>
          )}
      </View>
    </AccessPage>
  );
}
