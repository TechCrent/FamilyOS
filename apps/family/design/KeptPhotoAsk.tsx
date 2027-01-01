import { useEffect, useRef, useState } from "react";
import { Image, View } from "react-native";
import { type Href, router, useGlobalSearchParams, usePathname, useSegments } from "expo-router";
import { Body, PrimaryButton, SecondaryButton, Sheet } from "@/design/ui";
import { placeFrom } from "@/lib/comeBack";
import { dropKept, handBack, recoverPhoto, type KeptPhoto } from "@/lib/keptPhoto";
import { NOTE_KEPT_MS } from "@/lib/keptPhotoLogic";
import { clearPreviews } from "@/lib/previewFile";
import { useSession } from "@/lib/session";

/** After Android closed the app behind the camera: the photo is still here, and one tap takes it back to where it was going. */
export function KeptPhotoAsk({ ready }: { ready: boolean }) {
  const { session } = useSession();
  const [kept, setKept] = useState<KeptPhoto | null>(null);
  const user = session?.username;
  const before = useRef(user);
  const expiry = useRef<ReturnType<typeof setTimeout>>(undefined);
  const here = placeFrom(usePathname(), useSegments() as string[], useGlobalSearchParams() as Record<string, string | string[]>);
  // Only ever for the person who took it, whoever signs in next.
  const mine = kept && kept.note.user === user ? kept : null;

  // Pictures of private files don't outlive the app being closed or the person signing out.
  useEffect(() => {
    void clearPreviews();
    if (before.current && before.current !== user) {
      setKept(null);
      void dropKept();
    }
    before.current = user;
  }, [user]);

  useEffect(() => {
    if (!ready || !user) return;
    let over: ReturnType<typeof setTimeout> | undefined;
    let live = true;
    void recoverPhoto(user).then((found) => {
      if (!found || !live) return;
      setKept(found);
      // Nobody came back for it in time: it goes then, not when the app is next opened.
      over = expiry.current = setTimeout(() => { setKept(null); void dropKept(found); }, Math.max(0, found.note.at + NOTE_KEPT_MS - Date.now()));
    });
    return () => { live = false; clearTimeout(over); };
  }, [ready, user]);

  function carryOn() {
    if (!mine) return;
    clearTimeout(expiry.current);
    setKept(null);
    handBack(mine);
    if (mine.note.place && mine.note.place !== here) router.push(mine.note.place as Href);
  }
  function leave() {
    if (mine) void dropKept(mine);
    setKept(null);
  }

  return (
    <Sheet open={ready && mine !== null} title="Your photo was kept" onClose={() => setKept(null)}>
      {mine ? (
        <View style={{ gap: 12 }}>
          {mine.note.secret ? null : (
            <Image source={{ uri: mine.photo.uri }} accessibilityLabel="The photo you took" resizeMode="contain" style={{ width: "100%", height: 260, borderRadius: 16 }} />
          )}
          <Body tone="secondary">{`It was for ${mine.note.label}. Open that again and the photo is ready to add.`}</Body>
          <PrimaryButton label="Take me there" onPress={carryOn} />
          <SecondaryButton label="Don't keep it" onPress={leave} />
        </View>
      ) : null}
    </Sheet>
  );
}
