import { useEffect, useState, type ReactNode } from "react";
import { Pressable, Text, View } from "react-native";
import { router } from "expo-router";
import { Info } from "lucide-react-native";
import { Body, Card, Meta, PrimaryButton, Row, Rows, SecondaryButton, Sheet, StatusDot, useToast } from "./ui";
import type { AreaPage } from "./AreaBar";
import { ReasonSheet } from "./forms";
import { FONT } from "./fonts";
import { TourTarget } from "./Tour";
import { useTheme } from "./theme";
import { errorText } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { frozenWords, goesAheadLine, privacyLabel, requestActions, type PlaceFields, type PlaceInfo } from "@/lib/place";
import { useApi } from "@/lib/useApi";
import { useSession } from "@/lib/session";

/** The (i) button: opens the plain text for one kind of record, from the one list the server keeps. */
export function InfoButton({ infoKey }: { infoKey: string }) {
  const { colors } = useTheme();
  const [open, setOpen] = useState(false);
  const info = useApi<PlaceInfo[]>(open ? "/places/info/" : null);
  const item = (info.data || []).find((i) => i.key === infoKey);
  return (
    <>
      <Pressable accessibilityRole="button" accessibilityLabel="What is this?" hitSlop={10} onPress={() => setOpen(true)} style={{ padding: 6 }}>
        <Info size={20} color={colors["text-muted"]} />
      </Pressable>
      <Sheet open={open} title={item?.title || "What is this?"} onClose={() => setOpen(false)}>
        {item ? (
          <View style={{ gap: 12, paddingBottom: 8 }}>
            <Body>{item.what}</Body>
            {item.when ? <Part title="Use it when" text={item.when} /> : null}
            {item.when_not ? <Part title="Don't use it when" text={item.when_not} /> : null}
            {item.example ? <Part title="For example" text={item.example} /> : null}
          </View>
        ) : <Body tone="secondary">{info.error ? "This could not be loaded. Try again later." : "One moment."}</Body>}
      </Sheet>
    </>
  );
}

function Part({ title, text }: { title: string; text: string }) {
  return <View style={{ gap: 2 }}><Meta>{title}</Meta><Body>{text}</Body></View>;
}

/** The first step of registering: Private or Family, each with one line and its (i). */
export function PlaceChoice({ open, noun, onPick, onClose, title }: { open: boolean; noun: "business" | "property" | "deal"; onPick: (choice: "private" | "family") => void; onClose: () => void; title?: string }) {
  return (
    <Sheet open={open} title={title || `Register a ${noun}`} onClose={onClose}>
      <Body tone="secondary" style={{ marginBottom: 12 }}>Who is it for?</Body>
      <View style={{ gap: 10, paddingBottom: 8 }}>
        <Choice title="Private" line={noun === "deal" ? "Only you and the partners you name see it." : "Only you see it. Nobody has to approve it."} infoKey={`${noun}_private`} onPress={() => onPick("private")} />
        <Choice title="Family" line={noun === "deal" ? "The family can see it. An adult approves the figures when it closes." : "The family can see it. Someone approves it first."} infoKey={`${noun}_family`} onPress={() => onPick("family")} />
      </View>
    </Sheet>
  );
}

function Choice({ title, line, infoKey, onPress }: { title: string; line: string; infoKey: string; onPress: () => void }) {
  const { colors } = useTheme();
  return (
    <Card>
      <View style={{ flexDirection: "row", alignItems: "center" }}>
        <TourTarget id={`tap:${title}`} press={onPress} style={{ flex: 1 }}>
          <Pressable accessibilityRole="button" accessibilityLabel={`${title}. ${line}`} onPress={onPress} style={{ padding: 16, gap: 4 }}>
            <Text style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 17 }}>{title}</Text>
            <Meta>{line}</Meta>
          </Pressable>
        </TourTarget>
        <InfoButton infoKey={infoKey} />
      </View>
    </Card>
  );
}

