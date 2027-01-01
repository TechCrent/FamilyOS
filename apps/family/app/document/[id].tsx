import { ON_WEB } from "@/lib/onWeb";
import { AskAboutThis } from "@/design/AskAboutThis";
import { useCallback, useEffect, useState } from "react";
import { Pressable, View } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { FileText, History } from "lucide-react-native";
import { ErrorNote, Facts, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, SectionHead, Skeleton, StatusDot, Title, useToast } from "@/design/ui";
import { errorText, loadError } from "@/lib/api";
import { canOpen, sizeText, type DocDetail, type Version } from "@/lib/documents";
import { fetchDocument, needsSaveFolder, openOrShare, saveToPhone } from "@/lib/fileSave";
import { SaveFolderSheet } from "@/design/SaveFolderSheet";
import { formatDate, formatDateTime, labelFor } from "@/lib/format";
import { useMemberNames } from "@/lib/members";
import { useSession } from "@/lib/session";
import { WhoCanSee } from "@/design/WhoCanSee";
import { FilePreview, type PreviewFile } from "@/design/FilePreview";
import { ServerImage } from "@/design/ServerImage";
import { useTheme } from "@/design/theme";
import { useRecordNav } from "@/lib/navigation";
import { MoreOptions } from "@/design/MoreOptions";
import { useDetailParams } from "@/design/Split";

