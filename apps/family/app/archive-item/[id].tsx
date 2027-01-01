import { useState } from "react";
import { Text, View } from "react-native";
import { router } from "expo-router";
import { Appear } from "@/design/Motion";
import { ChoiceSheet } from "@/design/ChoiceSheet";
import { ReasonSheet } from "@/design/forms";
import { RecordPhotoStrip } from "@/design/RecordPhotos";
import { ServerImage } from "@/design/ServerImage";
import { useTheme } from "@/design/theme";
import { FONT } from "@/design/fonts";
import { Body, ErrorNote, Facts, Meta, PrimaryButton, Screen, SecondaryButton, Skeleton, Tag, Title, useToast } from "@/design/ui";
import { useDetailParams } from "@/design/Split";
import { formatDate, labelFor } from "@/lib/format";
import { itemWhen, pictureOf, restrictProblem, type ArchiveItem } from "@/lib/history";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

/** One archive item: its picture first, then what it is, and opening the file. */
export default function ArchiveItemScreen() {
  const { id } = useDetailParams<{ id: string }>();
  const { call } = useSession();
  const toast = useToast();
  const { colors } = useTheme();
  const item = useApi<ArchiveItem>(`/families/archive/${id}/`);
  const [renaming, setRenaming] = useState(false);
  const [restricting, setRestricting] = useState(false);
  const i = item.data;
  if (!i) return <Screen back title="Archive">{item.error ? <ErrorNote message={item.error} onRetry={item.refresh} /> : <Skeleton rows={4} />}</Screen>;
  const picture = pictureOf(i);
  const write = (action: string, body: object) => call(`/families/actions/${action}/`, { method: "POST", body: JSON.stringify({ id: i.id, ...body }) });
  return (
    <Screen name={i.title} back onRefresh={item.refresh} refreshing={item.refreshing}>
      {picture ? (
        <Appear>
          <ServerImage path={`/documents/${picture}/preview/`} accessibilityLabel={i.title} resizeMode="cover"
            style={{ width: "100%", aspectRatio: 4 / 3, borderRadius: 22, backgroundColor: colors["surface-2"] }} />
        </Appear>
      ) : null}
      <View style={{ marginTop: 14, gap: 6 }}>
        <Meta>{[labelFor(i.category), itemWhen(i)].join(" · ")}</Meta>
        <Title size={26}>{i.title}</Title>
        {i.restricted ? <Tag label={i.pending_restriction ? "Restriction requested" : "Restricted"} /> : null}
        {i.description ? <Text style={{ color: colors["text-secondary"], fontFamily: FONT.body, fontSize: 16, lineHeight: 25, marginTop: 6 }}>{i.description}</Text> : null}
      </View>
      {i.photos.length || i.can_edit ? (
        <View style={{ marginTop: 16 }}><RecordPhotoStrip kind="archive" recordId={i.id} photos={i.photos} canEdit={i.can_edit} onChanged={() => void item.reload()} /></View>
      ) : null}
      {i.has_file && i.file_available && i.document_id ? (
        <View style={{ marginTop: 16 }}>
          <PrimaryButton label="Open the file" onPress={() => router.push({ pathname: "/document/[id]", params: { id: i.document_id as string } })} />
        </View>
      ) : null}
      <View style={{ marginTop: 16 }}><Facts items={[
        ["In it", i.people.length ? i.people.map((p) => p.name).join(", ") : null],
        ["Collection", i.collection],
        ["Added by", i.contributor],
        ["Original kept", i.physical_location || null],
        ["Tags", i.tags.length ? i.tags.join(", ") : null],
        ["Date", i.date ? formatDate(i.date) : null],
      ]} /></View>
      {i.transcript ? <Body style={{ marginTop: 12 }}>{i.transcript}</Body> : null}
      <View style={{ marginTop: 18, gap: 10 }}>
        {i.can_edit ? <SecondaryButton label="Change the title" onPress={() => setRenaming(true)} /> : null}
        {!i.pending_restriction ? <SecondaryButton label="Ask to restrict" onPress={() => setRestricting(true)} /> : null}
      </View>
      <ChoiceSheet open={renaming} title="Change the title" submitLabel="Save" onClose={() => setRenaming(false)}
        fields={[{ name: "title", label: "Title", initial: i.title, required: true }]}
        onSubmit={async (v) => { await write("item-edit", { changes: { title: v.title } }); toast("Saved"); await item.reload(); }} />
      <ReasonSheet open={restricting} title="Ask to restrict" prompt="Why" submitLabel="Ask to restrict" onClose={() => setRestricting(false)}
        onSubmit={async (reason) => {
          const problem = restrictProblem(reason);
          if (problem) throw new Error(problem);
          await write("item-restrict", { reason });
          toast("Restricted while it is reviewed");
          await item.reload();
        }} />
    </Screen>
  );
}
