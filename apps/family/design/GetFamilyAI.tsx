import { useEffect, useState } from "react";
import { AppState, Linking } from "react-native";
import { useFocusEffect } from "expo-router";
import { Bot, Download } from "lucide-react-native";
import { aiAppInstalled, openAiApp } from "@/modules/familyai-link";
import { errorText } from "@/lib/api";
import { ON_WEB } from "@/lib/onWeb";
import { useSession } from "@/lib/session";
import { Row, Rows, SectionHead, useToast } from "./ui";

/** "The app" on FamilyAI's page: opens the FamilyAI app when it is on this phone, else a page to download it, made by
 *  the server for this person. That page is for FamilyAI alone, so going back returns here. */
export function GetFamilyAI() {
  const { call } = useSession();
  const toast = useToast();
  const [installed, setInstalled] = useState(() => aiAppInstalled());
  const [busy, setBusy] = useState(false);
  // Back from installing it or from the browser is not a change of screen: the app coming forward is the sign.
  useFocusEffect(() => setInstalled(aiAppInstalled()));
  useEffect(() => {
    const sub = AppState.addEventListener("change", (s) => { if (s === "active") setInstalled(aiAppInstalled()); });
    return () => sub.remove();
  }, []);
  if (ON_WEB) return null;

  async function press() {
    if (busy) return;
    if (openAiApp()) return; // whatever was last seen, it is opened if it is there now
    setBusy(true);
    try {
      const { url } = await call<{ url: string }>("/apps/familyai-link/", { method: "POST" });
      await Linking.openURL(url);
    } catch (err) {
      toast(errorText(err, "Couldn't open the download. Try again."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <SectionHead title="The app" />
      <Rows>
        <Row icon={installed ? Bot : Download} title={installed ? "Open FamilyAI" : "Get FamilyAI"}
          meta={installed ? "On this phone" : "Download it for this phone"} strong={false} onPress={() => void press()} />
      </Rows>
    </>
  );
}
