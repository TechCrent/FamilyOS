/**
 * Files and pictures on a vault item: the list with
 * thumbnails, adding from the camera, the gallery or the phone's files, and the viewer.
 *
 * The viewer is drawn in the vault page itself, not in a pop-up window: Android's block on
 * screenshots covers the page but not pop-up windows.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Image, Pressable, Text, View, useWindowDimensions } from "react-native";
import { FileText } from "lucide-react-native";
import * as DocumentPicker from "expo-document-picker";
import * as ImagePicker from "expo-image-picker";
import { File } from "expo-file-system/next";
import { ErrorNote, LinkButton, Meta, PrimaryButton, SecondaryButton } from "@/design/ui";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { VaultPdf } from "@/modules/vault-pdf";
import { addFile, measured, closeFile, describeFiles, formatBytes, forgetPicked, openFile, pageFolder, type PickedFile, type ServerFile, type Who } from "@/lib/vault/files";
import type { FileMeta } from "@/lib/vault/core";
import { useCamera } from "@/lib/keptPhoto";

type Call = <T>(path: string, method?: string, body?: unknown) => Promise<T>;
export type Described = { file: ServerFile; meta: FileMeta | null; thumb: string | null };

/** An item's files, and (for the owner) the ways to add more. */
export function ItemFiles({
  call,
  who,
  vaultId,
  vaultKey,
  keyVersion,
  secretId,
  readOnly,
  fileLimit,
  newId,
  onOpen,
  onChanged,
  refreshKey,
  holdLock,
}: {
  call: Call;
  who: Who;
  vaultId: string;
  vaultKey: Uint8Array;
  keyVersion: number;
  secretId: string;
  readOnly: boolean;
  fileLimit: number;
  newId: () => Promise<string>;
  onOpen: (d: Described) => void;
  onChanged: () => void;
  /** Changes when a file was removed elsewhere (the viewer), to reload the list. */
  refreshKey: number;
  /** The camera and pickers take the phone away from the app: don't lock for that. */
  holdLock: (on: boolean) => void;
}) {
  const { colors } = useTheme();
  const [files, setFiles] = useState<Described[] | null>(null);
  const [progress, setProgress] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const list = await call<ServerFile[]>(`/vaults/${vaultId}/secrets/${secretId}/files/`);
    setFiles(await describeFiles(vaultId, vaultKey, list));
  }, [call, vaultId, vaultKey, secretId]);

  useEffect(() => {
    load().catch((e: Error) => setError(e.message));
  }, [load, refreshKey]);

  async function upload(chosen: PickedFile[]) {
    setError(null);
    const picked = await measured(chosen);
    const tooBig = picked.filter((p) => p.size > fileLimit);
    for (const p of tooBig) await forgetPicked(p.uri);
    const ok = picked.filter((p) => p.size <= fileLimit);
    try {
      for (let i = 0; i < ok.length; i++) {
        const label = ok.length > 1 ? ` ${i + 1} of ${ok.length}` : "";
        setProgress(`Encrypting${label}…`);
        await addFile({
          vaultId, vaultKey, keyVersion, secretId, fileId: await newId(), picked: ok[i], who,
          onProgress: (f) => setProgress(f < 1 ? `Encrypting${label}… ${Math.round(f * 100)}%` : `Uploading${label}…`),
        });
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "The file couldn't be added.");
      for (const p of ok) await forgetPicked(p.uri);
    } finally {
      setProgress(null);
      if (tooBig.length) setError(`${tooBig.map((p) => p.name).join(", ")}: files can be up to ${formatBytes(fileLimit)}.`);
      await load().catch(() => undefined);
      onChanged();
    }
  }

  // The camera names a photo by a random code, and the photo picker often by a bare number
  // ("781.jpg"): name those by when they were added instead.
  const photoName = (a: ImagePicker.ImagePickerAsset, i: number, count: number, fromCamera: boolean) => {
    const given = a.fileName || "";
    const stem = given.replace(/\.[^.]+$/, "");
    const meaningless = !stem || /^\d+$/.test(stem) || /^[0-9a-f]{8}(-?[0-9a-f]{4}){3}-?[0-9a-f]{12}$/i.test(stem);
    if (!fromCamera && !meaningless) return given;
    const ext = given.match(/\.[a-z0-9]+$/i)?.[0] || ".jpg";
    const d = new Date();
    const two = (n: number) => String(n).padStart(2, "0");
    const when = `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())} ${two(d.getHours())}.${two(d.getMinutes())}`;
    return `Photo ${when}${count > 1 ? ` (${i + 1})` : ""}${ext}`;
  };

  const fromImages = (assets: ImagePicker.ImagePickerAsset[], fromCamera = false) =>
    assets.map((a, i) => ({
      uri: a.uri,
      name: photoName(a, i, assets.length, fromCamera),
      mime: a.mimeType || "image/jpeg",
      size: a.fileSize ?? new File(a.uri).size ?? 0,
    }));

  async function away<T>(pick: () => Promise<T>): Promise<T> {
    holdLock(true);
    try {
      return await pick();
    } finally {
      holdLock(false);
    }
  }

  // Taken just before Android closed the app: it goes in as it would have, and the plain copy is removed.
  const openCamera = useCamera(`vault:${vaultId}:${secretId}`, "your vault", (photo) => void upload(fromImages([photo as ImagePicker.ImagePickerAsset], true)), true);

  async function takePhoto() {
    const perm = await away(() => ImagePicker.requestCameraPermissionsAsync());
    if (!perm.granted) return setError("Allow the camera to take a photo for your vault.");
    const r = await away(() => openCamera({ mediaTypes: ["images"], quality: 0.85, exif: false }));
    if (!r.canceled && r.assets?.length) await upload(fromImages(r.assets, true));
  }

  async function choosePictures() {
    const r = await away(() => ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], quality: 1, exif: false, allowsMultipleSelection: true, selectionLimit: 10 }));
    if (!r.canceled && r.assets?.length) await upload(fromImages(r.assets));
  }

  async function chooseFiles() {
    const r = await away(() => DocumentPicker.getDocumentAsync({ copyToCacheDirectory: true, multiple: true }));
    if (r.canceled || !r.assets?.length) return;
    await upload(r.assets.map((a) => ({ uri: a.uri, name: a.name, mime: a.mimeType || "application/octet-stream", size: a.size ?? new File(a.uri).size ?? 0 })));
  }

  return (
    <View style={{ marginTop: 12 }}>
      <Meta>Files and pictures</Meta>
      {files === null ? <Meta style={{ marginTop: 4 }}>Loading…</Meta> : null}
      {files?.length === 0 ? <Meta style={{ marginTop: 4 }}>None yet.</Meta> : null}
      {(files || []).map((d) => (
        <Pressable
          key={d.file.id}
          accessibilityRole="button"
          accessibilityLabel={d.meta ? `Open ${d.meta.name}` : "Locked file"}
          disabled={!d.meta || !!progress}
          onPress={() => onOpen(d)}
          style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 8, opacity: pressed ? 0.6 : 1 })}
        >
          {d.thumb ? (
            <Image source={{ uri: d.thumb }} style={{ width: 48, height: 48, borderRadius: 6, backgroundColor: colors["surface-2"] }} />
          ) : (
            <View style={{ width: 48, height: 48, borderRadius: 6, backgroundColor: colors["surface-2"], alignItems: "center", justifyContent: "center" }}>
              <FileText size={22} color={colors["text-secondary"]} />
            </View>
          )}
          <View style={{ flex: 1 }}>
            <Text numberOfLines={1} style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 14 }}>{d.meta?.name || "Confirm it’s you to see this file"}</Text>
            <Meta>{formatBytes(d.meta?.size ?? d.file.size)}</Meta>
          </View>
        </Pressable>
      ))}
      {progress ? <Meta style={{ marginTop: 6 }}>{progress}</Meta> : null}
      {error ? <ErrorNote message={error} /> : null}
      {readOnly || progress ? null : (
        <View style={{ flexDirection: "row", flexWrap: "wrap", columnGap: 20 }}>
          <LinkButton label="Take a photo" onPress={() => void takePhoto().catch((e: Error) => setError(e.message))} />
          <LinkButton label="Add pictures" onPress={() => void choosePictures().catch((e: Error) => setError(e.message))} />
          <LinkButton label="Add a file" onPress={() => void chooseFiles().catch((e: Error) => setError(e.message))} />
        </View>
      )}
    </View>
  );
}

