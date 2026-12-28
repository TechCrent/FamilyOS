import { useState } from "react";
import { Linking, View } from "react-native";
import * as Clipboard from "expo-clipboard";
import { CalendarCheck, CalendarSync, Link2 } from "lucide-react-native";
import { GoogleCalendarPart } from "@/design/GoogleCalendarPart";
import { StepUpSheet } from "@/design/StepUpSheet";
import { Appear, Pop } from "@/design/Motion";
import { useTheme } from "@/design/theme";
import {
  ActionSheet, Body, Empty, ErrorNote, FooterButton, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, SectionHead,
  Segmented, Sheet, Skeleton, TextField, ToggleRow, useToast,
} from "@/design/ui";
import { errorText, type ApiFailure } from "@/lib/api";
import { detailsWords, googleAddUrl, usedWords, type Feed, type MadeFeed } from "@/lib/calendarLinks";
import { formatRelative } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

type Choice = { name: string; details: "full" | "busy"; birthdays: boolean; tasks: boolean; reminders: boolean };
const FRESH: Choice = { name: "My Google Calendar", details: "full", birthdays: true, tasks: false, reminders: false };
/** What was being done when the password was asked for, so it carries on afterwards. */
type Pending = { kind: "new" } | { kind: "renew"; feed: Feed };

