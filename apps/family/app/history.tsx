import { useEffect, useMemo, useRef, useState } from "react";
import { Text, View } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { BookOpen, Image as ImageIcon, PenLine, Plus, ScrollText } from "lucide-react-native";
import { Appear, Tap } from "@/design/Motion";
import { ChoiceSheet, type ChoiceField } from "@/design/ChoiceSheet";
import { PhotoQueue, RecordPhotoStrip, usePhotoQueue } from "@/design/RecordPhotos";
import { ServerImage } from "@/design/ServerImage";
import { useOpenDetail, withSplit } from "@/design/Split";
import ArchiveItemDetail from "@/app/archive-item/[id]";
import { useTheme } from "@/design/theme";
import { FONT } from "@/design/fonts";
import { Empty, ErrorNote, greenText, Meta, RADIUS, Rows, Row, Screen, SectionHead, Segmented, Sheet, Skeleton, TextField, useToast, Body, Title } from "@/design/ui";
import { clearParams } from "@/lib/usedParams";
import { formatDate, labelFor } from "@/lib/format";
import { itemLine, storyAbout, storyPreview, thumbOf, type ArchiveItem, type ArchiveOverview, type Story } from "@/lib/history";
import { photoPath } from "@/lib/recordPhotos";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

type Part = "stories" | "archive";

/** Family stories, told by the people who were there, and the archive of pictures and papers. */
function HistoryScreen() {
  const [part, setPart] = useState<Part>("stories");
  const stories = useApi<Story[]>("/families/accounts/");
  const [q, setQ] = useState("");
  const archive = useApi<ArchiveItem[]>(`/families/archive/${q.trim() ? `?q=${encodeURIComponent(q.trim())}` : ""}`);
  const overview = useApi<ArchiveOverview>("/families/overview/");
  useRefocus(() => { void stories.reload(); void archive.reload(); });
  // A quick action ("Tell a story") opens the form straight away.
  const { tell } = useLocalSearchParams<{ tell?: string }>();
  const [telling, setTelling] = useState(Boolean(tell));
  useEffect(() => { if (tell) clearParams({ tell: undefined }); }, [tell]);
  const [adding, setAdding] = useState(false);
  const reload = part === "stories" ? stories.refresh : archive.refresh;
  return (
    <Screen back title="Family history" lead="Stories and pictures worth keeping." onRefresh={reload} refreshing={stories.refreshing || archive.refreshing}
      action={{ icon: part === "stories" ? PenLine : Plus, label: part === "stories" ? "Tell a story" : "Add to the archive", onPress: () => (part === "stories" ? setTelling(true) : setAdding(true)) }}>
      <Segmented label="Show" value={part} onChange={setPart} options={[{ id: "stories", label: "Stories" }, { id: "archive", label: "Pictures and papers" }]} />
      <View style={{ marginTop: 14 }}>
        {part === "stories"
          ? <Stories load={stories} onTell={() => setTelling(true)} />
          : <Archive load={archive} q={q} setQ={setQ} onAdd={() => setAdding(true)} />}
      </View>
      <TellSheet open={telling} onClose={() => setTelling(false)} onDone={() => void stories.reload()} />
      <AddSheet open={adding} overview={overview.data} onClose={() => setAdding(false)} onDone={() => void archive.reload()} />
    </Screen>
  );
}

function Stories({ load, onTell }: { load: ReturnType<typeof useApi<Story[]>>; onTell: () => void }) {
  const [openId, setOpenId] = useState<string | null>(null);
  const open = (load.data || []).find((s) => s.id === openId) ?? null;
  if (load.loading) return <Skeleton rows={3} />;
  if (load.error) return <ErrorNote message={load.error} onRetry={load.refresh} />;
  const rows = load.data || [];
  if (!rows.length) return <Invite icon={BookOpen} text="No stories yet. The first one might be yours." button="Tell a story" onPress={onTell} />;
  const [lead, ...rest] = rows;
  return (
    <>
      <StoryCover story={lead} onPress={() => setOpenId(lead.id)} />
      {rest.length ? (
        <>
          <SectionHead title="More stories" aside={rest.length} />
          <Rows>
            {rest.map((s) => (
              <Row key={s.id} icon={ScrollText} leading={s.photos.length ? <StoryThumb story={s} /> : undefined} title={s.title}
                meta={[storyAbout(s) && `About ${storyAbout(s)}`, s.narrator && `Told by ${s.narrator}`].filter(Boolean).join(" · ") || storyPreview(s.text, 60)}
                onPress={() => setOpenId(s.id)} />
            ))}
          </Rows>
        </>
      ) : null}
      <StoryReader story={open} onClose={() => setOpenId(null)} onChanged={() => void load.reload()} />
    </>
  );
}