/**
 * One file, decrypted into the vault's temp folder while it's open: pictures and PDFs are shown
 * here; anything else can only be saved or shared. Closing deletes the decrypted copy.
 */
export function FileViewer({
  vaultId,
  vaultKey,
  item,
  who,
  readOnly,
  busy,
  onClose,
  onSave,
  onShare,
  onRemove,
}: {
  vaultId: string;
  vaultKey: Uint8Array;
  item: Described;
  who: Who;
  readOnly: boolean;
  busy: boolean;
  onClose: () => void;
  onSave: (uri: string, meta: FileMeta) => void;
  onShare: (uri: string, meta: FileMeta) => void;
  onRemove: () => void;
}) {
  const { colors } = useTheme();
  const { width } = useWindowDimensions();
  const meta = item.meta!;
  const [uri, setUri] = useState<string | null>(null);
  const [status, setStatus] = useState("Decrypting…");
  const [error, setError] = useState<string | null>(null);
  const [ratio, setRatio] = useState(1);
  const [pages, setPages] = useState<{ uri: string; ratio: number }[]>([]);
  const [pageCount, setPageCount] = useState(0);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const isImage = meta.mime.startsWith("image/");
  const isPdf = meta.mime === "application/pdf" || meta.name.toLowerCase().endsWith(".pdf");

  // Opened once per file: the page redraws often (the idle timer, step-up), and `who` is a new
  // object each time, so it's read from a ref rather than being a reason to decrypt again.
  const whoRef = useRef(who);
  whoRef.current = who;
  const pageWidth = useRef(width).current;

  useEffect(() => {
    let gone = false;
    setUri(null);
    setPages([]);
    setPageCount(0);
    setError(null);
    (async () => {
      try {
        const u = await openFile({ vaultId, vaultKey, file: item.file, meta, who: whoRef.current, onProgress: (f) => setStatus(`Decrypting… ${Math.round(f * 100)}%`) });
        if (gone) return;
        setUri(u);
        if (isImage) Image.getSize(u, (w, h) => !gone && setRatio(w / h), () => undefined);
        if (isPdf && VaultPdf) {
          const n = await VaultPdf.pageCount(u);
          if (gone) return;
          setPageCount(n);
          const dir = await pageFolder(item.file.id);
          const px = Math.min(2000, Math.round(pageWidth * 2));
          // One page at a time, shown as each is ready; the first 60 pages.
          for (let i = 0; i < Math.min(n, 60) && !gone; i++) {
            const out = `${dir}page-${i}.png`;
            const size = await VaultPdf.renderPage(u, i, px, out);
            if (!gone) setPages((p) => [...p, { uri: out, ratio: size.width / size.height }]);
          }
        }
      } catch (e) {
        if (!gone) setError(e instanceof Error ? e.message : "This file couldn't be opened.");
      } finally {
        if (!gone) setStatus("");
      }
    })();
    return () => {
      gone = true;
      void closeFile(item.file.id);
    };
  }, [vaultId, vaultKey, item.file, meta, isImage, isPdf, pageWidth]);

  const inner = width - 40;
  return (
    <View style={{ marginTop: 16 }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 12, marginBottom: 12 }}>
        <Text numberOfLines={2} style={{ flex: 1, color: colors.text, fontFamily: FONT.bold, fontSize: 17 }}>{meta.name}</Text>
        <SecondaryButton label="Close" onPress={onClose} />
      </View>
      <Meta style={{ marginBottom: 12 }}>{formatBytes(meta.size)}</Meta>
      {status ? <Meta>{status}</Meta> : null}
      {error ? <ErrorNote message={error} /> : null}
      {uri && isImage ? <Image source={{ uri }} style={{ width: inner, height: inner / ratio, borderRadius: 8, backgroundColor: colors["surface-2"] }} resizeMode="contain" /> : null}
      {uri && isPdf && !VaultPdf ? <Meta>This version of the app can't show PDFs. Save it to open it elsewhere.</Meta> : null}
      {pages.map((p, i) => (
        <Image key={p.uri} accessibilityLabel={`Page ${i + 1}`} source={{ uri: p.uri }} style={{ width: inner, height: inner / p.ratio, marginBottom: 8, backgroundColor: "#fff" }} />
      ))}
      {pageCount > 60 ? <Meta>Showing the first 60 of {pageCount} pages. Save it to read the rest.</Meta> : null}
      {uri && !isImage && !isPdf ? <Meta>This kind of file can’t be shown in the vault. You can save it to the phone or share it.</Meta> : null}
      {uri ? (
        <View style={{ marginTop: 16, gap: 8 }}>
          <PrimaryButton label="Save to phone" disabled={busy} onPress={() => onSave(uri, meta)} />
          <SecondaryButton label="Share" disabled={busy} onPress={() => onShare(uri, meta)} />
          <Meta>Saving or sharing asks you to confirm it’s you. The copy that leaves the vault is no longer protected by it.</Meta>
        </View>
      ) : null}
      {readOnly ? null : (
        <View style={{ marginTop: 12, alignItems: "flex-start" }}>
          <LinkButton danger label={confirmRemove ? "Tap again to remove it for good" : "Remove this file"} onPress={() => (confirmRemove ? onRemove() : setConfirmRemove(true))} />
        </View>
      )}
    </View>
  );
}
