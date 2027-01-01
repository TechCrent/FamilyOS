import { useState } from "react";
import { View } from "react-native";
import { router } from "expo-router";
import * as DocumentPicker from "expo-document-picker";
import * as ImagePicker from "expo-image-picker";
import { FileText } from "lucide-react-native";
import { ON_WEB } from "@/lib/onWeb";
import { appendFile } from "@/lib/formFile";
import { Body, Chips, Empty, ErrorNote, Meta, PrimaryButton, Row, Rows, SecondaryButton, SectionHead, Segmented, Sheet, Skeleton, TextField, useToast } from "./ui";
import { apiUpload, errorText } from "@/lib/api";
import { sizeText } from "@/lib/documents";
import { extensionLabel, fileIcon } from "@/lib/fileKinds";
import { formatDate } from "@/lib/format";
import { fetchDocument, needsSaveFolder, openOrShare, saveToPhone } from "@/lib/fileSave";
import { ChosenFile, FilePreview, type PreviewFile } from "./FilePreview";
import { SaveFolderSheet } from "./SaveFolderSheet";
import { useCamera, type CameraPhoto } from "@/lib/keptPhoto";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type Linked = {
  link_id: string;
  kind: string;
  kind_label: string;
  added_by_name: string | null;
  added_at: string;
  can_unlink: boolean;
  document: { id: string; title: string; classification: string; file: { filename: string; size_bytes: number; content_type?: string } };
};
type RecordDocs = { label: string; can_add: boolean; kinds: { code: string; label: string }[]; documents: Linked[] };
type Picked = { uri: string; name: string; mimeType?: string; size?: number };

const CONFIDENTIAL = new Set(["confidential", "highly_confidential", "legally_restricted"]);

/**
 * The Documents section of a record: what's attached,
 * opened through the document's own page (open, download, versions), and adding one by photo or file.
 * The server decides who sees and who may add; this shows what it allows.
 */
