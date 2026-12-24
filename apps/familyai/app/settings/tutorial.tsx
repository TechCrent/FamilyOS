import { useMemo } from "react";
import { Screen } from "@/design/ui";
import { GuideList } from "@/design/GuideList";
import { buildCan } from "@/lib/tour";
import { AI_TOURS } from "@/lib/tourSteps";

/** How to do each thing in FamilyAI, shown button by button on the real screens. */
export default function TutorialScreen() {
  const can = useMemo(() => buildCan(null), []);
  return (
    <Screen back title="Tutorial">
      <GuideList tours={AI_TOURS} can={can} path="/settings/tutorial" />
    </Screen>
  );
}
