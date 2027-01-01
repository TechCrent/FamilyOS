import { useState } from "react";
import { router } from "expo-router";
import { Bell } from "lucide-react-native";
import { errorText } from "@/lib/api";
import { canNotify, onIPhone, turnBrowserNoticesOn } from "@/lib/browserNotices.web";
import { browserOffer } from "@/lib/browserNoticesLogic";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";
import { Row, Rows, useToast } from "./ui";

/** On Home while notices from this browser are off. It leaves once they are on. */
export function NoticesOnHome() {
  const { call } = useSession();
  const toast = useToast();
  const state = useApi<{ key: string; on: boolean }>("/family-web/push/");
  const [done, setDone] = useState(false);
  useRefocus(() => void Promise.resolve(state.reload()).then(() => setDone(false)));
  if (!state.data || done) return null;
  const { key, on } = state.data;
  const offer = browserOffer({ key, on, canNotify: canNotify(), iPhone: onIPhone() });
  if (!offer) return null;

  async function turnOn() {
    try {
      if (!(await turnBrowserNoticesOn(call, key))) return toast("Notices aren't allowed. Allow them in the browser's settings.");
      setDone(true);
      toast("Notices are on");
    } catch (err) {
      toast(err instanceof DOMException ? "This browser couldn't switch notices on." : errorText(err));
    }
  }

  return (
    <Rows>
      {offer === "steps"
        ? <Row icon={Bell} title="Turn on notices" meta="Add the app to your home screen first" onPress={() => router.push("/me")} />
        : <Row icon={Bell} title="Turn on notices" meta="Be told even when this page is closed" onPress={() => void turnOn()} />}
    </Rows>
  );
}
