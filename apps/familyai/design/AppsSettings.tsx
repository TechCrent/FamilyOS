import { useEffect, useMemo, useState } from "react";
import { Image, View } from "react-native";
import { Lock } from "lucide-react-native";
import { PhoneActions, type AgentApp } from "@/modules/phone-actions";
import { groupApps } from "@/lib/notifications";
import { appIsOff, appsAvailable, useAppPrefs } from "@/lib/useAppsPhone";
import { useTheme } from "./theme";
import { Group, Meta, SectionHead, Skeleton, TextField, ToggleRow, useToast } from "./ui";
import { AccessPage, Fact } from "./SettingsKit";

const ALWAYS_OFF = { money: "Money app, always off", secret: "Password app, always off" } as const;

/** Settings, "Use other apps" (stage 7c): off until turned on here and in Android's accessibility settings. Every app
 * on the phone has its own switch; money and password apps are locked off (ADR 0005 C63). */
export function AppsSettings() {
  const { prefs, setPrefs, ready } = useAppPrefs();
  const { colors } = useTheme();
  const toast = useToast();
  const [apps, setApps] = useState<AgentApp[] | null>(null);
  const [find, setFind] = useState("");
  const on = Boolean(prefs?.enabled);
  useEffect(() => {
    if (on && !apps) void PhoneActions?.appsForAgent?.().then(setApps).catch(() => toast("Your apps couldn't be listed."));
  }, [apps, on, toast]);
  const word = find.trim().toLowerCase();
  const groups = useMemo(() => {
    const shown = (apps || []).filter((a) => a.name.toLowerCase().includes(word));
    const open = groupApps(shown.filter((a) => !a.never)) as { id: string; title: string; apps: AgentApp[] }[];
    const locked = shown.filter((a) => a.never).sort((a, b) => a.name.localeCompare(b.name));
    return locked.length ? [...open, { id: "never", title: "Always off", apps: locked }] : open;
  }, [apps, word]);
  if (!prefs || !appsAvailable()) return null;

  async function openAndroid() {
    try {
      await PhoneActions!.openAgentSettings();
    } catch {
      toast("Android's accessibility settings didn't open.");
    }
  }
  const set = (some: AgentApp[], yes: boolean) => {
    const pkgs = some.map((a) => a.pkg);
    // Turning one on also clears an older typed word that covered it.
    const kept = prefs.blocked.filter((b) => !pkgs.some((p) => appIsOff(p, [b])));
    void setPrefs({ ...prefs, blocked: yes ? kept : [...kept, ...pkgs] });
  };
  const usable = (apps || []).filter((a) => !a.never && !appIsOff(a.pkg, prefs.blocked)).length;

  return (
    <AccessPage label="Tap and type in apps for me" short="Does things in your apps when you ask." on={on}
      onChange={(v) => void setPrefs({ ...prefs, enabled: v })}
      blocked={!ready} onFix={() => void openAndroid()} fixLabel="Open Android's settings"
      more={<>
        <Fact>It asks you again before anything final, like sending.</Fact>
        <Fact>Banks, money apps and password apps are always off.</Fact>
      </>}>
      <View style={{ gap: 8 }}>
          <SectionHead title="Apps it may use" aside={apps ? usable : undefined} />
          {!apps ? <Skeleton rows={5} /> : (
            <>
              <TextField label="Find an app" value={find} onChangeText={setFind} maxLength={40} autoCorrect={false} />
              {groups.length ? null : <Meta style={{ paddingHorizontal: 16 }}>No app by that name.</Meta>}
              {groups.map((g) => {
                const locked = g.id === "never";
                const all = g.apps.every((a) => !appIsOff(a.pkg, prefs.blocked));
                return (
                  <View key={g.id}>
                    <SectionHead title={g.title} action={locked || word || g.apps.length < 2 ? undefined
                      : { label: all ? "None" : "All", onPress: () => set(g.apps, !all) }} />
                    <Group>
                      {g.apps.map((a) => (
                        <ToggleRow key={a.pkg} label={a.name} disabled={locked} value={!locked && !appIsOff(a.pkg, prefs.blocked)}
                          onChange={(v) => set([a], v)} meta={a.never ? ALWAYS_OFF[a.never] : undefined}
                          leading={a.icon ? <Image source={{ uri: a.icon }} fadeDuration={0} accessibilityIgnoresInvertColors style={{ width: 34, height: 34 }} />
                            : <View style={{ width: 34, height: 34, borderRadius: 10, backgroundColor: colors.border }} />}
                          trailing={locked ? <Lock size={18} color={colors["text-muted"]} /> : undefined} />
                      ))}
                    </Group>
                  </View>
                );
              })}
            </>
          )}
      </View>
    </AccessPage>
  );
}
