// The phone's id for the server's one-app-per-phone check: the family app and Family Circle
// are signed with the same key, so Android gives both the same id. Sent only on sign-in requests; the server keeps
// only its hash. Empty on other platforms.
import * as Application from "expo-application";
import { Platform } from "react-native";

let cached: string | undefined;

export function phoneId(): string {
  if (cached === undefined) {
    try {
      cached = Platform.OS === "android" ? Application.getAndroidId() || "" : "";
    } catch {
      cached = "";
    }
  }
  return cached;
}
