/** Clears an address's one-time words (?new=1) once they are used. A moment later, because a page opened
 *  straight from its address runs this before the navigation is ready, and would show nothing at all. */
import { router } from "expo-router";

export function clearParams(params: Record<string, undefined>) {
  setTimeout(() => router.setParams(params), 0);
}