/** "Calendar on other apps": private links that Google Calendar, Apple Calendar and others follow by themselves. */
export default function CalendarLinksScreen() {
  const { call } = useSession();
  const { colors } = useTheme();
  const toast = useToast();
  const list = useApi<Feed[]>("/calendar/feeds/");
  useRefocus(() => void list.reload());

  const [adding, setAdding] = useState(false);
  const [choice, setChoice] = useState<Choice>(FRESH);
  const [working, setWorking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [made, setMade] = useState<MadeFeed | null>(null);
  const [menu, setMenu] = useState<Feed | null>(null);
  const [renaming, setRenaming] = useState<Feed | null>(null);
  const [newName, setNewName] = useState("");
  const [stopping, setStopping] = useState<Feed | null>(null);
  const [asking, setAsking] = useState<Pending | null>(null);

  const feeds = list.data || [];
  const busyOnly = choice.details === "busy";

  async function make(what: Pending) {
    setProblem(null);
    setWorking(true);
    try {
      const done = what.kind === "new"
        ? await call<MadeFeed>("/calendar/feeds/", { method: "POST", body: JSON.stringify({
            name: choice.name, details: choice.details, include_birthdays: choice.birthdays && !busyOnly,
            include_tasks: choice.tasks && !busyOnly, include_reminders: choice.reminders && !busyOnly }) })
        : await call<MadeFeed>(`/calendar/feeds/${what.feed.id}/renew/`, { method: "POST" });
      setAsking(null);
      setAdding(false);
      setMenu(null);
      setMade(done);
      void list.reload();
    } catch (err) {
      if ((err as ApiFailure).code === "step_up_required") setAsking(what);
      else if (what.kind === "new") setProblem(errorText(err, "Could not make the link. Try again."));
      else toast(errorText(err, "Could not make a new link. Try again."));
    } finally {
      setWorking(false);
    }
  }

  async function rename(feed: Feed) {
    try {
      await call(`/calendar/feeds/${feed.id}/`, { method: "PATCH", body: JSON.stringify({ name: newName }) });
      setRenaming(null);
      toast("Renamed");
      void list.reload();
    } catch (err) {
      toast(errorText(err, "Could not rename it."));
    }
  }

  async function stop(feed: Feed) {
    try {
      await call(`/calendar/feeds/${feed.id}/`, { method: "DELETE" });
      toast("Stopped. That link no longer works.");
      void list.reload();
    } catch (err) {
      toast(errorText(err, "Could not stop it. Try again."));
    }
  }

  const open = (url: string) => void Linking.openURL(url).catch(() => toast("No app on this phone could open it."));

  return (
    <Screen back title="Calendar on other apps" onRefresh={list.refresh} refreshing={list.refreshing}
      footer={feeds.length ? <FooterButton label="Add a link" onPress={() => { setChoice(FRESH); setProblem(null); setAdding(true); }} /> : undefined}>
      <Meta style={{ marginTop: 4, marginBottom: 8 }}>
        Show your family calendar in Google Calendar, Apple Calendar or any other calendar app. It keeps itself up to date, though some apps take a few hours to notice a change.
      </Meta>
      {list.loading ? <Skeleton rows={2} /> : list.error ? <ErrorNote message={list.error} onRetry={list.refresh} /> : feeds.length ? (
        <>
          <SectionHead title="Your links" aside={feeds.length} />
          <Rows>
            {feeds.map((feed, i) => (
              <Appear key={feed.id} index={i}>
                <Row icon={Link2} title={feed.name} meta={`${detailsWords(feed)} · ${usedWords(feed.last_used_at, formatRelative)}`} onPress={() => setMenu(feed)} />
              </Appear>
            ))}
          </Rows>
        </>
      ) : (
        <Appear>
          <Empty icon={CalendarSync}>No links yet.</Empty>
          <View style={{ marginTop: 8 }}>
            <PrimaryButton label="Add a link" onPress={() => { setChoice(FRESH); setProblem(null); setAdding(true); }} />
          </View>
        </Appear>
      )}

      <GoogleCalendarPart />

      <Sheet open={adding} title="New link" onClose={() => setAdding(false)}>
        <TextField label="Name" value={choice.name} onChangeText={(name) => setChoice({ ...choice, name })} maxLength={60} />
        <Segmented label="What to show" value={choice.details} onChange={(details) => setChoice({ ...choice, details })}
          options={[{ id: "full", label: "Full details" }, { id: "busy", label: "Busy only" }]} />
        <Meta style={{ marginTop: 6 }}>{busyOnly ? "Every event shows only as Busy." : "Events you keep private still show only as Busy."}</Meta>
        {busyOnly ? null : (
          <Appear style={{ marginTop: 8 }}>
            <ToggleRow label="Birthdays" value={choice.birthdays} onChange={(birthdays) => setChoice({ ...choice, birthdays })} />
            <ToggleRow label="My tasks with a due date" value={choice.tasks} onChange={(tasks) => setChoice({ ...choice, tasks })} />
            <ToggleRow label="My reminders from the assistant" value={choice.reminders} onChange={(reminders) => setChoice({ ...choice, reminders })} />
          </Appear>
        )}
        {problem ? <ErrorNote message={problem} /> : null}
        <View style={{ marginTop: 12 }}>
          <PrimaryButton label="Make the link" busy={working} disabled={!choice.name.trim()} onPress={() => void make({ kind: "new" })} />
        </View>
      </Sheet>

      <Sheet open={Boolean(made)} title="Your link is ready" onClose={() => setMade(null)}>
        {made ? (
          <View style={{ gap: 12 }}>
            <Pop style={{ alignSelf: "flex-start" }}><CalendarCheck size={34} color={colors.accent} /></Pop>
            <Body>Add it to the calendar app you use. You only see this link now, so add it or copy it before you close this.</Body>
            <PrimaryButton label="Add to Google Calendar" onPress={() => open(googleAddUrl(made.webcal_url))} />
            <SecondaryButton label="Add to Apple Calendar or another app" onPress={() => open(made.webcal_url)} />
            <SecondaryButton label="Copy the link" onPress={() => void Clipboard.setStringAsync(made.url).then(() => toast("Copied"))} />
            <Meta>Google only checks every few hours, and it doesn't show reminder alarms from a linked calendar. Anyone with this link can see what you chose to show, so keep it to yourself.</Meta>
          </View>
        ) : null}
      </Sheet>

      <ActionSheet open={Boolean(menu)} title={menu?.name || ""} onClose={() => setMenu(null)}
        actions={menu ? [
          { label: "Rename", onPress: () => { setNewName(menu.name); setRenaming(menu); } },
          { label: "Make a new link", hint: "The old one stops working", onPress: () => void make({ kind: "renew", feed: menu }) },
          { label: "Stop this link", destructive: true, onPress: () => setStopping(menu) },
        ] : []} />

      <Sheet open={Boolean(renaming)} title="Rename" onClose={() => setRenaming(null)}>
        <TextField label="Name" value={newName} onChangeText={setNewName} maxLength={60} autoFocus />
        <PrimaryButton label="Save" disabled={!newName.trim()} onPress={() => renaming && void rename(renaming)} />
      </Sheet>

      <ActionSheet open={Boolean(stopping)} title={stopping ? `Stop ${stopping.name}?` : ""} onClose={() => setStopping(null)}
        actions={stopping ? [{ label: "Stop it", destructive: true, onPress: () => void stop(stopping) }] : []} />

      <StepUpSheet open={Boolean(asking)} onClose={() => setAsking(null)} onDone={() => asking ? make(asking) : undefined} />
    </Screen>
  );
}
