import { useMemo } from "react";
import { Screen, Skeleton } from "@/design/ui";
import { GuideList } from "@/design/GuideList";
import { useApi } from "@/lib/useApi";
import type { MyProfile } from "@/lib/circle";
import { CIRCLE_TOURS } from "@/lib/tourSteps";

/** How to do each thing here, shown button by button on the real screens. */
export default function TutorialScreen() {
  const me = useApi<MyProfile>("/circle/me/");
  const can = useMemo(() => new Set<string>(me.data?.messages ? ["messages"] : []), [me.data]);
  return (
    <Screen back title="Tutorial">
      {me.loading ? <Skeleton rows={4} /> : <GuideList tours={CIRCLE_TOURS} can={can} path="/tutorial" />}
    </Screen>
  );
}