/** The newest story, large, with its first lines: it feels like opening a book. */
function StoryCover({ story, onPress }: { story: Story; onPress: () => void }) {
  const { colors } = useTheme();
  return (
    <Appear>
      <Tap accessibilityRole="button" accessibilityLabel={`Read ${story.title}`} onPress={onPress} to={0.98}
        style={{ backgroundColor: colors.surface, borderRadius: 22, padding: 20, borderWidth: 1, borderColor: colors.border }}>
        {story.photos.length ? (
          <ServerImage path={photoPath("accounts", story.id, story.photos[0].id)} resizeMode="cover" accessibilityIgnoresInvertColors
            style={{ width: "100%", aspectRatio: 16 / 9, borderRadius: 14, marginBottom: 14, backgroundColor: colors["surface-2"] }} />
        ) : null}
        <Text style={{ color: greenText(colors), fontFamily: FONT.bold, fontSize: 11, letterSpacing: 1.2 }}>{(storyAbout(story) ? `ABOUT ${storyAbout(story)}` : "A FAMILY STORY").toUpperCase()}</Text>
        <Text style={{ color: colors.text, fontFamily: FONT.serif, fontSize: 26, lineHeight: 31, marginTop: 8 }}>{story.title}</Text>
        <Text numberOfLines={5} style={{ color: colors["text-secondary"], fontFamily: FONT.body, fontSize: 16, lineHeight: 25, marginTop: 10 }}>{story.text}</Text>
        <Meta style={{ marginTop: 12 }}>{[story.narrator && `Told by ${story.narrator}`, formatDate(story.at)].filter(Boolean).join(" · ")}</Meta>
      </Tap>
    </Appear>
  );
}

/** A story's first photo, small, in place of the icon in a list. */
function StoryThumb({ story }: { story: Story }) {
  const { colors } = useTheme();
  return <ServerImage path={photoPath("accounts", story.id, story.photos[0].id)} resizeMode="cover" accessibilityIgnoresInvertColors
    style={{ width: 44, height: 44, borderRadius: 12, backgroundColor: colors["surface-2"] }} />;
}

/** One story read in full, with its photos and the notes people added to it. */
function StoryReader({ story, onClose, onChanged }: { story: Story | null; onClose: () => void; onChanged: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const [noting, setNoting] = useState(false);
  const { colors } = useTheme();
  if (!story) return null;
  return (
    <>
      <Sheet open={!noting} title={story.title} onClose={onClose}>
        <Meta>{[storyAbout(story) && `About ${storyAbout(story)}`, story.narrator && `Told by ${story.narrator}`, story.source].filter(Boolean).join(" · ")}</Meta>
        <Text selectable style={{ color: colors.text, fontFamily: FONT.body, fontSize: 17, lineHeight: 28, marginTop: 14 }}>{story.text}</Text>
        {story.photos.length || story.can_edit ? (
          <View style={{ marginTop: 16 }}><RecordPhotoStrip kind="accounts" recordId={story.id} photos={story.photos} canEdit={story.can_edit} onChanged={onChanged} /></View>
        ) : null}
        {story.notes.map((n, i) => (
          <View key={i} style={{ marginTop: 14, padding: 12, borderRadius: 14, backgroundColor: colors["surface-2"] }}>
            <Meta>{labelFor(n.kind)}{n.author ? ` · ${n.author}` : ""}</Meta>
            <Body style={{ marginTop: 4 }}>{n.text}</Body>
          </View>
        ))}
        <View style={{ marginTop: 16 }}>
          <Tap accessibilityRole="button" accessibilityLabel="Add a note" onPress={() => setNoting(true)} style={{ minHeight: 48, justifyContent: "center", alignItems: "center", borderRadius: 24, borderWidth: 1, borderColor: colors.border }}>
            <Text style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 15 }}>Add a note</Text>
          </Tap>
        </View>
      </Sheet>
      <ChoiceSheet open={noting} title="Add a note" intro="Kept next to the story, never replacing it." submitLabel="Add note" onClose={() => setNoting(false)}
        fields={[
          { name: "kind", label: "Kind of note", kind: "choice", initial: "context", options: [{ id: "context", label: "Context" }, { id: "correction", label: "Correction" }] },
          { name: "text", label: "Your note", required: true, multiline: true, check: (v) => (v.length < 5 ? "Say a little more." : null) },
        ]}
        onSubmit={async (v) => {
          await call("/families/actions/account-note/", { method: "POST", body: JSON.stringify({ id: story.id, kind: v.kind, text: v.text }) });
          toast("Note added");
          onChanged();
          onClose();
        }} />
    </>
  );
}

