import { View } from "react-native";
import { Body, PrimaryButton, SecondaryButton, Sheet } from "./ui";

/**
 * Before the first "Save to phone" on Android: the phone asks which folder to use, and Android
 * doesn't let apps use Downloads itself, only a folder inside it.
 */
export function SaveFolderSheet({ open, onContinue, onClose }: { open: boolean; onContinue: () => void; onClose: () => void }) {
  return (
    <Sheet open={open} title="Where to keep files" onClose={onClose}>
      <Body tone="secondary" style={{ marginBottom: 8 }}>
        Next, your phone shows its Downloads folder. Android doesn't let apps save into Downloads itself, so:
      </Body>
      <Body style={{ marginBottom: 4 }}>1. Tap "Create new folder" and name it FamilyOS (or open a folder you already use).</Body>
      <Body style={{ marginBottom: 4 }}>2. Tap "Use this folder", then "Allow".</Body>
      <Body tone="secondary" style={{ marginTop: 8, marginBottom: 16 }}>You only do this once. Every file you save after that goes straight there.</Body>
      <View style={{ gap: 8 }}>
        <PrimaryButton label="Choose the folder" onPress={onContinue} />
        <SecondaryButton label="Not now" onPress={onClose} />
      </View>
    </Sheet>
  );
}
