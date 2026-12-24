import { createContext, useContext } from "react";

/** The params of a record shown in a tablet's right-hand pane (Batch 13.3); null everywhere else. */
export const PaneContext = createContext<Record<string, string> | null>(null);

/** True inside the right-hand pane: the screen drops its back arrow, the list is right there. */
export function useInPane() {
  return useContext(PaneContext) !== null;
}