/** Telling a story is about someone: who first, then the story. */
function TellSheet({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const { members } = useMemberNames();
  const people = useMemo(() => (members.data || []).filter((m) => m.person_id).map((m) => ({ id: m.person_id as string, label: m.display_name })), [members.data]);
  const photos = usePhotoQueue();
  // Once the story exists, a retry only sends the photos still waiting: it is never saved twice.
  const made = useRef<string | null>(null);
  const { reset } = photos;
  useEffect(() => { if (open) { reset(); made.current = null; } }, [open, reset]);
  const fields: ChoiceField[] = [
    { name: "person_id", label: "Who is it about", kind: "choice", required: true, options: people },
    { name: "title", label: "A title", required: true },
    { name: "text", label: "The story", required: true, multiline: true, check: (v) => (v.length < 10 ? "Tell a little more." : null) },
    { name: "narrator", label: "Told by (if not you)" },
  ];
  return (
    <ChoiceSheet open={open} title="Tell a story" submitLabel="Save story" fields={fields} onClose={onClose} extra={<PhotoQueue state={photos} />}
      onSubmit={async (v) => {
        if (!made.current) {
          const out = await call<{ id: string }>("/families/actions/account-add/", { method: "POST", body: JSON.stringify({ person_id: v.person_id, title: v.title, text: v.text, narrator: v.narrator, source: "" }) });
          made.current = out.id;
          onDone();
        }
        if (!(await photos.send("accounts", made.current))) throw new Error("Your story is saved. Some photos didn't go. Try again to add them.");
        toast("Story saved");
        onDone();
      }} />
  );
}

function Archive({ load, q, setQ, onAdd }: { load: ReturnType<typeof useApi<ArchiveItem[]>>; q: string; setQ: (v: string) => void; onAdd: () => void }) {
  const open = useOpenDetail("/archive-item/[id]");
  const rows = load.data || [];
  const pictures = rows.filter((i) => thumbOf(i));
  const papers = rows.filter((i) => !thumbOf(i));
  return (
    <>
      <TextField label="Search the archive" value={q} onChangeText={setQ} placeholder="Title, caption or name" returnKeyType="search" />
      {load.loading && !load.data ? <Skeleton rows={3} /> : load.error ? <ErrorNote message={load.error} onRetry={load.refresh} /> : !rows.length ? (
        q.trim() ? <Empty icon={ImageIcon}>Nothing matches that.</Empty> : <Invite icon={ImageIcon} text="The archive is empty. Add the first picture or paper." button="Add to the archive" onPress={onAdd} />
      ) : (
        <>
          {pictures.length ? <Gallery items={pictures} open={open} /> : null}
          {papers.length ? (
            <>
              <SectionHead title={pictures.length ? "Papers and recordings" : "Archive"} aside={papers.length} />
              <Rows>
                {papers.map((i) => (
                  <Row key={i.id} icon={ScrollText} title={i.title} meta={itemLine(i, labelFor(i.category))}
                    status={i.restricted ? { label: "Restricted", tone: "neutral" } : null} onPress={() => open({ id: i.id })} />
                ))}
              </Rows>
            </>
          ) : null}
        </>
      )}
    </>
  );
}

/** Pictures two to a line; a tap opens the item. */
function Gallery({ items, open }: { items: ArchiveItem[]; open: (p: Record<string, string>) => void }) {
  const { colors } = useTheme();
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 10, marginTop: 14 }}>
      {items.map((i, n) => (
        <Appear key={i.id} index={n} style={{ width: "48%", flexGrow: 1 }}>
          <Tap accessibilityRole="imagebutton" accessibilityLabel={`${i.title}. ${itemLine(i, "Photograph")}`} to={0.97}
            onPress={() => open({ id: i.id })}
            style={{ borderRadius: RADIUS, overflow: "hidden", backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border }}>
            <ServerImage path={thumbOf(i) as string} style={{ width: "100%", aspectRatio: 1, backgroundColor: colors["surface-2"] }} resizeMode="cover" />
            <View style={{ padding: 10 }}>
              <Text numberOfLines={1} style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 14 }}>{i.title}</Text>
              <Meta>{i.people.length ? i.people.map((p) => p.name).join(", ") : itemLine(i, "")}</Meta>
            </View>
          </Tap>
        </Appear>
      ))}
    </View>
  );
}

