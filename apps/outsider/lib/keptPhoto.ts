/** Opens the camera, and hands the photo back if Android closed the app meanwhile (lib/keptPhotoLogic.ts). */
import { useEffect, useRef } from "react";
import { Platform } from "react-native";
import { useGlobalSearchParams, usePathname, useSegments } from "expo-router";
import * as FileSystem from "expo-file-system";
import * as ImageManipulator from "expo-image-manipulator";
import * as ImagePicker from "expo-image-picker";
import * as SecureStore from "expo-secure-store";
import { placeFrom } from "./comeBack";
import { belongs, newestSince, photoIn, readKept, readNote, type CameraPhoto, type KeptPhoto, type PhotoNote } from "./keptPhotoLogic";
import { useSession } from "./session";

export type { CameraPhoto, KeptPhoto } from "./keptPhotoLogic";

const NOTE_KEY = "fos.cameraNote.v1";
/** A photo found and not yet used, so its file is never forgotten about. */
const KEPT_KEY = "fos.keptPhoto.v1";
/** Where expo-image-picker has the camera write. */
const CAMERA_FOLDER = "ImagePicker/";

let waiting: KeptPhoto | null = null;
const listeners = new Set<() => void>();

const forget = () => SecureStore.deleteItemAsync(NOTE_KEY).catch(() => undefined);
const forgetKept = () => SecureStore.deleteItemAsync(KEPT_KEY).catch(() => undefined);
const deleteFile = (uri: string) => FileSystem.deleteAsync(uri, { idempotent: true }).catch(() => undefined);

/**
 * The picture the camera wrote. When Android ends the whole app, expo-image-picker loses track of it (it notes its place only when
 * a screen is closed), but the file is still there. It is saved again, which leaves out where it was taken.
 */
async function fromCameraFolder(since: number): Promise<CameraPhoto | null> {
  const folder = `${FileSystem.cacheDirectory}${CAMERA_FOLDER}`;
  const names = await FileSystem.readDirectoryAsync(folder);
  const files = (await Promise.all(names.map((name) => FileSystem.getInfoAsync(folder + name))))
    .flatMap((f) => (f.exists && !f.isDirectory ? [{ uri: f.uri, size: f.size, at: f.modificationTime * 1000 }] : []));
  const uri = newestSince(files, since - 1000); // file times are in whole seconds
  if (!uri) return null;
  const saved = await ImageManipulator.manipulateAsync(uri, [], { compress: 0.85, format: ImageManipulator.SaveFormat.JPEG });
  await deleteFile(uri);
  return { uri: saved.uri, width: saved.width, height: saved.height, mimeType: "image/jpeg", fileName: "Photo.jpg" };
}

/** The photo left from before the app was closed, for the person who took it. Offered until it is used or an hour has passed. */
export async function recoverPhoto(user: string): Promise<KeptPhoto | null> {
  if (Platform.OS !== "android" || waiting) return null;
  const earlier = readKept(await SecureStore.getItemAsync(KEPT_KEY).catch(() => null));
  if (earlier && belongs(earlier.note, user, Date.now())) return earlier;
  if (earlier) await dropKept(earlier);
  const note = readNote(await SecureStore.getItemAsync(NOTE_KEY).catch(() => null));
  if (!note) return null;
  await forget();
  const photo = photoIn(await ImagePicker.getPendingResultAsync().catch(() => null)) ?? (await fromCameraFolder(note.at).catch(() => null));
  if (!photo) return null;
  const kept = { note, photo };
  if (!belongs(note, user, Date.now())) {
    await dropKept(kept);
    return null;
  }
  await SecureStore.setItemAsync(KEPT_KEY, JSON.stringify(kept)).catch(() => undefined);
  return kept;
}

/** Deletes a kept photo, used or not. With none given, whichever one is still here: at sign-out. */
export async function dropKept(kept?: KeptPhoto): Promise<void> {
  const it = kept ?? waiting ?? readKept(await SecureStore.getItemAsync(KEPT_KEY).catch(() => null));
  waiting = null;
  await forgetKept();
  if (it) await deleteFile(it.photo.uri);
}

/** Leaves the photo for the part of the app that asked for it, which takes it when it is next on screen. */
export function handBack(kept: KeptPhoto): void {
  waiting = kept;
  listeners.forEach((tell) => tell());
}

/** `open` shows the camera; `onKept` gets a photo taken before the app was closed. `key` names this part of the app; a kept photo waits until it is `ready`. */
export function useCamera(key: string, label: string, onKept: (photo: CameraPhoto) => void, secret = false, ready = true) {
  const { session } = useSession();
  const path = usePathname();
  const segments = useSegments();
  const params = useGlobalSearchParams();
  const user = session?.username || "";
  const latest = useRef(onKept);
  latest.current = onKept;

  useEffect(() => {
    if (!ready) return;
    const look = () => {
      if (!waiting || waiting.note.key !== key || waiting.note.user !== user) return;
      if (!belongs(waiting.note, user, Date.now())) return void dropKept();
      const { photo } = waiting;
      waiting = null;
      void forgetKept();
      latest.current(photo);
    };
    look();
    listeners.add(look);
    return () => { listeners.delete(look); };
  }, [key, user, ready]);

  return async function open(options: ImagePicker.ImagePickerOptions): Promise<ImagePicker.ImagePickerResult> {
    const note: PhotoNote = { key, label, place: placeFrom(path, segments as string[], params as Record<string, string | string[]>), user, at: Date.now(), secret };
    if (Platform.OS === "android") await SecureStore.setItemAsync(NOTE_KEY, JSON.stringify(note)).catch(() => undefined);
    try {
      return await ImagePicker.launchCameraAsync(options);
    } finally {
      if (Platform.OS === "android") await forget();
    }
  };
}
