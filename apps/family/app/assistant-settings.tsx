import { AssistantToggle } from "@/design/AssistantToggle";
import { LinkedApps } from "@/design/LinkedApps";
import { Screen } from "@/design/ui";

/** What FamilyAI may do, on one page. FamilyAI's own settings open it too. */
export default function AssistantSettingsScreen() {
  return (
    <Screen back title="FamilyAI">
      <AssistantToggle />
      <LinkedApps />
    </Screen>
  );
}