/** One document: what it is, its versions, and opening the file on this phone. */
export default function DocumentScreen() {
  const { id } = useDetailParams<{ id: string }>();
  const nav = useRecordNav("Document", id);
  const { call, session } = useSession();
  const { colors } = useTheme();
  const { nameOf } = useMemberNames();
  const [d, setD] = useState<DocDetail | null>(null);
  const [versions, setVersions] = useState<Version[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [opening, setOpening] = useState<"see" | "open" | "save" | null>(null);
  const [seeing, setSeeing] = useState<PreviewFile | null>(null);
  const [previewFailed, setPreviewFailed] = useState(false);
  const toast = useToast();
  const [explain, setExplain] = useState(false);

  const load = useCallback(async () => {
    try {
      const doc = await call<DocDetail>(`/documents/${id}/`);
      setD(doc);
      setVersions(await call<Version[]>(`/documents/${id}/versions/`).catch(() => []));
      setError(null);
    } catch (err) {
      setError(loadError(err, "Could not load the document"));
    }
  }, [call, id]);
  useEffect(() => {
    void load();
  }, [load]);

  async function see() {
    if (!d || opening) return;
    setOpening("see");
    setError(null);
    try {
      const uri = await fetchDocument(d.id, d.file.filename, session);
      setSeeing({ uri, name: d.file.filename, mimeType: d.file.content_type });
    } catch (err) {
      setError(errorText(err, "Could not open the file"));
    } finally {
      setOpening(null);
    }
  }

  /** Download through the same audited endpoint as the console, then open it in another app or keep a copy. */
  async function get(how: "open" | "save", explained = false) {
    if (!d) return;
    if (how === "save" && !explained && (await needsSaveFolder())) return setExplain(true);
    setOpening(how);
    setError(null);
    try {
      const uri = await fetchDocument(d.id, d.file.filename, session);
      if (how === "open") await openOrShare(uri, d.file.content_type, d.title);
      else {
        const where = await saveToPhone(uri, d.file.filename, d.file.content_type, d.title);
        if (where) toast(`Saved to ${where}`);
      }
    } catch (err) {
      setError(errorText(err, how === "open" ? "Could not open the file" : "Could not save the file"));
    } finally {
      setOpening(null);
    }
  }

  if (!d) return <Screen back pin={nav} title=" ">{error ? <ErrorNote message={error} onRetry={() => void load()} /> : <Skeleton rows={3} />}</Screen>;

  const disposed = d.status === "disposed";
  const current = versions.find((v) => v.current);

  return (
    <Screen name={d.title} back pin={nav}>
      <Title size={25}>{d.title}</Title>
      <AskAboutThis area="documents" type="Document" id={String(d.id)} />
      <View style={{ flexDirection: "row", gap: 12, marginTop: 8, flexWrap: "wrap", alignItems: "center" }}>
        <Meta>{[d.file.filename, current ? sizeText(current.size_bytes) : null].filter(Boolean).join(" · ")}</Meta>
        {d.status !== "active" ? <StatusDot label={labelFor(d.status)} tone={disposed ? "danger" : "warning"} /> : null}
        {d.legal_hold ? <StatusDot label="Legal hold" tone="warning" /> : null}
      </View>
      {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}

      {!disposed && !previewFailed && d.previewable && canOpen(d.scan_status) && /\.(pdf|jpe?g|png|gif|webp)$/i.test(d.file.filename) ? (
        <View style={{ marginTop: 16 }}>
          <Pressable onPress={() => void see()} accessibilityRole="button" accessibilityLabel={`See all of ${d.title}`}>
          <ServerImage
            path={`/documents/${d.id}/preview/`}
            accessibilityLabel={/\.pdf$/i.test(d.file.filename) ? `First page of ${d.title}` : `Preview of ${d.title}`}
            style={{ width: "100%", aspectRatio: /\.pdf$/i.test(d.file.filename) ? 0.72 : 4 / 3, borderRadius: 18,
                     borderWidth: 1, borderColor: colors.border, backgroundColor: colors["surface-2"] }}
            resizeMode="contain"
            onError={() => setPreviewFailed(true)}
          />
          </Pressable>
          {/\.pdf$/i.test(d.file.filename) ? <Meta style={{ marginTop: 6 }}>First page. Tap to read it all.</Meta> : null}
        </View>
      ) : null}

      {!disposed ? (
        <View style={{ marginTop: 18 }}>
          <View style={{ gap: 8 }}>
            <PrimaryButton
              label={opening === "save" ? "Saving…" : ON_WEB ? "Save" : "Save to phone"}
              onPress={() => void get("save")}
              busy={opening === "save"}
              disabled={!canOpen(d.scan_status) || opening !== null}
            />
            <SecondaryButton
              label={opening === "see" ? "Getting the file…" : "Preview"}
              onPress={() => void see()}
              disabled={!canOpen(d.scan_status) || opening !== null}
            />
            <SecondaryButton
              label={opening === "open" ? "Getting the file…" : "Open or share"}
              onPress={() => void get("open")}
              disabled={!canOpen(d.scan_status) || opening !== null}
            />
          </View>
          {!canOpen(d.scan_status) ? (
            <Meta style={{ marginTop: 6 }}>This file hasn't passed its safety check yet.</Meta>
          ) : null}
        </View>
      ) : (
        <Meta style={{ marginTop: 12 }}>This document was disposed of; only its disposal record remains.</Meta>
      )}

      {d.superseded_by ? (
        <View style={{ marginTop: 12 }}>
          <ErrorNote message={`Replaced by "${d.superseded_by.title}" on ${formatDate(d.superseded_by.on)}: ${d.superseded_by.reason}`} />
        </View>
      ) : null}

      <View style={{ marginTop: 18 }}><WhoCanSee type="Document" id={d.id} /></View>

      <MoreOptions>
        <SectionHead title="Details" />
        <Facts
          items={[
            ["Version", `${d.current_version}`],
            ["Kind of file", d.file.content_type || null],
            ["Keep until", d.retain_until ? formatDate(d.retain_until) : null],
          ]}
        />

        {versions.length ? (
          <>
            <SectionHead title="Versions" aside={versions.length} />
            <Rows>
              {versions.map((v) => (
                <Row
                  key={v.number}
                  icon={v.current ? FileText : History}
                  strong={v.current}
                  title={`Version ${v.number}${v.current ? " (current)" : ""}`}
                  meta={[v.summary || null, v.by ? nameOf(v.by) : null, formatDateTime(v.at), sizeText(v.size_bytes)].filter(Boolean).join(" · ")}
                />
              ))}
            </Rows>
          </>
        ) : null}
      </MoreOptions>
      <FilePreview file={seeing} onClose={() => setSeeing(null)} />
      <SaveFolderSheet open={explain} onClose={() => setExplain(false)} onContinue={() => { setExplain(false); void get("save", true); }} />
    </Screen>
  );
}
