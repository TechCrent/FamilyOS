import { router } from "expo-router";
import { Body, PrimaryButton, Screen } from "@/design/ui";
import { View } from "react-native";

/** An address that leads nowhere, such as an old or mistyped link. */
export default function NotFound() {
  return (
    <Screen title="This page isn't here">
      <Body tone="secondary">The link may be old or mistyped.</Body>
      <View style={{ marginTop: 16 }}>
        <PrimaryButton label="Go home" onPress={() => router.replace("/home")} />
      </View>
    </Screen>
  );
}
