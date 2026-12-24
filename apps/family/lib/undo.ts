import type { ToastAction } from "@/design/ui";

/**
 * "Undo" for 10 seconds after creating a task, an event or a contact (Batch 8.3). The server only accepts
 * the token from the person who created it, within the window.
 */
export function undoAction(
  call: <T>(path: string, init?: RequestInit) => Promise<T>,
  token: string | undefined,
  after: () => void,
  toast: (message: string) => void,
): ToastAction | undefined {
  if (!token) return undefined;
  return {
    label: "Undo",
    onPress: () => {
      call("/undo/", { method: "POST", body: JSON.stringify({ token }) })
        .then(() => {
          toast("Undone");
          after();
        })
        .catch((err: unknown) => toast(err instanceof Error ? err.message : "Couldn't undo that."));
    },
  };
}