function AddSheet({ open, overview, onClose, onDone }: { open: boolean; overview: ArchiveOverview | undefined; onClose: () => void; onDone: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const { members } = useMemberNames();
  const people = [{ id: "", label: "Nobody in particular" }, ...(members.data || []).filter((m) => m.person_id).map((m) => ({ id: m.person_id as string, label: m.display_name }))];
  const kinds = (overview?.archive_categories || ["photograph", "story", "letter"]).map((c) => ({ id: c, label: labelFor(c) }));
  const photos = usePhotoQueue();
  const made = useRef<string | null>(null);
  const { reset } = photos;
  useEffect(() => { if (open) { reset(); made.current = null; } }, [open, reset]);
  return (
    <ChoiceSheet open={open} title="Add to the archive" submitLabel="Add" onClose={onClose} extra={<PhotoQueue state={photos} />}
      fields={[
        { name: "category", label: "Kind", kind: "choice", initial: "photograph", options: kinds },
        { name: "title", label: "Title", required: true },
        { name: "description", label: "Caption", multiline: true },
        { name: "date", label: "Date", kind: "date" },
        { name: "person", label: "Who is in it", kind: "choice", options: people },
      ]}
      onSubmit={async (v) => {
        if (!made.current) {
          const item = await call<{ id: string }>("/families/actions/item-add/", { method: "POST", body: JSON.stringify({
            category: v.category, title: v.title, description: v.description, date: v.date || undefined, date_precision: "exact",
            digitisation_status: "not_applicable", people_ids: v.person ? [v.person] : [] }) });
          made.current = item.id;
          onDone();
        }
        if (!(await photos.send("archive", made.current))) throw new Error("It is saved. Some photos didn't go. Try again to add them.");
        toast("Added to the archive");
        onDone();
      }} />
  );
}

/** Nothing yet: say so and offer the next step. */
function Invite({ icon: I, text, button, onPress }: { icon: typeof BookOpen; text: string; button: string; onPress: () => void }) {
  const { colors } = useTheme();
  return (
    <Appear>
      <View style={{ alignItems: "center", paddingVertical: 36, paddingHorizontal: 20, gap: 14 }}>
        <I size={34} color={greenText(colors)} strokeWidth={1.5} />
        <Title size={20}>{text}</Title>
        <Tap accessibilityRole="button" accessibilityLabel={button} onPress={onPress} style={{ minHeight: 48, paddingHorizontal: 24, borderRadius: 24, backgroundColor: colors.text, justifyContent: "center" }}>
          <Text style={{ color: colors.bg, fontFamily: FONT.bold, fontSize: 15 }}>{button}</Text>
        </Tap>
      </View>
    </Appear>
  );
}

export default withSplit(HistoryScreen, ArchiveItemDetail, "/archive-item/[id]", "Choose a picture or paper to see it here.");
