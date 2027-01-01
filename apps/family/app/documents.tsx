import { useEffect, useMemo, useState } from "react";
import { Pressable, Text, View } from "react-native";
import { useLocalSearchParams } from "expo-router";
import * as DocumentPicker from "expo-document-picker";
import { FileText, FileUp, Upload } from "lucide-react-native";
import { clearParams } from "@/lib/usedParams";
import { ON_WEB } from "@/lib/onWeb";
import { appendFile } from "@/lib/formFile";
import { Body, Card, Chips, Empty, ErrorNote, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, Segmented, Sheet, Skeleton, TextField, useToast } from "@/design/ui";
import { ChosenFile } from "@/design/FilePreview";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { apiUpload, errorText } from "@/lib/api";
import { OWNER_LABELS, sizeText, type Doc, type RecordType } from "@/lib/documents";
import { extensionLabel, fileIcon } from "@/lib/fileKinds";
import { formatDate } from "@/lib/format";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { usePaged } from "@/lib/usePaged";
import { PagedList } from "@/design/PagedList";
import { useRefocus } from "@/lib/useRefocus";
import { useOpenDetail, withSplit } from "@/design/Split";
import { TourTarget } from "@/design/Tour";
import DocumentDetail from "@/app/document/[id]";

type Whose = "all" | "personal" | "family";
type Picked = { uri: string; name: string; mimeType?: string; size?: number };