export function RecordDocuments({ recordType, recordId, title = "Documents", forbiddenNote }: { recordType: string; recordId: string; title?: string; forbiddenNote?: string }) {
  const { session, call } = useSession();
  const toast = useToast();
  const path = `/documents/records/${encodeURIComponent(recordType)}/${encodeURIComponent(recordId)}/`;
  const docs = useApi<RecordDocs>(path);

  const [adding, setAdding] = useState(false);
  const [file, setFile] = useState<Picked | null>(null);
  const [docTitle, setDocTitle] = useState("");
  const [kind, setKind] = useState("");
  const [who, setWho] = useState<"record" | "private">("record");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [duplicate, setDuplicate] = useState<string | null>(null);
  const [menu, setMenu] = useState<Linked | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [getting, setGetting] = useState<"see" | "open" | "save" | null>(null);
  const [seeing, setSeeing] = useState<PreviewFile | null>(null);
  const [explain, setExplain] = useState<Linked | null>(null);

  // A photo taken just before Android closed the app opens the form again, with the photo in it.
  const openCamera = useCamera(`docs:${recordType}:${recordId}`, docs.data?.label || "this record", (photo) => {
    start();
    takeIn(photo);
  });

  // This person may not see this record's documents: nothing on a page, a short note in a sheet.
  if (docs.forbidden) return forbiddenNote ? <Body tone="secondary">{forbiddenNote}</Body> : null;
  const data = docs.data;
  const rows = data?.documents || [];

  function start() {
    setFile(null);
    setDocTitle("");
    setKind("");
    setWho("record");
    setFormError(null);
    setDuplicate(null);
    setAdding(true);
  }

  function chosen(p: Picked) {
    setFile(p);
    if (!docTitle) setDocTitle(p.name.replace(/\.[^.]+$/, ""));
    setFormError(null);
    setDuplicate(null); // a warning about the last file isn't about this one
  }

  async function takePhoto() {
    const allowed = await ImagePicker.requestCameraPermissionsAsync();
    if (!allowed.granted) {
      setFormError("The camera isn't allowed for FamilyOS. Allow it in the phone's settings, or choose a file instead.");
      return;
    }
    let res: ImagePicker.ImagePickerResult;
    try {
      res = await openCamera({ mediaTypes: ["images"], quality: 0.7, exif: false });
    } catch {
      setFormError("The camera couldn't be opened. Choose a file instead.");
      return;
    }
    if (!res.canceled && res.assets?.length) takeIn(res.assets[0]);
  }

  function takeIn(a: CameraPhoto) {
    // The camera names files with a random code; name it by the day and time instead.
    const now = new Date();
    const pad = (n: number) => String(n).padStart(2, "0");
    const stamp = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}.${pad(now.getMinutes())}`;
    chosen({ uri: a.uri, name: `Photo ${stamp}.jpg`, mimeType: a.mimeType || "image/jpeg", size: a.fileSize });
  }

  async function pickFile() {
    const res = await DocumentPicker.getDocumentAsync({ copyToCacheDirectory: true, multiple: false });
    if (res.canceled || !res.assets?.length) return;
    const a = res.assets[0];
    chosen({ uri: a.uri, name: a.name, mimeType: a.mimeType, size: a.size });
  }

  async function upload(allowDuplicate = false) {
    if (!file) return setFormError("Take a photo or choose a file first.");
    if (!kind) return setFormError("Say what kind of document it is.");
    setBusy(true);
    setFormError(null);
    try {
      const form = new FormData();
      await appendFile(form, "file", { uri: file.uri, name: file.name, type: file.mimeType || "application/octet-stream" });
      form.append("title", docTitle.trim() || file.name);
      form.append("kind", kind);
      if (who === "private") form.append("classification", "confidential");
      if (allowDuplicate) form.append("allow_duplicate", "true");
      await apiUpload(path, form, session?.token, session?.familyGroupId);
      setAdding(false);
      toast("Document added");
      void docs.reload();
    } catch (err) {
      if ((err as { code?: string }).code === "possible_duplicate") setDuplicate(errorText(err));
      else setFormError(errorText(err, "Upload failed"));
    } finally {
      setBusy(false);
    }
  }

  function open(row: Linked) {
    router.push({ pathname: "/document/[id]", params: { id: row.document.id } });
  }

  /** Save a copy on the phone, or hand it to another app; downloads are recorded on the server. */
  async function get(row: Linked, how: "see" | "open" | "save", explained = false) {
    if (how === "save" && !explained && (await needsSaveFolder())) {
      closeMenu();
      setExplain(row);
      return;
    }
    setGetting(how);
    try {
      const uri = await fetchDocument(row.document.id, row.document.file.filename, session);
      closeMenu();
      if (how === "see") setSeeing({ uri, name: row.document.file.filename, mimeType: row.document.file.content_type, size: row.document.file.size_bytes });
      else if (how === "open") await openOrShare(uri, row.document.file.content_type, row.document.title);
      else {
        const where = await saveToPhone(uri, row.document.file.filename, row.document.file.content_type, row.document.title);
        if (where) toast(`Saved to ${where}`);
      }
    } catch (err) {
      toast(errorText(err, how !== "save" ? "Couldn't open it" : "Couldn't save it"));
    } finally {
      setGetting(null);
    }
  }

  function closeMenu() {
    setMenu(null);
    setConfirming(false);
  }

  async function remove(row: Linked) {
    closeMenu();
    try {
      await call(`/documents/links/${row.link_id}/`, { method: "DELETE" });
      toast("Removed from here");
      void docs.reload();
    } catch (err) {
      toast(errorText(err, "Couldn't remove it"));
    }
  }

  return (
    <View style={{ marginTop: 8 }}>
      <SectionHead title={title} aside={rows.length || undefined} action={data?.can_add ? { label: "Add", onPress: start } : undefined} />
      {docs.error ? <ErrorNote message={docs.error} onRetry={docs.refresh} /> : null}
      {docs.loading && !data ? <Skeleton rows={2} /> : null}
      {data && !rows.length ? <Empty icon={FileText}>{data.can_add ? "Nothing attached yet. Add a photo or a file." : "Nothing attached yet."}</Empty> : null}
      {rows.length ? (
        <Rows>
          {rows.map((row) => (
            <Row
              key={row.link_id}
              icon={fileIcon(row.document.file.filename, row.document.file.content_type)}
              title={row.document.title}
              meta={[row.kind_label, extensionLabel(row.document.file.filename) || null, sizeText(row.document.file.size_bytes), formatDate(row.added_at), CONFIDENTIAL.has(row.document.classification) ? "Confidential" : null].filter(Boolean).join(" · ")}
              onPress={() => setMenu(row)}
              accessibilityLabel={`${row.document.title}, ${row.kind_label}.`}
            />
          ))}
        </Rows>
      ) : null}
      <FilePreview file={seeing} onClose={() => setSeeing(null)} />
      <SaveFolderSheet
        open={explain !== null}
        onClose={() => setExplain(null)}
        onContinue={() => { const row = explain!; setExplain(null); void get(row, "save", true); }}
      />
      <Sheet open={menu !== null} title={confirming ? "Remove from here?" : menu?.document.title || ""} onClose={closeMenu}>
        {confirming ? (
          <View style={{ gap: 8 }}>
            <Body tone="secondary" style={{ marginBottom: 8 }}>
              {`"${menu?.document.title}" stays in Documents. It's only no longer attached to ${data?.label || "this record"}.`}
            </Body>
            <SecondaryButton danger label="Remove from here" onPress={() => void remove(menu!)} />
            <SecondaryButton label="Keep it here" onPress={() => setConfirming(false)} />
          </View>
        ) : (
          <View style={{ gap: 8 }}>
            <PrimaryButton label="Preview" busy={getting === "see"} disabled={getting !== null} onPress={() => void get(menu!, "see")} />
            <SecondaryButton label={getting === "save" ? "Saving…" : ON_WEB ? "Save" : "Save to phone"} disabled={getting !== null} onPress={() => void get(menu!, "save")} />
            <SecondaryButton label={getting === "open" ? "Getting the file…" : "Open or share"} disabled={getting !== null} onPress={() => void get(menu!, "open")} />
            <SecondaryButton label="Details and versions" disabled={getting !== null} onPress={() => { const row = menu!; closeMenu(); open(row); }} />
            {menu?.can_unlink ? <SecondaryButton danger label="Remove from here" disabled={getting !== null} onPress={() => setConfirming(true)} /> : null}
          </View>
        )}
      </Sheet>

      <Sheet open={adding} title="Add a document" onClose={() => setAdding(false)}>
        <Body tone="secondary" style={{ marginBottom: 12 }}>{`It's kept in Documents and attached to ${data?.label || "this record"}.`}</Body>
        <View style={{ gap: 8, marginBottom: 12 }}>
          <SecondaryButton label="Take a photo" onPress={() => void takePhoto()} />
          <SecondaryButton label="Choose a file" onPress={() => void pickFile()} />
        </View>
        {file ? <View style={{ marginBottom: 14 }}><ChosenFile file={file} /></View> : null}
        <TextField label="Title" value={docTitle} onChangeText={setDocTitle} placeholder="For example, Land title certificate" />
        <Meta style={{ marginBottom: 2 }}>What it is</Meta>
        <Chips label="What it is" value={kind} onChange={setKind} options={(data?.kinds || []).map((k) => ({ id: k.code, label: k.label }))} />
        <Meta style={{ marginTop: 14, marginBottom: 6 }}>Who can see it</Meta>
        <Segmented
          label="Who can see it"
          value={who}
          onChange={setWho}
          options={[
            { id: "record", label: "Everyone on this" },
            { id: "private", label: "Confidential" },
          ]}
        />
        <Meta style={{ marginTop: 6, marginBottom: 12 }}>
          {who === "record" ? "Everyone who can see this record's documents." : "Only you, and people you share it with."}
        </Meta>
        {duplicate ? (
          <View style={{ gap: 8, marginBottom: 12 }}>
            <Body tone="secondary">{duplicate}</Body>
            <SecondaryButton label="Add it anyway" onPress={() => void upload(true)} disabled={busy} />
          </View>
        ) : null}
        {formError ? <Body style={{ marginBottom: 12 }} tone="danger">{formError}</Body> : null}
        <PrimaryButton label="Add document" onPress={() => void upload()} busy={busy} disabled={busy} />
      </Sheet>
    </View>
  );
}