/** Under the title: the small Private or Family label, who owns it, and a frozen notice. Nothing shows from an older server. */
export function PlaceHeader({ x }: { x: PlaceFields }) {
  const label = privacyLabel(x);
  const frozen = frozenWords(x.frozen);
  const owner = x.mine ? "Yours" : x.owner_name ? `Owner: ${x.owner_name}` : null;
  return (
    <>
      {label || owner ? (
        <View style={{ flexDirection: "row", gap: 10, marginTop: 8, flexWrap: "wrap", alignItems: "center" }}>
          {label ? <StatusDot label={label} tone="neutral" /> : null}
          {owner ? <Meta>{owner}</Meta> : null}
        </View>
      ) : null}
      {frozen ? <Card style={{ marginTop: 12 }}><View style={{ padding: 14 }}><Body>{frozen}</Body></View></Card> : null}
    </>
  );
}

/**
 * What waits on this record: its state, the note, and only the actions the server offers: answer it (on the approval),
 * withdraw it, or send it again. `reload` runs after a change.
 */
export function PlaceRequestPanel({ x, reload }: { x: PlaceFields; reload: () => Promise<void> | void }) {
  const { call } = useSession();
  const toast = useToast();
  const r = x.request;
  const acts = requestActions(r);
  const [again, setAgain] = useState(false);
  const [withdrawing, setWithdrawing] = useState(false);
  if (!r || !acts) return null;
  const run = async (path: string, body: object, done: string) => {
    await call(`/places/requests/${r.id}/${path}/`, { method: "POST", body: JSON.stringify(body) });
    toast(done);
    await reload();
  };
  return (
    <>
      <Card style={{ marginTop: 16 }}>
        <View style={{ padding: 16, gap: 10 }}>
          <StatusDot label={r.status_label} tone={r.status === "sent_back" ? "warning" : "neutral"} />
          {r.note ? <Body>{r.note}</Body> : null}
          {goesAheadLine(r, formatDate) ? <Meta>{goesAheadLine(r, formatDate)}</Meta> : null}
          {acts.answerId ? <PrimaryButton label="Answer it" onPress={() => router.push({ pathname: "/approval/[id]", params: { id: acts.answerId! } })} /> : null}
          {acts.resubmit ? <PrimaryButton label="Send it again" onPress={() => setAgain(true)} /> : null}
          {acts.withdraw ? <SecondaryButton label="Take it back" onPress={() => setWithdrawing(true)} /> : null}
        </View>
      </Card>
      <ReasonSheet open={again} title="Send it again" prompt="What did you add or change?" submitLabel="Send"
        onClose={() => setAgain(false)} onSubmit={(note) => run("resubmit", { note }, "Sent again.")} />
      <ReasonSheet open={withdrawing} title="Take it back?" intro="Nothing will change." prompt="Note (optional)" required={false} submitLabel="Take it back" destructive
        onClose={() => setWithdrawing(false)} onSubmit={async () => run("withdraw", {}, "Taken back.")} />
    </>
  );
}

/** Loads a value once when a sheet opens; the error is plain words. */
export function useWhenOpen<T>(open: boolean, load: () => Promise<T>): { data: T | null; problem: string | null } {
  const [data, setData] = useState<T | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    let live = true;
    setData(null);
    setProblem(null);
    load().then((d) => live && setData(d)).catch((e) => live && setProblem(errorText(e)));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
  return { data, problem };
}

/** The bar's "More" page: the pages that did not fit, then whatever else is not needed every day. */
export function MorePage<K extends string>({ rest, onOpen, children }: { rest: AreaPage<K>[]; onOpen: (id: K) => void; children?: ReactNode }) {
  return (
    <View style={{ marginTop: 16, gap: 16 }}>
      {rest.length ? (
        <Rows>
          {rest.map((r) => <Row key={r.id} icon={r.icon} title={r.label} onPress={() => onOpen(r.id)} />)}
        </Rows>
      ) : null}
      {children}
    </View>
  );
}
