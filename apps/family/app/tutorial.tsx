import { useMemo } from "react";
import { Screen, Skeleton } from "@/design/ui";
import { GuideList } from "@/design/GuideList";
import { useApi } from "@/lib/useApi";
import { buildCan } from "@/lib/tour";
import { FAMILY_TOURS } from "@/lib/tourSteps";
import { OFFICER_CODES } from "@/lib/officer";

/** How to do each thing this person can do, shown button by button on the real screens. */
export default function TutorialScreen() {
  const me = useApi<{ permissions: string[]; adult?: boolean }>("/authz/me/");
  const can = useMemo(() => buildCan(me.data, OFFICER_CODES), [me.data]);
  return (
    <Screen back title="Tutorial">
      {me.loading ? <Skeleton rows={5} /> : <GuideList tours={FAMILY_TOURS} can={can} path="/tutorial" />}
    </Screen>
  );
}
