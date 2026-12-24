import { Linking } from "react-native";
import type { AnswerSuggestion, Conversation } from "./assistant";
import { webAddress } from "./webAddress";

export { webAddress };

export async function openWeb(url: string | undefined): Promise<boolean> {
  const address = webAddress(url);
  if (!address) return false;
  try {
    await Linking.openURL(address);
    return true;
  } catch {
    return false;
  }
}

/** The page the newest answer was asked to open by itself ("take me to ..."), if any. */
export function pageToGo(c: Conversation): AnswerSuggestion | undefined {
  const last = c.messages[c.messages.length - 1];
  return last?.role === "answer" ? last.suggestions.find((g) => g.area === "web" && g.go && webAddress(g.url)) : undefined;
}
