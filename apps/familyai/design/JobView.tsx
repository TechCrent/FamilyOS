import { useState } from "react";
import { View } from "react-native";
import { errorText } from "@/lib/api";
import type { Job } from "@/lib/assistant";
import { cancelJob, follow, startJob, useJob } from "@/lib/job";
import { useSession } from "@/lib/session";
import { Voice } from "@/modules/voice";
import { LiveMark, tick } from "./anim";
import { Body, LinkButton, Meta, PrimaryButton, SecondaryButton, useToast } from "./ui";

/** Under an answer that said it would take long (ADR 0005 C69): move it to the background, wait for it here, or
 * cancel. While it runs, what it's doing. Once it's done, the answer itself follows in the chat. */
export function JobView({ job: given, onMoved }: { job: Job; onMoved?: () => void }) {
  const { call, whenUnlocked } = useSession();
  const toast = useToast();
  const following = useJob();
  const [own, setOwn] = useState<Job | null>(null);
  const [busy, setBusy] = useState(false);
  const [sure, setSure] = useState(false);
  const mine = following?.job.id === given.id ? following : null;
  const job = mine?.job ?? (given.status === "offered" || given.status === "running" ? own ?? given : given);

  async function act(what: () => Promise<Job>) {
    if (busy) return;
    setBusy(true);
    tick();
    try {
      setOwn(await what());
    } catch (err) {
      toast(errorText(err, "That didn't work. Try again."));
    } finally {
      setBusy(false);
      setSure(false);
    }
  }
  const start = (floating: boolean) => act(async () => {
    const started = await whenUnlocked(() => startJob(call, job, floating));
    if (floating && started.status === "running") onMoved?.();
    return started;
  });

  if (job.status === "offered") {
    return (
      <View style={{ gap: 10 }}>
        <PrimaryButton label="Move to background" busy={busy} onPress={() => void start(true)} />
        <View style={{ flexDirection: "row", gap: 10 }}>
          <View style={{ flex: 1 }}><SecondaryButton label="Wait here" disabled={busy} onPress={() => void start(false)} /></View>
          <View style={{ flex: 1 }}><SecondaryButton label="Cancel" disabled={busy} onPress={() => void act(() => cancelJob(call, job))} /></View>
        </View>
      </View>
    );
  }
  if (job.status === "cancelled") return <Meta>Cancelled</Meta>;
  if (job.status === "stopped") return <Body tone="secondary">{job.reason}</Body>;
  if (job.status !== "running") return null;
  return (
    <View style={{ gap: 4 }}>
      <View accessible accessibilityLiveRegion="polite" style={{ flexDirection: "row", alignItems: "center", gap: 12, minHeight: 40 }}>
        <LiveMark size={26} thinking />
        <View style={{ flex: 1 }}><Body tone="secondary">{job.note || "Working on it"}</Body></View>
      </View>
      {sure ? (
        <View style={{ flexDirection: "row", alignItems: "center", gap: 16 }}>
          <View style={{ flex: 1 }}><Body>Cancel this?</Body></View>
          <LinkButton label="Yes" danger onPress={() => void act(() => cancelJob(call, job))} />
          <LinkButton label="No" onPress={() => setSure(false)} />
        </View>
      ) : (
        <View style={{ flexDirection: "row", gap: 16 }}>
          {mine?.floating ? (
            Voice?.bubbleCanShow?.() === false ? <LinkButton label="Show it over other apps" onPress={() => Voice?.openOverlaySettings()} /> : null
          ) : <LinkButton label="Move to background" onPress={() => { follow(job, true); onMoved?.(); }} />}
          <LinkButton label="Cancel" onPress={() => setSure(true)} />
        </View>
      )}
    </View>
  );
}
