// Which phone this is ("samsung|SM-S911B"), so Devices and sessions can name it. The server turns the model number into
// the name it's sold under. Empty on iPhones, which don't say.
import { Platform } from "react-native";

type AndroidConstants = { Brand?: string; Model?: string };

export function phoneModel(): string {
  if (Platform.OS !== "android") return "";
  const { Brand = "", Model = "" } = Platform.constants as AndroidConstants;
  // A header takes plain characters only.
  return Model ? `${Brand}|${Model}`.replace(/[^\x20-\x7e]/g, "") : "";
}
