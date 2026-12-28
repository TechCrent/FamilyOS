import { useRef, useState } from "react";
import { Linking, View } from "react-native";
import { CalendarCheck, CalendarClock } from "lucide-react-native";
import { StepUpSheet } from "@/design/StepUpSheet";
import { Appear } from "@/design/Motion";
import { ActionSheet, Body, ErrorNote, Meta, PrimaryButton, Row, Rows, SecondaryButton, SectionHead, useToast } from "@/design/ui";
import { errorText, type ApiFailure } from "@/lib/api";
import { PENDING_CODE, destinationWords, stateWords, type GoogleStart, type GoogleStatus } from "@/lib/googleCalendar";
import { formatRelative } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

/**
 * "Google Calendar": the optional two-way link, beside the read-only calendar links. It shows nothing at all until the
 * server has a Google client, and stays off until the person chooses it. Google opens in the phone's browser; coming back
 * to the app finishes the connection (the app holds the secret that proves it started it).
 */
export function GoogleCalendarPart() {
  const { call } = useSession();
  const toast = useToast();
  const status = useApi<GoogleStatus>("/calendar/google/");
  const claim = useRef<string | null>(null);
  const [waiting, setWaiting] = useState(false);
  const [working, setWorking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const [choosing, setChoosing] = useState(false);
  const [leaving, setLeaving] = useState(false);

  // Coming back from Google: try to finish. Not finished yet just keeps waiting.
  useRefocus(() => {
    if (claim.current) void finish(false);
    else void status.reload();
  });

  const data = status.data;
  if (!data || !data.available) return null;

  async function connect() {
    setProblem(null);
    setWorking(true);
    try {
      const started = await call<GoogleStart>("/calendar/google/start/", { method: "POST" });
      claim.current = started.claim;
      setWaiting(true);
      await Linking.openURL(started.url);
    } catch (err) {
      if ((err as ApiFailure).code === "step_up_required") setAsking(true);
      else setProblem(errorText(err, "Could not start. Try again."));
    } finally {
      setWorking(false);
    }
  }

  async function finish(loud: boolean) {
    if (!claim.current) return;
    setWorking(true);
    try {
      await call("/calendar/google/claim/", { method: "POST", body: JSON.stringify({ claim: claim.current }) });
      claim.current = null;
      setWaiting(false);
      setProblem(null);
      toast("Google Calendar connected");
      void status.reload();
    } catch (err) {
      if ((err as ApiFailure).code === PENDING_CODE) {
        if (loud) setProblem("Not finished yet. Finish in Google, then come back.");
        return;
      }
      claim.current = null;
      setWaiting(false);
      setProblem(errorText(err, "That did not work. Try again."));
    } finally {
      setWorking(false);
    }
  }

  async function act(path: string, init: RequestInit, done: string, failed: string) {
    try {
      await call(path, init);
      toast(done);
      void status.reload();
    } catch (err) {
      toast(errorText(err, failed));
    }
  }

  const on = data.state !== "off";
  return (
    <Appear style={{ marginTop: 20 }}>
      <SectionHead title="Google Calendar" />
      {!on ? (
        <View style={{ gap: 10 }}>
          <Meta>Keep your family calendar and your Google Calendar in step, both ways.</Meta>
          {waiting ? (
            <>
              <Body>Finish in Google, then come back here.</Body>
              <PrimaryButton label="I have finished" busy={working} onPress={() => void finish(true)} />
              <SecondaryButton label="Open Google again" onPress={() => void connect()} />
            </>
          ) : (
            <PrimaryButton label="Connect Google Calendar" busy={working} onPress={() => void connect()} />
          )}
          {problem ? <ErrorNote message={problem} /> : null}
        </View>
      ) : (
        <View style={{ gap: 10 }}>
          <Rows>
            <Row icon={data.state === "on" ? CalendarCheck : CalendarClock} title={data.state === "on" ? "Connected" : "Connect again"}
              meta={stateWords(data, formatRelative)} arrow={false}
              {...(data.state === "needs_reconnect" ? { onPress: () => void connect() } : {})} />
            {data.state === "on" ? (
              <Row icon={CalendarClock} title="New Google events go to" meta={destinationWords(data.default_calendar)} onPress={() => setChoosing(true)} />
            ) : null}
          </Rows>
          {data.state === "needs_reconnect" ? (
            <>
              <Meta>Google needs your permission again.</Meta>
              {waiting ? <PrimaryButton label="I have finished" busy={working} onPress={() => void finish(true)} />
                : <PrimaryButton label="Connect again" busy={working} onPress={() => void connect()} />}
            </>
          ) : (
            <View>
              <SecondaryButton label="Sync now" onPress={() => void act("/calendar/google/sync/", { method: "POST" }, "Syncing", "Could not sync. Try again.")} />
            </View>
          )}
          <SecondaryButton label="Disconnect" danger onPress={() => setLeaving(true)} />
          {problem ? <ErrorNote message={problem} /> : null}
        </View>
      )}

      <ActionSheet open={choosing} title="New Google events go to" onClose={() => setChoosing(false)}
        actions={[
          { label: "My personal calendar", onPress: () => void act("/calendar/google/", { method: "PATCH", body: JSON.stringify({ default_calendar: null }) }, "Saved", "Could not save.") },
          ...data.calendars.map((c) => ({ label: c.name, onPress: () => void act("/calendar/google/", { method: "PATCH", body: JSON.stringify({ default_calendar: c.id }) }, "Saved", "Could not save.") })),
        ]} />

      <ActionSheet open={leaving} title="Disconnect Google Calendar?" onClose={() => setLeaving(false)}
        actions={[
          { label: "Disconnect", destructive: true, onPress: () => void act("/calendar/google/", { method: "DELETE" }, "Disconnected", "Could not disconnect. Try again.") },
          { label: "Disconnect and delete the Google calendar", destructive: true, onPress: () => void act("/calendar/google/?remove_calendar=true", { method: "DELETE" }, "Disconnected", "Could not disconnect. Try again.") },
        ]} />

      <StepUpSheet open={asking} onClose={() => setAsking(false)} onDone={() => { setAsking(false); return connect(); }} />
    </Appear>
  );
}
