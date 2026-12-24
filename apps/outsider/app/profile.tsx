import { useEffect, useState } from "react";
import { View } from "react-native";
import * as ImagePicker from "expo-image-picker";
import * as ImageManipulator from "expo-image-manipulator";
import { Camera, Trash2 } from "lucide-react-native";
import { ActionSheet, Body, ErrorNote, Facts, LinkButton, PrimaryButton, Screen, SectionHead, Skeleton, TextField, useToast } from "@/design/ui";
import { ProfilePhoto } from "@/design/ProfilePhoto";
import { apiUpload, errorText } from "@/lib/api";
import type { MyProfile } from "@/lib/circle";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

/**
 * Your profile: photo, phone and email. The server logs each change from what to what for the console; the app doesn't describe that (circle-app wording rule).
 */
export default function ProfileScreen() {
  const { call, session } = useSession();
  const toast = useToast();
  const me = useApi<MyProfile>("/circle/me/");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [saving, setSaving] = useState(false);
  const [photoBusy, setPhotoBusy] = useState(false);
  const [photoMenu, setPhotoMenu] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [photoError, setPhotoError] = useState<string | null>(null);

  useEffect(() => {
    if (me.data) {
      setPhone(me.data.phone);
      setEmail(me.data.email);
    }
  }, [me.data]);

  const changed = me.data ? phone.trim() !== me.data.phone || email.trim() !== me.data.email : false;

  async function save() {
    setSaving(true);
    setError(null);
    try {
      await call("/circle/me/", { method: "PATCH", body: JSON.stringify({ phone: phone.trim(), email: email.trim() }) });
      toast("Saved");
      await me.refresh();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSaving(false);
    }
  }

  async function choosePhoto() {
    setPhotoMenu(false);
    setPhotoError(null);
    // As the family app does: the system photo picker (no permission needed), no crop screen (some
    // phones never open it); the app crops to a square itself.
    let picked: ImagePicker.ImagePickerResult;
    try {
      picked = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], quality: 1, exif: false, allowsMultipleSelection: true, selectionLimit: 1 });
    } catch {
      setPhotoError("The photo couldn't be added. Try again.");
      return;
    }
    if (picked.canceled || !picked.assets?.[0]) {
      toast("No photo chosen");
      return;
    }
    const asset = picked.assets[0];
    setPhotoBusy(true);
    try {
      const side = Math.min(asset.width, asset.height);
      const crop = { originX: Math.floor((asset.width - side) / 2), originY: Math.floor((asset.height - side) / 2), width: side, height: side };
      // A square, small JPEG from the middle of the photo: quick to send and plenty for a profile photo.
      const small = await ImageManipulator.manipulateAsync(asset.uri, [{ crop }, { resize: { width: 512, height: 512 } }],
        { compress: 0.8, format: ImageManipulator.SaveFormat.JPEG });
      const form = new FormData();
      form.append("photo", { uri: small.uri, name: "photo.jpg", type: "image/jpeg" } as unknown as Blob);
      await apiUpload("/circle/me/photo/", form, session?.token, session?.familyGroupId);
      toast("Photo updated");
      await me.refresh();
    } catch (err) {
      // The server's own messages are plain ("A photo must be a JPEG…"); anything else stays generic.
      const code = (err as { code?: string }).code;
      setPhotoError(code === "validation_error" ? errorText(err) : "The photo couldn't be added. Try again.");
    } finally {
      setPhotoBusy(false);
    }
  }

  async function removePhoto() {
    setPhotoMenu(false);
    setPhotoBusy(true);
    try {
      await call("/circle/me/photo/", { method: "DELETE" });
      toast("Photo removed");
      await me.refresh();
    } catch (err) {
      setPhotoError(errorText(err));
    } finally {
      setPhotoBusy(false);
    }
  }

  return (
    <Screen back title="Profile" onRefresh={me.refresh} refreshing={me.refreshing}>
      {me.loading ? <Skeleton rows={3} /> : me.error ? <ErrorNote message={me.error} onRetry={me.refresh} /> : me.data ? (
        <>
          <View style={{ alignItems: "center", marginTop: 16, gap: 8 }}>
            <ProfilePhoto profile={me.data} size={104} />
            <View><LinkButton label={photoBusy ? "Saving…" : me.data.has_photo ? "Change photo" : "Add a photo"} onPress={() => (me.data?.has_photo ? setPhotoMenu(true) : void choosePhoto())} /></View>
          </View>
          {photoError ? <View style={{ marginTop: 8 }}><ErrorNote message={photoError} /></View> : null}

          <SectionHead title="About you" />
          <Facts items={[
            ["Name", me.data.name],
            ["Username", `@${me.data.username}`],
          ]} />

          <SectionHead title="How to reach you" />
          <TextField label="Phone" value={phone} onChangeText={setPhone} keyboardType="phone-pad" autoComplete="tel" />
          <TextField label="Email" value={email} onChangeText={setEmail} keyboardType="email-address" autoCapitalize="none" autoCorrect={false} autoComplete="email" />
          {error ? <View style={{ marginBottom: 12 }}><ErrorNote message={error} /></View> : null}
          <PrimaryButton label="Save" onPress={() => void save()} busy={saving} disabled={!changed} />
        </>
      ) : null}
      <ActionSheet
        open={photoMenu}
        title="Your photo"
        onClose={() => setPhotoMenu(false)}
        actions={[
          { label: "Choose a new photo", icon: Camera, onPress: () => void choosePhoto() },
          { label: "Remove photo", icon: Trash2, destructive: true, onPress: () => void removePhoto() },
        ]}
      />
    </Screen>
  );
}