/** D11: the documents this person may see, and adding one from the phone. */
function DocumentsScreen() {
  const openDocument = useOpenDetail("/document/[id]");
  const { session } = useSession();
  const { colors } = useTheme();
  const toast = useToast();
  const { nameOf } = useMemberNames();
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [whose, setWhose] = useState<Whose>("all");
  // Attached to a kind of record, and what it is there.
  const [attachedTo, setAttachedTo] = useState("");
  const [linkKind, setLinkKind] = useState("");
  const recordTypes = useApi<RecordType[]>("/documents/record-types/");
  const chosenType = (recordTypes.data || []).find((t) => t.record_type === attachedTo);
  useEffect(() => {
    const t = setTimeout(() => setQuery(q.trim()), 300);
    return () => clearTimeout(t);
  }, [q]);
  // 10 at a time, newest first, with page numbers.
  const filters = [
    query ? `q=${encodeURIComponent(query)}` : "",
    whose !== "all" ? `owner_type=${whose}` : "",
    attachedTo ? `record_type=${encodeURIComponent(attachedTo)}` : "",
    attachedTo && linkKind ? `link_kind=${encodeURIComponent(linkKind)}` : "",
  ].filter(Boolean).join("&");
  const list = usePaged<Doc>(`/documents/${filters ? `?${filters}` : ""}`);
  const categories = useApi<{ id: string; name: string }[]>("/documents/categories/");
  useRefocus(() => void list.reload());


  // Upload.
  const [adding, setAdding] = useState(false);
  const [file, setFile] = useState<Picked | null>(null);
  const [title, setTitle] = useState("");
  const [owner, setOwner] = useState<"personal" | "family">("personal");
  const [categoryId, setCategoryId] = useState("none");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [duplicate, setDuplicate] = useState<string | null>(null);

  // A quick action (Home, search) opens this form straight away (Batch 8.1).
  const { new: askedNew } = useLocalSearchParams<{ new?: string }>();
  useEffect(() => {
    if (!askedNew) return;
    startAdd();
    // Used once: a revisit doesn't reopen it, and the next quick action does.
    clearParams({ new: undefined });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [askedNew]);

  function startAdd() {
    setFile(null);
    setTitle("");
    setOwner("personal");
    setCategoryId("none");
    setFormError(null);
    setDuplicate(null);
    setAdding(true);
  }

  async function pick() {
    const res = await DocumentPicker.getDocumentAsync({ copyToCacheDirectory: true, multiple: false });
    if (res.canceled || !res.assets?.length) return;
    const a = res.assets[0];
    setFile({ uri: a.uri, name: a.name, mimeType: a.mimeType, size: a.size });
    if (!title) setTitle(a.name.replace(/\.[^.]+$/, ""));
  }

  async function upload(allowDuplicate = false) {
    if (!file) return setFormError("Choose a file first.");
    setBusy(true);
    setFormError(null);
    try {
      // Same multipart fields as the console's upload form.
      const form = new FormData();
      await appendFile(form, "file", { uri: file.uri, name: file.name, type: file.mimeType || "application/octet-stream" });
      form.append("title", title.trim() || file.name);
      form.append("owner_type", owner);
      if (categoryId !== "none") form.append("category_id", categoryId);
      if (allowDuplicate) form.append("allow_duplicate", "true");
      const made = await apiUpload<{ id?: string }>("/documents/", form, session?.token, session?.familyGroupId);
      setAdding(false);
      toast("Document added");
      void list.reload();
      if (made?.id) openDocument({ id: made.id });
    } catch (err) {
      if ((err as { code?: string }).code === "possible_duplicate") setDuplicate(errorText(err));
      else setFormError(errorText(err, "Upload failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen back title="Documents" action={{ icon: Upload, label: "Add a document", onPress: startAdd }} onRefresh={list.refresh} refreshing={list.refreshing}>
      <View style={{ marginTop: 8 }}>
        <TextField label="Search documents" value={q} onChangeText={setQ} placeholder="Title, tag or category" returnKeyType="search" />
      </View>
      <View style={{ marginTop: -6 }}>
        <Chips label="Whose" value={whose} onChange={setWhose} options={[{ id: "all", label: "Everything I can see" }, { id: "personal", label: "Mine" }, { id: "family", label: "The family's" }]} />
      </View>
      {(recordTypes.data || []).length ? (
        <View style={{ marginTop: 10, gap: 8 }}>
          <Chips
            inlineLabel
            label="Attached to"
            value={attachedTo}
            onChange={(v) => { setAttachedTo(v); setLinkKind(""); }}
            options={[{ id: "", label: "Anything" }, ...(recordTypes.data || []).map((t) => ({ id: t.record_type, label: t.label }))]}
          />
          {chosenType ? (
            <Chips
              inlineLabel
              label="What it is"
              value={linkKind}
              onChange={setLinkKind}
              options={[{ id: "", label: "Any kind" }, ...chosenType.kinds.map((k) => ({ id: k.code, label: k.label }))]}
            />
          ) : null}
        </View>
      ) : null}
      <View style={{ marginTop: 14 }}>
        <PagedList load={list} emptyIcon={FileText} empty={query ? "No document matches that search." : "No documents you can see yet. Tap the upload button to add one."}>
          {(docs) => (
          <Rows>
            {docs.map((d) => (
              <Row
                key={d.id}
                icon={fileIcon(d.file?.filename)}
                tour="document.first" title={d.title}
                meta={[
                  d.attached?.length ? `On ${d.attached.map((a) => `${a.area.toLowerCase()} (${a.kind_label.toLowerCase()})`).join(", ")}` : d.category?.name,
                  OWNER_LABELS[d.owner_type] || d.owner_type,
                  extensionLabel(d.file?.filename) || null,
                  sizeText(d.file?.size_bytes),
                  formatDate(d.created_at),
                ].filter(Boolean).join(" · ")}
                onPress={() => openDocument({ id: d.id })}
              />
            ))}
          </Rows>
          )}
        </PagedList>
      </View>

      <Sheet open={adding} title="Add a document" onClose={() => !busy && setAdding(false)}>
        <TourTarget id="field:Choose a file"><Pressable
          accessibilityRole="button"
          accessibilityLabel={file ? `Chosen: ${file.name}. Choose another file` : "Choose a file"}
          onPress={() => void pick()}
          style={({ pressed }) => ({ borderWidth: 1.5, borderStyle: "dashed", borderColor: file ? colors.accent : colors.border, borderRadius: 14, padding: 20, alignItems: "center", gap: 6, backgroundColor: pressed ? colors["surface-2"] : "transparent", marginBottom: 16 })}
        >
          <FileUp size={26} color={colors.text} strokeWidth={1.75} />
          <Text style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 15 }} numberOfLines={1}>{file ? file.name : "Choose a file"}</Text>
          <Meta>{file ? `${sizeText(file.size)} · tap to choose another` : ON_WEB ? "From this device" : "From your phone's files, downloads or cloud"}</Meta>
        </Pressable></TourTarget>
        {file ? <View style={{ marginBottom: 16 }}><ChosenFile file={file} /></View> : null}
        <TextField label="Title" value={title} onChangeText={setTitle} placeholder="Defaults to the file name" error={formError} />
        <Meta style={{ marginBottom: 6 }}>Owned by</Meta>
        <Segmented label="Owned by" value={owner} onChange={setOwner} options={[{ id: "personal", label: "Me" }, { id: "family", label: "The family" }]} />
        {(categories.data || []).length ? (
          <>
            <Meta style={{ marginTop: 14, marginBottom: 2 }}>Category</Meta>
            <Chips label="Category" value={categoryId} onChange={setCategoryId} options={[{ id: "none", label: "None" }, ...(categories.data || []).map((c) => ({ id: c.id, label: c.name }))]} />
          </>
        ) : null}
        <View style={{ height: 16 }} />
        {duplicate ? (
          <Card style={{ marginBottom: 12 }}>
            <View style={{ padding: 14, gap: 10 }}>
              <Body tone="secondary">{duplicate}</Body>
              <SecondaryButton label="Upload it anyway" onPress={() => void upload(true)} />
            </View>
          </Card>
        ) : null}
        <PrimaryButton label={busy ? "Uploading…" : "Upload"} onPress={() => void upload(false)} busy={busy} disabled={!file} />
      </Sheet>
    </Screen>
  );
}

export default withSplit(DocumentsScreen, DocumentDetail, "/document/[id]", "Choose a document to see it here.");
