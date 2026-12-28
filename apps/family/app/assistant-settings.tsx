import { Redirect } from "expo-router";

/** FamilyAI opens its settings by this address. They are on its page in More now. */
export default function AssistantSettingsScreen() {
  return <Redirect href="/ai" />;
}
